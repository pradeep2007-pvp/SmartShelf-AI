"""SQLAlchemy ORM service logic for SQLite3 Product CRUD, search, and category filtering."""

from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from database import sqlalchemy_session
from models import Batch, Product, Supplier
from schemas import ProductCreate, ProductUpdate
from services.semantic_service import semantic_service
from utils.exceptions import NotFoundException
from utils.expiry_utils import enrich_batch_row


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _product_row_to_dict(
    product: Product,
    *,
    total_stock: int | None = 0,
    batch_count: int | None = 0,
    nearest_expiry_date: str | None = None,
) -> dict[str, Any]:
    stock = int(total_stock or 0)
    return {
        "id": int(product.id),
        "sku": product.sku,
        "name": product.name,
        "barcode": product.barcode,
        "category": product.category,
        "description": product.description,
        "aisle": product.aisle,
        "supplier_id": product.supplier_id,
        "purchase_cost": float(product.purchase_cost),
        "selling_price": float(product.selling_price),
        "low_stock_threshold": int(product.low_stock_threshold),
        "created_at": product.created_at,
        "total_stock": stock,
        "total_batch_quantity": stock,
        "batch_count": int(batch_count or 0),
        "nearest_expiry_date": nearest_expiry_date,
    }


def _fetch_product_with_stats(session: Session, product_id: int) -> dict[str, Any] | None:
    stmt = (
        select(
            Product,
            func.coalesce(func.sum(Batch.quantity), 0).label("total_stock"),
            func.count(Batch.id).label("batch_count"),
            func.min(Batch.expiry_date).label("nearest_expiry_date"),
        )
        .outerjoin(Batch, Batch.product_id == Product.id)
        .where(Product.id == product_id)
        .group_by(Product.id)
    )
    row = session.execute(stmt).first()
    if not row:
        return None
    prod, total_stock, batch_count, nearest_expiry = row
    return _product_row_to_dict(
        prod,
        total_stock=total_stock,
        batch_count=batch_count,
        nearest_expiry_date=nearest_expiry,
    )


def create_product(payload: ProductCreate, db: Session | None = None) -> dict[str, Any]:
    """Creates a new product record in SQLite3 via SQLAlchemy ORM."""

    def _run(session: Session) -> dict[str, Any]:
        if payload.supplier_id is not None:
            supplier = session.get(Supplier, payload.supplier_id)
            if not supplier:
                raise NotFoundException(f"Supplier {payload.supplier_id} not found.")

        product = Product(
            sku=payload.sku,
            name=payload.name,
            barcode=payload.barcode,
            category=payload.category,
            description=payload.description,
            aisle=payload.aisle,
            supplier_id=payload.supplier_id,
            purchase_cost=payload.purchase_cost,
            selling_price=payload.selling_price,
            low_stock_threshold=payload.low_stock_threshold,
        )
        session.add(product)
        session.flush()
        session.refresh(product)
        return _fetch_product_with_stats(session, int(product.id))  # type: ignore[return-value]

    if db is not None:
        created = _run(db)
        db.commit()
    else:
        with sqlalchemy_session() as session:
            created = _run(session)

    semantic_service.safe_sync_record("Products", int(created["id"]))
    return created


