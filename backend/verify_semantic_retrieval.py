"""End-to-end verification suite for the Optional Semantic Retrieval Module (all-MiniLM-L6-v2 + FAISS + SQLite3 + Groq)."""

from datetime import date, timedelta
import os
from pathlib import Path
import tempfile

from fastapi.testclient import TestClient


def run_semantic_retrieval_verification() -> None:
    tmp_dir = Path(tempfile.mkdtemp(prefix="smartshelf_semantic_"))
    db_file = tmp_dir / "test_semantic.db"
    faiss_file = tmp_dir / "test_semantic.faiss"

    # Point backend SQLite & ChromaDB store at isolated temporary directory
    os.environ["DATABASE_URL"] = f"sqlite:///{db_file.as_posix()}"
    os.environ["SEMANTIC_INDEX_PATH"] = str(faiss_file)
    os.environ["SEMANTIC_VECTOR_BACKEND"] = "chromadb"
    os.environ["SEMANTIC_RETRIEVAL_ENABLED"] = "true"
    os.environ["ALERT_SCHEDULER_ENABLED"] = "false"

    from utils.config import get_settings

    get_settings.cache_clear()

    from app import app
    from database import init_db
    from services.semantic_service import semantic_service

    init_db()

    with TestClient(app) as client:
        # 1. Generate 384-dim normalized embeddings with sentence-transformers/all-MiniLM-L6-v2
        vecs = semantic_service.embed_texts(
            [
                "Lactose-free unsweetened organic almond milk beverage",
                "Fresh wild salmon fillets rich in omega-3 fatty acids",
            ]
        )
        assert vecs.shape == (2, 384), f"Unexpected embedding shape: {vecs.shape}"
        assert vecs.dtype.name == "float32"

        # 2. Seed SQLite3 authoritative records via APIs
        p1 = client.post(
            "/api/products",
            json={
                "sku": "DRY-ALM-01",
                "name": "Organic Almond Milk (1L)",
                "barcode": "890999000101",
                "category": "Dairy",
                "description": "Unsweetened lactose-free plant-based almond beverage chilled for coffee and cereal",
                "aisle": "Aisle 2 Cold Chain",
                "purchase_cost": 2.40,
                "selling_price": 4.50,
                "low_stock_threshold": 15,
            },
        )
        assert p1.status_code == 201, p1.text
        prod_almond = p1.json()

        p2 = client.post(
            "/api/products",
            json={
                "sku": "SEA-SAL-02",
                "name": "Atlantic Salmon Fillets",
                "barcode": "890999000102",
                "category": "Seafood",
                "description": "Fresh cold-water fish fillets rich in omega-3 fatty acids",
                "aisle": "Aisle 3 Fresh Catch",
                "purchase_cost": 7.50,
                "selling_price": 12.90,
                "low_stock_threshold": 10,
            },
        )
        assert p2.status_code == 201, p2.text
        prod_salmon = p2.json()

        p3 = client.post(
            "/api/products",
            json={
                "sku": "BEV-OJC-03",
                "name": "Cold-Pressed Orange Juice",
                "barcode": "890999000103",
                "category": "Beverages",
                "description": "Raw vitamin C citrus juice pressed fresh daily without added sugar",
                "aisle": "Aisle 4 Chilled",
                "purchase_cost": 3.20,
                "selling_price": 6.00,
                "low_stock_threshold": 12,
            },
        )
        assert p3.status_code == 201, p3.text
        prod_juice = p3.json()

        # Add batches (one near expiry, one expired to verify compliance)
        today = date.today()
        b1 = client.post(
            "/api/batches",
            json={
                "batch_number": "LOT-ALM-2D",
                "product_id": prod_almond["id"],
                "manufacturing_date": (today - timedelta(days=10)).isoformat(),
                "expiry_date": (today + timedelta(days=2)).isoformat(),
                "quantity": 18,
                "purchase_cost": 2.40,
            },
        )
        assert b1.status_code == 201, b1.text

        b2 = client.post(
            "/api/batches",
            json={
                "batch_number": "LOT-SAL-EXP",
                "product_id": prod_salmon["id"],
                "manufacturing_date": (today - timedelta(days=10)).isoformat(),
                "expiry_date": (today - timedelta(days=1)).isoformat(),
                "quantity": 6,
                "purchase_cost": 7.50,
            },
        )
        assert b2.status_code == 201, b2.text

        # Trigger Alert Agent -> creates Daily_Inventory_Summaries insight & embeds it
        alert_run = client.post("/api/agents/alerts-monitor/run")
        assert alert_run.status_code == 200, alert_run.text

        # Create Marketing Strategy & AI Recommendation in SQLite3
        camp = client.post(
            "/api/campaigns",
            json={
                "title": "Breakfast Plant Milk & Citrus Combo",
                "channel": "In-Store Bundle Promo",
                "target_product_id": prod_almond["id"],
                "related_product_id": prod_juice["id"],
                "discount_pct": 15.0,
                "expected_uplift": "Clear near-expiry plant beverage together with fresh vitamin C citrus juice",
            },
        )
        assert camp.status_code == 201, camp.text
        campaign_id = camp.json()["id"]

        rec = client.post(
            "/api/recommendations",
            json={
                "product_id": prod_almond["id"],
                "batch_id": b1.json()["id"],
                "recommendation_type": "markdown",
                "recommended_action": "Apply 20% morning coffee aisle markdown on Organic Almond Milk",
                "rationale": "Only 2 days left on batch LOT-ALM-2D; accelerates sell-through without spoilage.",
                "discount_pct": 20.0,
                "confidence_score": 0.91,
                "projected_impact": "Saves $43.20 cost exposure",
            },
        )
        assert rec.status_code == 201, rec.text

        # Record a POS sale so Sales transactions are also indexed & retrievable semantically
        sale_res = client.post(
            "/api/sales",
            json={
                "invoice_number": "INV-SEM-101",
                "notes": "Morning breakfast rush customer bought plant milk with citrus juice",
                "items": [
                    {"product_id": prod_almond["id"], "quantity": 2, "unit_price": 4.50},
                ],
            },
        )
        assert sale_res.status_code == 201, sale_res.text

        # 3. Verify ChromaDB sync & semantic search across all 5 source categories
        sync_res = client.post("/api/semantic/sync", json={"force_rebuild": False})
        assert sync_res.status_code == 200, sync_res.text
        sync_body = sync_res.json()
        assert sync_body["backend"] == "chromadb", sync_body
        assert sync_body["total_indexed_vectors"] == 7, sync_body  # 3 products + 1 sale + 1 insight + 1 campaign + 1 rec

        # Similar products lookup (must exclude the target product itself)
        sim_res = client.get(
            f"/api/semantic/similar-products/{prod_almond['id']}",
            params={"top_k": 3, "min_score": 0.01},
        )
        assert sim_res.status_code == 200, sim_res.text
        sim_body = sim_res.json()
        sim_ids = [item["source_id"] for item in sim_body["similar_products"]]
        assert sim_ids and prod_almond["id"] not in sim_ids, sim_body
        assert prod_juice["id"] in sim_ids, sim_body

        # Relevant sales information retrieval
        sales_search = client.post(
            "/api/semantic/search",
            json={
                "query": "breakfast morning plant milk sale invoice",
                "top_k": 3,
                "source_types": ["sales"],
                "min_score": 0.05,
            },
        )
        assert sales_search.status_code == 200, sales_search.text
        sales_hits = sales_search.json()["results"]
        assert sales_hits and sales_hits[0]["source_table"] == "Sales", sales_hits
        assert sales_hits[0]["record"]["invoice_number"] == "INV-SEM-101"

        # AI-powered product recommendations grounded in ChromaDB products + sales
        ai_rec_res = client.post(
            "/api/semantic/recommend",
            json={
                "query": "chilled morning beverages selling fast",
                "top_k": 3,
                "min_score": 0.05,
                "include_ai": True,
            },
        )
        assert ai_rec_res.status_code == 200, ai_rec_res.text
        ai_rec_body = ai_rec_res.json()
        assert ai_rec_body["backend"] == "chromadb", ai_rec_body
        assert ai_rec_body["recommendations"], ai_rec_body
        assert ai_rec_body["retrieved_sales"], ai_rec_body

        # Semantic product description search (no keyword overlap required: "dairy-free nut drink for latte")
        prod_search = client.post(
            "/api/semantic/search",
            json={
                "query": "dairy-free nut drink for morning latte",
                "top_k": 3,
                "source_types": ["products"],
                "min_score": 0.10,
            },
        )
        assert prod_search.status_code == 200, prod_search.text
        prod_hits = prod_search.json()["results"]
        assert prod_hits and prod_hits[0]["source_id"] == prod_almond["id"], prod_hits
        assert prod_hits[0]["source_table"] == "Products"
        assert prod_hits[0]["record"]["sellable_stock"] == 16  # 18 minus 2 sold in INV-SEM-101!

        # Retrieve past inventory insights semantically
        insight_search = client.post(
            "/api/semantic/search",
            json={
                "query": "daily summary of expired alerts and critical stock",
                "top_k": 3,
                "source_types": ["inventory_insights"],
                "min_score": 0.10,
            },
        )
        assert insight_search.status_code == 200, insight_search.text
        insight_hits = insight_search.json()["results"]
        assert insight_hits and insight_hits[0]["source_table"] == "Daily_Inventory_Summaries", insight_hits

        # Retrieve stored marketing strategy explanations semantically
        mkt_search = client.post(
            "/api/semantic/search",
            json={
                "query": "bundle discount offer pairing plant milk with orange juice",
                "top_k": 3,
                "source_types": ["marketing_strategies"],
                "min_score": 0.10,
            },
        )
        assert mkt_search.status_code == 200, mkt_search.text
        mkt_hits = mkt_search.json()["results"]
        assert mkt_hits and mkt_hits[0]["source_id"] == campaign_id, mkt_hits

        # 4. Update & Remove vectors when SQLite source records change
        # Update campaign approval status -> live SQLite hydration must reflect "approved"
        approve_res = client.patch(
            f"/api/campaigns/{campaign_id}/approval",
            json={"approval_status": "approved"},
        )
        assert approve_res.status_code == 200, approve_res.text

        mkt_after_approve = client.post(
            "/api/semantic/search",
            json={
                "query": "bundle discount offer pairing plant milk with orange juice",
                "top_k": 3,
                "source_types": ["marketing_strategies"],
                "min_score": 0.10,
            },
        )
        assert mkt_after_approve.json()["results"][0]["record"]["approval_status"] == "approved"

        # Update product description -> vector re-embedded cleanly with same vector count
        upd = client.put(
            f"/api/products/{prod_juice['id']}",
            json={
                "sku": "BEV-OJC-03",
                "name": "Cold-Pressed Orange Juice",
                "barcode": "890999000103",
                "category": "Beverages",
                "description": "Sparkling organic blood orange ginger elixir for afternoon refreshment",
                "aisle": "Aisle 4 Chilled",
                "purchase_cost": 3.20,
                "selling_price": 6.50,
                "low_stock_threshold": 12,
            },
        )
        assert upd.status_code == 200, upd.text

        upd_search = client.post(
            "/api/semantic/search",
            json={
                "query": "blood orange ginger afternoon drink",
                "top_k": 2,
                "source_types": ["products"],
                "min_score": 0.10,
            },
        )
        assert upd_search.status_code == 200
        upd_hits = upd_search.json()["results"]
        assert upd_hits and upd_hits[0]["source_id"] == prod_juice["id"], upd_hits
        assert upd_hits[0]["record"]["selling_price"] == 6.50

        # Delete salmon product -> vector removed from ChromaDB and Semantic_Vector_Links
        del_res = client.delete(f"/api/products/{prod_salmon['id']}")
        assert del_res.status_code == 200, del_res.text

        status_after_del = client.get("/api/semantic/status").json()
        assert status_after_del["vector_count"] == 6, status_after_del
        assert status_after_del["sqlite_link_count"] == 6, status_after_del

        salmon_search = client.post(
            "/api/semantic/search",
            json={
                "query": "fresh cold-water omega-3 salmon fish fillets",
                "top_k": 5,
                "source_types": ["products"],
                "min_score": 0.10,
            },
        )
        returned_prod_ids = [r["source_id"] for r in salmon_search.json()["results"]]
        assert prod_salmon["id"] not in returned_prod_ids

        # 5 & 6. Pass relevant retrieved context to Groq AND return visible retrieved_context
        rag_res = client.post(
            "/api/semantic/ask",
            json={
                "question": "Which lactose-free beverage is expiring soon and what bundle campaign is stored?",
                "top_k": 4,
                "min_score": 0.10,
                "include_ai": True,
            },
        )
        assert rag_res.status_code == 200, rag_res.text
        rag_body = rag_res.json()
        assert len(rag_body["retrieved_context"]) >= 2, rag_body
        assert rag_body["answer"].strip()

        chat_res = client.post(
            "/api/ai/chat",
            json={
                "question": "What dairy-free drink options and combo promos do we have?",
                "use_semantic_retrieval": True,
                "semantic_top_k": 3,
            },
        )
        assert chat_res.status_code == 200, chat_res.text
        chat_body = chat_res.json()
        assert chat_body["semantic_retrieval_used"] is True
        assert len(chat_body["retrieved_context"]) >= 1

        # 7. Verify optional disable flag works gracefully
        os.environ["SEMANTIC_RETRIEVAL_ENABLED"] = "false"
        get_settings.cache_clear()

        disabled_status = client.get("/api/semantic/status").json()
        assert disabled_status["enabled"] is False
        disabled_search = client.post(
            "/api/semantic/search",
            json={"query": "almond milk", "top_k": 3},
        )
        assert disabled_search.status_code == 503
        assert disabled_search.json()["error"]["code"] == "SEMANTIC_RETRIEVAL_DISABLED"

        # Chat still functions gracefully when optional semantic retrieval is disabled
        chat_no_sem = client.post(
            "/api/ai/chat",
            json={"question": "How many products do we have?", "use_semantic_retrieval": True},
        )
        assert chat_no_sem.status_code == 200, chat_no_sem.text
        assert chat_no_sem.json()["semantic_retrieval_used"] is False

        print(
            "SEMANTIC RETRIEVAL MODULE TESTS PASSED!",
            {
                "embedding_dim": int(vecs.shape[1]),
                "backend": status_after_del["backend"],
                "vectors_after_delete": status_after_del["vector_count"],
                "similar_products_count": len(sim_body["similar_products"]),
                "sales_hits": len(sales_hits),
                "ai_recommendations_count": len(ai_rec_body["recommendations"]),
                "ai_recommend_source": ai_rec_body["explanation_source"],
                "rag_context_count": len(rag_body["retrieved_context"]),
                "rag_source": rag_body["explanation_source"],
                "chat_semantic_hits": len(chat_body["retrieved_context"]),
            },
        )
    semantic_service.reset_client_cache()


if __name__ == "__main__":
    run_semantic_retrieval_verification()
