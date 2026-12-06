"""Optional Semantic Retrieval module using Hugging Face embeddings + FAISS linked strictly to live SQLite3 records."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
import hashlib
from pathlib import Path
import sqlite3
import threading
from typing import Any

import numpy as np

from database import db_transaction, get_sqlite_db_path
from utils.config import get_settings
from utils.exceptions import AppException
from utils.logging_utils import get_groq_logger

logger = get_groq_logger()

SOURCE_TYPE_TO_TABLE: dict[str, str] = {
    "products": "Products",
    "inventory_insights": "Daily_Inventory_Summaries",
    "marketing_strategies": "Marketing_Campaigns",
    "recommendations": "AI_Recommendations",
}

TABLE_TO_SOURCE_TYPE: dict[str, str] = {
    table: source_type for source_type, table in SOURCE_TYPE_TO_TABLE.items()
}

SUPPORTED_TABLES: tuple[str, ...] = tuple(SOURCE_TYPE_TO_TABLE.values())


@dataclass(frozen=True)
class CanonicalDocument:
    """Ephemeral embedding input constructed from authoritative SQLite3 rows."""

    source_table: str
    source_id: int
    text: str
    content_hash: str


def _normalize_vectors(vectors: np.ndarray) -> np.ndarray:
    """Converts embeddings to float32 unit vectors so FAISS inner product equals cosine similarity."""
    arr = np.asarray(vectors, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)
    if arr.size == 0:
        return arr
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    norms = np.where(norms == 0.0, 1.0, norms)
    return (arr / norms).astype(np.float32)


def _compute_hash(text: str, model_name: str) -> str:
    return hashlib.sha256(f"{model_name}::{text}".encode("utf-8")).hexdigest()


def _format_product_doc(row: dict[str, Any], model_name: str) -> CanonicalDocument:
    description = (row.get("description") or "").strip() or "No extended description provided."
    supplier_name = (row.get("supplier_name") or "").strip() or "Unspecified supplier"
    text = (
        f"Product {row['name']} (SKU {row['sku']}) in category {row['category']}. "
        f"Description: {description}. Shelf aisle: {row.get('aisle') or 'Unassigned'}. "
        f"Supplier: {supplier_name}. Price ${float(row['selling_price']):.2f}, "
        f"low-stock threshold {int(row['low_stock_threshold'])} units."
    )
    return CanonicalDocument(
        source_table="Products",
        source_id=int(row["id"]),
        text=text,
        content_hash=_compute_hash(text, model_name),
    )


def _format_insight_doc(row: dict[str, Any], model_name: str) -> CanonicalDocument:
    text = (
        f"Daily Inventory Insight for {row['summary_date']}: {row['summary_text']} "
        f"Active alerts: {int(row['active_alerts_count'])} total "
        f"({int(row['expired_alerts_count'])} expired, {int(row['critical_alerts_count'])} critical, "
        f"{int(row['high_risk_alerts_count'])} high risk, {int(row.get('low_stock_alerts_count', 0))} low stock)."
    )
    return CanonicalDocument(
        source_table="Daily_Inventory_Summaries",
        source_id=int(row["id"]),
        text=text,
        content_hash=_compute_hash(text, model_name),
    )


def _format_campaign_doc(row: dict[str, Any], model_name: str) -> CanonicalDocument:
    target_desc = (row.get("target_description") or "").strip()
    related_desc = (row.get("related_description") or "").strip()
    target_part = row.get("target_product_name") or "Storewide"
    if row.get("target_category"):
        target_part = f"{target_part} ({row['target_category']})"
    related_part = row.get("related_product_name") or "None"
    if row.get("related_category"):
        related_part = f"{related_part} ({row['related_category']})"
    notes = " ".join(part for part in (target_desc, related_desc) if part)
    text = (
        f"Marketing Strategy Campaign: {row['title']} via {row['channel']}. "
        f"Target product: {target_part}. Paired companion product: {related_part}. "
        f"Discount {float(row.get('discount_pct') or 0):.1f}%. "
        f"Expected uplift / explanation: {row.get('expected_uplift') or 'N/A'}. "
        f"Approval status: {row.get('approval_status', 'pending')} ({row.get('campaign_status', 'draft')})."
        + (f" Product details: {notes}" if notes else "")
    )
    return CanonicalDocument(
        source_table="Marketing_Campaigns",
        source_id=int(row["id"]),
        text=text,
        content_hash=_compute_hash(text, model_name),
    )


def _format_recommendation_doc(row: dict[str, Any], model_name: str) -> CanonicalDocument:
    strategy_label = (row.get("strategy_key") or row.get("recommendation_type") or "").replace("_", " ")
    problem = (row.get("problem_identified") or "").strip()
    benefit = (row.get("expected_benefit") or "").strip()
    prod_desc = (row.get("product_description") or "").strip()
    text = (
        f"AI Strategy Recommendation ({strategy_label}) for {row['product_name']} "
        f"[{row['product_category']}]. Suggested action: {row['recommended_action']}. "
        f"Rationale: {row['rationale']}. "
        + (f"Problem: {problem}. " if problem else "")
        + (f"Expected benefit: {benefit}. " if benefit else "")
        + f"Projected impact: {row.get('projected_impact') or 'N/A'}. "
        + f"Approval status: {row.get('approval_status', 'pending')}."
        + (f" Product context: {prod_desc}" if prod_desc else "")
    )
    return CanonicalDocument(
        source_table="AI_Recommendations",
        source_id=int(row["id"]),
        text=text,
        content_hash=_compute_hash(text, model_name),
    )


class SemanticRetrievalService:
    """
    Manages Hugging Face sentence-transformer embeddings + persistent FAISS vector index.
    SQLite3 remains the sole source of truth: FAISS holds only vectors + integer vector IDs,
    while Semantic_Vector_Links maps each vector ID to (source_table, source_id).
    """

    def __init__(
        self,
        embed_fn: Callable[[list[str]], np.ndarray] | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._custom_embed_fn = embed_fn
        self._encoder: Any | None = None
        self._encoder_model_name: str | None = None
        self._dimension: int | None = None
        self._local_cache_missing_models: set[str] = set()

    def _get_index_path(self) -> Path:
        settings = get_settings()
        if settings.semantic_index_path.strip():
            path = Path(settings.semantic_index_path.strip())
            path.parent.mkdir(parents=True, exist_ok=True)
            return path
        db_path = get_sqlite_db_path()
        return db_path.with_suffix(".faiss")

    def _require_enabled(self) -> None:
        if not get_settings().semantic_retrieval_enabled:
            raise AppException(
                message="Semantic retrieval module is disabled via SEMANTIC_RETRIEVAL_ENABLED=false.",
                status_code=503,
                code="SEMANTIC_RETRIEVAL_DISABLED",
            )

    def _import_faiss(self) -> Any:
        try:
            import faiss  # type: ignore import-not-found

            return faiss
        except ImportError as exc:
            raise AppException(
                message="FAISS is not installed in the backend environment. Install faiss-cpu.",
                status_code=503,
                code="FAISS_NOT_INSTALLED",
            ) from exc

    def _load_encoder(self, *, allow_download: bool = True) -> Any:
        settings = get_settings()
        model_name = settings.embedding_model_name.strip()
        if self._encoder is not None and self._encoder_model_name == model_name:
            return self._encoder

        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise AppException(
                message="sentence-transformers is not installed in the backend environment.",
                status_code=503,
                code="EMBEDDING_DEPENDENCY_MISSING",
            ) from exc

        try:
            # Prefer local Hugging Face cache first for instant offline/sandbox startup
            if model_name not in self._local_cache_missing_models:
                try:
                    logger.info("Loading Hugging Face embedding model from local cache: %s", model_name)
                    self._encoder = SentenceTransformer(
                        model_name,
                        local_files_only=True,
                    )
                    self._encoder_model_name = model_name
                    self._local_cache_missing_models.discard(model_name)
                    return self._encoder
                except Exception:
                    self._local_cache_missing_models.add(model_name)

            if not allow_download or settings.embedding_local_files_only:
                raise AppException(
                    message=f"Hugging Face embedding model '{model_name}' is not in accessible local cache.",
                    status_code=503,
                    code="EMBEDDING_CACHE_UNAVAILABLE",
                )

            logger.info("Downloading Hugging Face embedding model: %s", model_name)
            self._encoder = SentenceTransformer(
                model_name,
                local_files_only=False,
            )
            self._encoder_model_name = model_name
            self._local_cache_missing_models.discard(model_name)
        except AppException:
            raise
        except Exception as exc:
            raise AppException(
                message=f"Failed to load Hugging Face embedding model '{model_name}': {exc}",
                status_code=503,
                code="EMBEDDING_MODEL_LOAD_FAILED",
            ) from exc
        return self._encoder

    def embed_texts(
        self,
        texts: list[str],
        *,
        allow_download: bool = True,
    ) -> np.ndarray:
        """Generates normalized float32 embeddings using Hugging Face all-MiniLM-L6-v2."""
        if not texts:
            dim = self._dimension or 384
            return np.zeros((0, dim), dtype=np.float32)

        if self._custom_embed_fn is not None:
            raw = self._custom_embed_fn(texts)
            normalized = _normalize_vectors(raw)
            self._dimension = int(normalized.shape[1])
            return normalized

        encoder = self._load_encoder(allow_download=allow_download)
        raw = encoder.encode(
            texts,
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        normalized = _normalize_vectors(raw)
        self._dimension = int(normalized.shape[1])
        return normalized

    def _get_dimension(self, *, allow_download: bool = True) -> int:
        if self._dimension is not None:
            return self._dimension
        index_path = self._get_index_path()
        faiss = self._import_faiss()
        if index_path.exists():
            idx = faiss.read_index(str(index_path))
            self._dimension = int(idx.d)
            return self._dimension
        probe = self.embed_texts(
            ["SmartShelf semantic index dimension probe"],
            allow_download=allow_download,
        )
        self._dimension = int(probe.shape[1])
        return self._dimension

    def _create_empty_index(self, dimension: int) -> Any:
        faiss = self._import_faiss()
        base_index = faiss.IndexFlatIP(dimension)
        return faiss.IndexIDMap2(base_index)

    def _load_or_create_index(self, *, allow_download: bool = True) -> Any:
        faiss = self._import_faiss()
        index_path = self._get_index_path()
        if index_path.exists():
            idx = faiss.read_index(str(index_path))
            if not hasattr(idx, "remove_ids"):
                dim = int(idx.d)
                return self._create_empty_index(dim)
            self._dimension = int(idx.d)
            return idx
        return self._create_empty_index(self._get_dimension(allow_download=allow_download))

    def _save_index(self, index: Any) -> None:
        faiss = self._import_faiss()
        index_path = self._get_index_path()
        index_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = index_path.with_suffix(".faiss.tmp")
        faiss.write_index(index, str(tmp_path))
        tmp_path.replace(index_path)

    def _ensure_links_table(self, conn: sqlite3.Connection) -> None:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS Semantic_Vector_Links (
                vector_id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_table TEXT NOT NULL CHECK (
                    source_table IN (
                        'Products',
                        'Daily_Inventory_Summaries',
                        'Marketing_Campaigns',
                        'AI_Recommendations'
                    )
                ),
                source_id INTEGER NOT NULL,
                content_hash TEXT NOT NULL,
                embedding_model TEXT NOT NULL,
                indexed_at TEXT NOT NULL DEFAULT (datetime('now')),
                UNIQUE (source_table, source_id)
            );
            """
        )

    def _fetch_all_source_documents(
        self, conn: sqlite3.Connection, model_name: str
    ) -> list[CanonicalDocument]:
        docs: list[CanonicalDocument] = []

        product_rows = conn.execute(
            """
            SELECT p.*, s.name AS supplier_name
            FROM Products p
            LEFT JOIN Suppliers s ON s.id = p.supplier_id
            ORDER BY p.id ASC;
            """
        ).fetchall()
        for r in product_rows:
            docs.append(_format_product_doc(dict(r), model_name))

        insight_rows = conn.execute(
            "SELECT * FROM Daily_Inventory_Summaries ORDER BY id ASC;"
        ).fetchall()
        for r in insight_rows:
            docs.append(_format_insight_doc(dict(r), model_name))

        campaign_rows = conn.execute(
            """
            SELECT mc.*,
                   tp.name AS target_product_name, tp.category AS target_category, tp.description AS target_description,
                   rp.name AS related_product_name, rp.category AS related_category, rp.description AS related_description
            FROM Marketing_Campaigns mc
            LEFT JOIN Products tp ON tp.id = mc.target_product_id
            LEFT JOIN Products rp ON rp.id = mc.related_product_id
            ORDER BY mc.id ASC;
            """
        ).fetchall()
        for r in campaign_rows:
            docs.append(_format_campaign_doc(dict(r), model_name))

        rec_rows = conn.execute(
            """
            SELECT ar.*,
                   p.name AS product_name, p.category AS product_category, p.description AS product_description,
                   psi.strategy_key, psi.problem_identified, psi.expected_benefit
            FROM AI_Recommendations ar
            JOIN Products p ON p.id = ar.product_id
            LEFT JOIN Prevention_Strategy_Items psi ON psi.recommendation_id = ar.id
            ORDER BY ar.id ASC;
            """
        ).fetchall()
        for r in rec_rows:
            docs.append(_format_recommendation_doc(dict(r), model_name))

        return docs

    def _fetch_single_document(
        self,
        conn: sqlite3.Connection,
        source_table: str,
        source_id: int,
        model_name: str,
    ) -> CanonicalDocument | None:
        if source_table == "Products":
            row = conn.execute(
                """
                SELECT p.*, s.name AS supplier_name
                FROM Products p
                LEFT JOIN Suppliers s ON s.id = p.supplier_id
                WHERE p.id = ?;
                """,
                (source_id,),
            ).fetchone()
            return _format_product_doc(dict(row), model_name) if row else None

        if source_table == "Daily_Inventory_Summaries":
            row = conn.execute(
                "SELECT * FROM Daily_Inventory_Summaries WHERE id = ?;",
                (source_id,),
            ).fetchone()
            return _format_insight_doc(dict(row), model_name) if row else None

        if source_table == "Marketing_Campaigns":
            row = conn.execute(
                """
                SELECT mc.*,
                       tp.name AS target_product_name, tp.category AS target_category, tp.description AS target_description,
                       rp.name AS related_product_name, rp.category AS related_category, rp.description AS related_description
                FROM Marketing_Campaigns mc
                LEFT JOIN Products tp ON tp.id = mc.target_product_id
                LEFT JOIN Products rp ON rp.id = mc.related_product_id
                WHERE mc.id = ?;
                """,
                (source_id,),
            ).fetchone()
            return _format_campaign_doc(dict(row), model_name) if row else None

        if source_table == "AI_Recommendations":
            row = conn.execute(
                """
                SELECT ar.*,
                       p.name AS product_name, p.category AS product_category, p.description AS product_description,
                       psi.strategy_key, psi.problem_identified, psi.expected_benefit
                FROM AI_Recommendations ar
                JOIN Products p ON p.id = ar.product_id
                LEFT JOIN Prevention_Strategy_Items psi ON psi.recommendation_id = ar.id
                WHERE ar.id = ?;
                """,
                (source_id,),
            ).fetchone()
            return _format_recommendation_doc(dict(row), model_name) if row else None

        return None

    def sync_index(self, *, force_rebuild: bool = False) -> dict[str, Any]:
        """
        Synchronizes FAISS vectors with authoritative SQLite3 source records.
        Detects additions, content modifications (via content_hash), and deletions.
        """
        self._require_enabled()
        model_name = get_settings().embedding_model_name.strip()

        with self._lock:
            with db_transaction() as conn:
                self._ensure_links_table(conn)
                docs = self._fetch_all_source_documents(conn, model_name)
                doc_by_key = {(d.source_table, d.source_id): d for d in docs}

                if force_rebuild:
                    conn.execute("DELETE FROM Semantic_Vector_Links;")
                    existing_links: dict[tuple[str, int], dict[str, Any]] = {}
                else:
                    link_rows = conn.execute(
                        "SELECT * FROM Semantic_Vector_Links;"
                    ).fetchall()
                    existing_links = {
                        (r["source_table"], int(r["source_id"])): dict(r)
                        for r in link_rows
                    }

                removed_ids: list[int] = []
                for key, link in list(existing_links.items()):
                    if key not in doc_by_key:
                        removed_ids.append(int(link["vector_id"]))
                        conn.execute(
                            "DELETE FROM Semantic_Vector_Links WHERE vector_id = ?;",
                            (link["vector_id"],),
                        )

                to_upsert: list[tuple[CanonicalDocument, int]] = []
                unchanged_count = 0
                updated_count = 0
                added_count = 0

                for key, doc in doc_by_key.items():
                    link = existing_links.get(key)
                    if link and link["content_hash"] == doc.content_hash and link["embedding_model"] == model_name:
                        unchanged_count += 1
                        continue

                    if link:
                        vec_id = int(link["vector_id"])
                        removed_ids.append(vec_id)
                        conn.execute(
                            """
                            UPDATE Semantic_Vector_Links
                            SET content_hash = ?, embedding_model = ?, indexed_at = datetime('now')
                            WHERE vector_id = ?;
                            """,
                            (doc.content_hash, model_name, vec_id),
                        )
                        updated_count += 1
                    else:
                        cursor = conn.execute(
                            """
                            INSERT INTO Semantic_Vector_Links (source_table, source_id, content_hash, embedding_model)
                            VALUES (?, ?, ?, ?);
                            """,
                            (doc.source_table, doc.source_id, doc.content_hash, model_name),
                        )
                        vec_id = int(cursor.lastrowid)
                        added_count += 1

                    to_upsert.append((doc, vec_id))

            # Build / update FAISS outside open SQLite lock while holding self._lock
            if force_rebuild:
                dim = self._get_dimension() if not to_upsert else None
                if to_upsert:
                    vectors = self.embed_texts([d.text for d, _ in to_upsert])
                    ids_arr = np.array([vid for _, vid in to_upsert], dtype=np.int64)
                    index = self._create_empty_index(int(vectors.shape[1]))
                    index.add_with_ids(vectors, ids_arr)
                else:
                    index = self._create_empty_index(dim or 384)
                self._save_index(index)
            else:
                index = self._load_or_create_index()
                if removed_ids:
                    id_selector = np.array(sorted(set(removed_ids)), dtype=np.int64)
                    index.remove_ids(id_selector)
                if to_upsert:
                    vectors = self.embed_texts([d.text for d, _ in to_upsert])
                    ids_arr = np.array([vid for _, vid in to_upsert], dtype=np.int64)
                    index.add_with_ids(vectors, ids_arr)
                self._save_index(index)

            return {
                "status": "synced",
                "backend": "faiss",
                "embedding_model": model_name,
                "force_rebuild": force_rebuild,
                "total_indexed_vectors": int(index.ntotal),
                "added": added_count,
                "updated": updated_count,
                "removed": len(set(removed_ids)) - updated_count if not force_rebuild else 0,
                "unchanged": unchanged_count,
            }

    def upsert_source_record(
        self,
        source_table: str,
        source_id: int,
        *,
        allow_download: bool = True,
    ) -> dict[str, Any]:
        """Updates or inserts a single SQLite source record's vector in FAISS."""
        self._require_enabled()
        if source_table not in SUPPORTED_TABLES:
            raise ValueError(f"Unsupported semantic source_table: {source_table}")

        model_name = get_settings().embedding_model_name.strip()
        with self._lock:
            with db_transaction() as conn:
                self._ensure_links_table(conn)
                doc = self._fetch_single_document(conn, source_table, source_id, model_name)
                existing = conn.execute(
                    "SELECT * FROM Semantic_Vector_Links WHERE source_table = ? AND source_id = ?;",
                    (source_table, source_id),
                ).fetchone()

            if doc is not None and existing and existing["content_hash"] == doc.content_hash and existing["embedding_model"] == model_name:
                return {"action": "unchanged", "vector_id": int(existing["vector_id"])}

            # Generate embedding BEFORE mutating Semantic_Vector_Links so offline failures never orphan link rows
            vec = (
                self.embed_texts([doc.text], allow_download=allow_download)
                if doc is not None
                else None
            )
            index = self._load_or_create_index(allow_download=allow_download)

            with db_transaction() as conn:
                self._ensure_links_table(conn)
                if doc is None:
                    if existing:
                        vec_id = int(existing["vector_id"])
                        conn.execute(
                            "DELETE FROM Semantic_Vector_Links WHERE vector_id = ?;",
                            (vec_id,),
                        )
                        action = "removed"
                        remove_id: int | None = vec_id
                        vec_id_to_add: int | None = None
                    else:
                        return {"action": "noop", "vector_id": None}
                elif existing:
                    vec_id_to_add = int(existing["vector_id"])
                    remove_id = vec_id_to_add
                    conn.execute(
                        """
                        UPDATE Semantic_Vector_Links
                        SET content_hash = ?, embedding_model = ?, indexed_at = datetime('now')
                        WHERE vector_id = ?;
                        """,
                        (doc.content_hash, model_name, vec_id_to_add),
                    )
                    action = "updated"
                else:
                    cursor = conn.execute(
                        """
                        INSERT INTO Semantic_Vector_Links (source_table, source_id, content_hash, embedding_model)
                        VALUES (?, ?, ?, ?);
                        """,
                        (source_table, source_id, doc.content_hash, model_name),
                    )
                    vec_id_to_add = int(cursor.lastrowid)
                    remove_id = None
                    action = "added"

            if remove_id is not None:
                index.remove_ids(np.array([remove_id], dtype=np.int64))
            if vec is not None and vec_id_to_add is not None:
                index.add_with_ids(vec, np.array([vec_id_to_add], dtype=np.int64))
            self._save_index(index)
            return {
                "action": action,
                "source_table": source_table,
                "source_id": source_id,
                "vector_id": vec_id_to_add if doc is not None else remove_id,
                "total_indexed_vectors": int(index.ntotal),
            }

    def remove_source_record(self, source_table: str, source_id: int) -> dict[str, Any]:
        """Removes a deleted SQLite record's vector from FAISS and cleans its link row."""
        self._require_enabled()
        with self._lock:
            with db_transaction() as conn:
                self._ensure_links_table(conn)
                existing = conn.execute(
                    "SELECT vector_id FROM Semantic_Vector_Links WHERE source_table = ? AND source_id = ?;",
                    (source_table, source_id),
                ).fetchone()
                if not existing:
                    return {"action": "noop", "removed": False}
                vec_id = int(existing["vector_id"])
                conn.execute(
                    "DELETE FROM Semantic_Vector_Links WHERE vector_id = ?;",
                    (vec_id,),
                )

            index_path = self._get_index_path()
            if index_path.exists():
                index = self._load_or_create_index(allow_download=False)
                index.remove_ids(np.array([vec_id], dtype=np.int64))
                self._save_index(index)
                total_vectors = int(index.ntotal)
            else:
                total_vectors = 0
            return {
                "action": "removed",
                "removed": True,
                "vector_id": vec_id,
                "total_indexed_vectors": total_vectors,
            }

    def safe_sync_record(self, source_table: str, source_id: int) -> None:
        """Non-blocking vector sync helper for write endpoints; skips cleanly if disabled or uncached."""
        if not get_settings().semantic_retrieval_enabled:
            return
        try:
            self.upsert_source_record(source_table, source_id, allow_download=False)
        except Exception as exc:
            logger.debug(
                "Semantic vector sync skipped for %s#%s: %s",
                source_table,
                source_id,
                exc,
            )

    def safe_remove_record(self, source_table: str, source_id: int) -> None:
        """Non-blocking vector removal helper for delete endpoints; skips cleanly if disabled."""
        if not get_settings().semantic_retrieval_enabled:
            return
        try:
            self.remove_source_record(source_table, source_id)
            if self._get_index_path().exists():
                self.sync_index(force_rebuild=False)
        except Exception as exc:
            logger.debug(
                "Semantic vector removal skipped for %s#%s: %s",
                source_table,
                source_id,
                exc,
            )

    def _hydrate_hit(
        self,
        conn: sqlite3.Connection,
        *,
        vector_id: int,
        score: float,
        source_table: str,
        source_id: int,
        today_iso: str,
    ) -> dict[str, Any] | None:
        """Fetches fresh authoritative record details directly from SQLite3."""
        source_type = TABLE_TO_SOURCE_TYPE.get(source_table, source_table)

        if source_table == "Products":
            row = conn.execute(
                """
                SELECT p.*, s.name AS supplier_name,
                       COALESCE(SUM(CASE WHEN b.expiry_date >= ? THEN b.quantity ELSE 0 END), 0) AS sellable_stock,
                       COALESCE(SUM(CASE WHEN b.expiry_date < ? THEN b.quantity ELSE 0 END), 0) AS expired_stock,
                       MIN(CASE WHEN b.quantity > 0 AND b.expiry_date >= ? THEN b.expiry_date END) AS nearest_sellable_expiry,
                       COUNT(b.id) AS batch_count
                FROM Products p
                LEFT JOIN Suppliers s ON s.id = p.supplier_id
                LEFT JOIN Batches b ON b.product_id = p.id
                WHERE p.id = ?
                GROUP BY p.id;
                """,
                (today_iso, today_iso, today_iso, source_id),
            ).fetchone()
            if not row:
                return None
            item = dict(row)
            return {
                "vector_id": vector_id,
                "score": round(score, 4),
                "source_type": source_type,
                "source_table": source_table,
                "source_id": source_id,
                "title": f"{item['name']} ({item['sku']})",
                "summary": (
                    f"{item['category']} · {item['aisle']} · "
                    f"Sellable: {int(item['sellable_stock'])} · Price: ${float(item['selling_price']):.2f}"
                    + (f" · {item['description']}" if item.get("description") else "")
                ),
                "record": item,
            }

        if source_table == "Daily_Inventory_Summaries":
            row = conn.execute(
                "SELECT * FROM Daily_Inventory_Summaries WHERE id = ?;",
                (source_id,),
            ).fetchone()
            if not row:
                return None
            item = dict(row)
            return {
                "vector_id": vector_id,
                "score": round(score, 4),
                "source_type": source_type,
                "source_table": source_table,
                "source_id": source_id,
                "title": f"Inventory Insight ({item['summary_date']})",
                "summary": item["summary_text"],
                "record": item,
            }

        if source_table == "Marketing_Campaigns":
            row = conn.execute(
                """
                SELECT mc.*,
                       tp.name AS target_product_name,
                       rp.name AS related_product_name
                FROM Marketing_Campaigns mc
                LEFT JOIN Products tp ON tp.id = mc.target_product_id
                LEFT JOIN Products rp ON rp.id = mc.related_product_id
                WHERE mc.id = ?;
                """,
                (source_id,),
            ).fetchone()
            if not row:
                return None
            item = dict(row)
            return {
                "vector_id": vector_id,
                "score": round(score, 4),
                "source_type": source_type,
                "source_table": source_table,
                "source_id": source_id,
                "title": f"Campaign: {item['title']}",
                "summary": (
                    f"Channel: {item['channel']} · Target: {item.get('target_product_name') or 'Storewide'} · "
                    f"Discount: {float(item['discount_pct']):.1f}% · Status: {item['approval_status']} ({item['campaign_status']}) · "
                    f"{item.get('expected_uplift') or ''}"
                ).strip(" ·"),
                "record": item,
            }

        if source_table == "AI_Recommendations":
            row = conn.execute(
                """
                SELECT ar.*,
                       p.name AS product_name,
                       p.sku AS product_sku,
                       p.category AS product_category,
                       psi.strategy_key,
                       psi.problem_identified,
                       psi.expected_benefit
                FROM AI_Recommendations ar
                JOIN Products p ON p.id = ar.product_id
                LEFT JOIN Prevention_Strategy_Items psi ON psi.recommendation_id = ar.id
                WHERE ar.id = ?;
                """,
                (source_id,),
            ).fetchone()
            if not row:
                return None
            item = dict(row)
            return {
                "vector_id": vector_id,
                "score": round(score, 4),
                "source_type": source_type,
                "source_table": source_table,
                "source_id": source_id,
                "title": f"{item['product_name']} — {item['recommendation_type']}",
                "summary": f"{item['recommended_action']} Rationale: {item['rationale']} (Status: {item['approval_status']})",
                "record": item,
            }

        return None

    def search(
        self,
        query: str,
        *,
        top_k: int = 5,
        source_types: list[str] | None = None,
        min_score: float = 0.12,
        auto_sync: bool = True,
    ) -> dict[str, Any]:
        """
        Embeds the query, retrieves matching vectors from FAISS,
        and hydrates authoritative records directly from SQLite3.
        """
        self._require_enabled()
        cleaned = query.strip()
        if not cleaned:
            return {
                "query": query,
                "embedding_model": get_settings().embedding_model_name,
                "backend": "faiss",
                "total_vectors": 0,
                "results": [],
            }

        if auto_sync:
            self.sync_index(force_rebuild=False)

        allowed_tables = (
            {SOURCE_TYPE_TO_TABLE[st] for st in source_types if st in SOURCE_TYPE_TO_TABLE}
            if source_types
            else set(SUPPORTED_TABLES)
        )

        with self._lock:
            index = self._load_or_create_index()
            total_vectors = int(index.ntotal)
            if total_vectors == 0:
                return {
                    "query": cleaned,
                    "embedding_model": get_settings().embedding_model_name,
                    "backend": "faiss",
                    "total_vectors": 0,
                    "results": [],
                }

            query_vec = self.embed_texts([cleaned])
            search_k = min(total_vectors, max(top_k * 4, top_k))
            scores, vector_ids = index.search(query_vec, search_k)

        candidates = [
            (int(vid), float(sc))
            for vid, sc in zip(vector_ids[0], scores[0])
            if int(vid) > 0 and float(sc) >= min_score
        ]
        if not candidates:
            return {
                "query": cleaned,
                "embedding_model": get_settings().embedding_model_name,
                "backend": "faiss",
                "total_vectors": total_vectors,
                "results": [],
            }

        today_iso = date.today().isoformat()
        results: list[dict[str, Any]] = []
        stale_links: list[tuple[str, int]] = []

        with db_transaction() as conn:
            self._ensure_links_table(conn)
            vec_id_list = [vid for vid, _ in candidates]
            placeholders = ",".join("?" for _ in vec_id_list)
            link_rows = conn.execute(
                f"SELECT * FROM Semantic_Vector_Links WHERE vector_id IN ({placeholders});",
                tuple(vec_id_list),
            ).fetchall()
            link_by_vec = {int(r["vector_id"]): dict(r) for r in link_rows}

            for vec_id, sc in candidates:
                link = link_by_vec.get(vec_id)
                if not link:
                    continue
                if link["source_table"] not in allowed_tables:
                    continue
                hydrated = self._hydrate_hit(
                    conn,
                    vector_id=vec_id,
                    score=sc,
                    source_table=link["source_table"],
                    source_id=int(link["source_id"]),
                    today_iso=today_iso,
                )
                if hydrated is None:
                    stale_links.append((link["source_table"], int(link["source_id"])))
                    continue
                results.append(hydrated)
                if len(results) >= top_k:
                    break

        for tbl, sid in stale_links:
            self.safe_remove_record(tbl, sid)

        return {
            "query": cleaned,
            "embedding_model": get_settings().embedding_model_name,
            "backend": "faiss",
            "total_vectors": total_vectors,
            "results": results,
        }

    def get_status(self) -> dict[str, Any]:
        """Inspects optional semantic retrieval configuration, FAISS index stats, and SQLite links."""
        settings = get_settings()
        index_path = self._get_index_path()
        faiss_vectors = 0
        faiss_available = True
        try:
            if index_path.exists():
                faiss = self._import_faiss()
                idx = faiss.read_index(str(index_path))
                faiss_vectors = int(idx.ntotal)
        except AppException:
            faiss_available = False

        link_counts: dict[str, int] = {}
        total_links = 0
        with db_transaction() as conn:
            self._ensure_links_table(conn)
            rows = conn.execute(
                """
                SELECT source_table, COUNT(*) AS cnt
                FROM Semantic_Vector_Links
                GROUP BY source_table;
                """
            ).fetchall()
            for r in rows:
                link_counts[r["source_table"]] = int(r["cnt"])
                total_links += int(r["cnt"])

        return {
            "enabled": settings.semantic_retrieval_enabled,
            "backend": "faiss",
            "faiss_available": faiss_available,
            "embedding_model": settings.embedding_model_name,
            "index_path": str(index_path),
            "index_exists": index_path.exists(),
            "faiss_vector_count": faiss_vectors,
            "sqlite_link_count": total_links,
            "counts_by_source_table": link_counts,
            "source_of_truth": "sqlite3",
            "design_rationale": (
                "FAISS IndexIDMap2 stores only normalized 384-dim embeddings and integer vector IDs; "
                "Semantic_Vector_Links maps each vector ID to its live SQLite3 row so domain truth "
                "is never duplicated or stale."
            ),
        }


semantic_service = SemanticRetrievalService()