def list_products(
    search: str | None = None,
    category: str | None = None,
    db: Session | None = None,
) -> list[dict[str, Any]]:
    """Lists all products with optional name/SKU/barcode/description search and category filter."""
    stmt = (
        select(
            Product,
            func.coalesce(func.sum(Batch.quantity), 0).label("total_stock"),
            func.count(Batch.id).label("batch_count"),
            func.min(Batch.expiry_date).label("nearest_expiry_date"),
        )
        .outerjoin(Batch, Batch.product_id == Product.id)
    )

    if search and search.strip():
        pattern = f"%{_escape_like(search.strip())}%"
        stmt = stmt.where(
            or_(
                Product.name.ilike(pattern, escape="\\"),
                Product.sku.ilike(pattern, escape="\\"),
                Product.barcode.ilike(pattern, escape="\\"),
                Product.description.ilike(pattern, escape="\\"),
            )
        )

    if category and category.strip() and category.strip().upper() != "ALL":
        stmt = stmt.where(func.lower(Product.category) == func.lower(category.strip()))

    stmt = stmt.group_by(Product.id).order_by(Product.id.desc())

    def _run(session: Session) -> list[dict[str, Any]]:
        rows = session.execute(stmt).all()
        return [
            _product_row_to_dict(
                prod,
                total_stock=total_stock,
                batch_count=batch_count,
                nearest_expiry_date=nearest_expiry,
            )
            for prod, total_stock, batch_count, nearest_expiry in rows
        ]

    if db is not None:
        return _run(db)
    with sqlalchemy_session() as session:
        return _run(session)


def get_product_by_id(product_id: int, db: Session | None = None) -> dict[str, Any]:
    """Fetches a single product with aggregated stock and its FEFO-ordered batches."""

    def _run(session: Session) -> dict[str, Any]:
        product = _fetch_product_with_stats(session, product_id)
        if not product:
            raise NotFoundException(f"Product {product_id} not found.")

        batch_rows = session.scalars(
            select(Batch)
            .where(Batch.product_id == product_id)
            .order_by(Batch.expiry_date.asc())
        ).all()
        product["batches"] = [
            enrich_batch_row(
                {
                    "id": int(b.id),
                    "batch_number": b.batch_number,
                    "product_id": int(b.product_id),
                    "supplier_id": b.supplier_id,
                    "manufacturing_date": b.manufacturing_date,
                    "expiry_date": b.expiry_date,
                    "quantity": int(b.quantity),
                    "purchase_cost": float(b.purchase_cost),
                    "created_at": b.created_at,
                    "product_name": product["name"],
                    "product_sku": product["sku"],
                }
            )
            for b in batch_rows
        ]
        return product

    if db is not None:
        return _run(db)
    with sqlalchemy_session() as session:
        return _run(session)


def update_product(
    product_id: int,
    payload: ProductUpdate,
    db: Session | None = None,
) -> dict[str, Any]:
    """Updates an existing product record via SQLAlchemy ORM."""

    def _run(session: Session) -> dict[str, Any]:
        product = session.get(Product, product_id)
        if not product:
            raise NotFoundException(f"Product {product_id} not found.")

        if payload.supplier_id is not None:
            supplier = session.get(Supplier, payload.supplier_id)
            if not supplier:
                raise NotFoundException(f"Supplier {payload.supplier_id} not found.")

        product.sku = payload.sku
        product.name = payload.name
        product.barcode = payload.barcode
        product.category = payload.category
        product.description = payload.description
        product.aisle = payload.aisle
        product.supplier_id = payload.supplier_id
        product.purchase_cost = payload.purchase_cost
        product.selling_price = payload.selling_price
        product.low_stock_threshold = payload.low_stock_threshold
        session.flush()
        return _fetch_product_with_stats(session, product_id)  # type: ignore[return-value]

    if db is not None:
        updated = _run(db)
        db.commit()
    else:
        with sqlalchemy_session() as session:
            updated = _run(session)

    semantic_service.safe_sync_record("Products", product_id)
    return updated


def delete_product(product_id: int, db: Session | None = None) -> dict[str, Any]:
    """Deletes a product record by ID via SQLAlchemy ORM."""

    def _run(session: Session) -> str:
        product = session.get(Product, product_id)
        if not product:
            raise NotFoundException(f"Product {product_id} not found.")
        name = product.name
        session.delete(product)
        session.flush()
        return name

    if db is not None:
        deleted_name = _run(db)
        db.commit()
    else:
        with sqlalchemy_session() as session:
            deleted_name = _run(session)

    semantic_service.safe_remove_record("Products", product_id)
    return {
        "deleted_id": product_id,
        "message": f"Product '{deleted_name}' deleted.",
    }
