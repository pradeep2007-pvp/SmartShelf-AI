"""FastAPI endpoints for Product CRUD, search, category filtering, and product batches."""

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy.orm import Session

from database import get_session
from schemas import ErrorResponse, ProductCreate, ProductUpdate
from services import batch_service, product_service

router = APIRouter(prefix="/api/products", tags=["Products"])


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Add a new product",
    responses={409: {"model": ErrorResponse}},
)
def add_product(payload: ProductCreate, db: Session = Depends(get_session)):
    """Creates a product with validated name, barcode, purchase cost, and selling price."""
    return product_service.create_product(payload, db=db)


@router.get(
    "",
    status_code=status.HTTP_200_OK,
    summary="List, search, and filter products",
)
def get_products(
    search: str | None = Query(default=None, description="Search by product name, SKU, or barcode"),
    category: str | None = Query(default=None, description="Filter by exact product category"),
    db: Session = Depends(get_session),
):
    """Returns all products with aggregated batch stock quantities."""
    return product_service.list_products(search=search, category=category, db=db)


@router.get(
    "/{product_id}",
    status_code=status.HTTP_200_OK,
    summary="Get individual product details",
    responses={404: {"model": ErrorResponse}},
)
def get_product(
    product_id: int = Path(..., gt=0),
    db: Session = Depends(get_session),
):
    """Returns a single product, total batch stock, and its enriched batches."""
    return product_service.get_product_by_id(product_id, db=db)


@router.put(
    "/{product_id}",
    status_code=status.HTTP_200_OK,
    summary="Update an existing product",
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
def update_product(
    payload: ProductUpdate,
    product_id: int = Path(..., gt=0),
    db: Session = Depends(get_session),
):
    """Updates product details and pricing."""
    return product_service.update_product(product_id, payload, db=db)


@router.delete(
    "/{product_id}",
    status_code=status.HTTP_200_OK,
    summary="Delete a product",
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
def delete_product(
    product_id: int = Path(..., gt=0),
    db: Session = Depends(get_session),
):
    """Deletes a product by ID (cascades batches unless referenced by sales)."""
    return product_service.delete_product(product_id, db=db)


@router.get(
    "/{product_id}/batches",
    status_code=status.HTTP_200_OK,
    summary="Find batches by product with total stock",
    responses={404: {"model": ErrorResponse}},
)
def get_product_batches(product_id: int = Path(..., gt=0)):
    """Returns all batches for a product, remaining expiry days, and total stock."""
    return batch_service.get_batches_by_product(product_id)
