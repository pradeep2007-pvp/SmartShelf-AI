"""FastAPI endpoints for Batch CRUD, remaining expiry days, and product stock totals."""

from fastapi import APIRouter, Path, Query, status

from schemas import BatchCreate, BatchUpdate, ErrorResponse
from services import batch_service

router = APIRouter(prefix="/api/batches", tags=["Batches"])


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Add a new product batch",
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
def add_batch(payload: BatchCreate):
    """Creates a batch lot with validated manufacturing/expiry dates and quantity."""
    return batch_service.create_batch(payload)


@router.get(
    "",
    status_code=status.HTTP_200_OK,
    summary="List batches with remaining expiry days",
)
def get_batches(
    product_id: int | None = Query(default=None, gt=0, description="Optional product ID filter"),
):
    """Lists batches sorted by nearest expiry date with remaining days and risk classification."""
    return batch_service.list_batches(product_id=product_id)


@router.get(
    "/product/{product_id}",
    status_code=status.HTTP_200_OK,
    summary="Find batches by product & calculate total stock",
    responses={404: {"model": ErrorResponse}},
)
def find_batches_by_product(product_id: int = Path(..., gt=0)):
    """Returns all batches for a product along with total, sellable, and expired stock."""
    return batch_service.get_batches_by_product(product_id)


@router.get(
    "/{batch_id}",
    status_code=status.HTTP_200_OK,
    summary="Get individual batch details",
    responses={404: {"model": ErrorResponse}},
)
def get_batch(batch_id: int = Path(..., gt=0)):
    """Returns a single batch with remaining expiry days."""
    return batch_service.get_batch_by_id(batch_id)


@router.put(
    "/{batch_id}",
    status_code=status.HTTP_200_OK,
    summary="Update a batch record",
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
def update_batch(
    payload: BatchUpdate,
    batch_id: int = Path(..., gt=0),
):
    """Updates batch details and records stock adjustments when quantity changes."""
    return batch_service.update_batch(batch_id, payload)


@router.delete(
    "/{batch_id}",
    status_code=status.HTTP_200_OK,
    summary="Delete a batch record",
    responses={404: {"model": ErrorResponse}},
)
def delete_batch(batch_id: int = Path(..., gt=0)):
    """Deletes a batch record by ID."""
    return batch_service.delete_batch(batch_id)
