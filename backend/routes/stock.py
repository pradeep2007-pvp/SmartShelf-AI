"""FastAPI endpoints for stock movements, current available inventory, and low-stock products."""

from fastapi import APIRouter, Query, status

from schemas import ErrorResponse, StockInRequest, StockOutRequest
from services import stock_service

router = APIRouter(prefix="/api/stock", tags=["Stock Management"])


@router.post(
    "/in",
    status_code=status.HTTP_201_CREATED,
    summary="Record stock-in receipt against a batch",
    responses={404: {"model": ErrorResponse}},
)
def stock_in(payload: StockInRequest):
    """Increases batch stock and logs an IN record in Stock_Movements."""
    return stock_service.record_stock_in(payload)


@router.post(
    "/out",
    status_code=status.HTTP_201_CREATED,
    summary="Record stock-out / quarantine / disposal against a batch",
    responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
def stock_out(payload: StockOutRequest):
    """Decreases batch stock safely and logs a Stock_Movements entry."""
    return stock_service.record_stock_out(payload)


@router.get(
    "/movements",
    status_code=status.HTTP_200_OK,
    summary="List stock-in and stock-out movements",
)
def list_movements(
    product_id: int | None = Query(default=None, gt=0),
    batch_id: int | None = Query(default=None, gt=0),
    movement_type: str | None = Query(default=None),
):
    """Lists Stock_Movements ordered newest first."""
    return stock_service.list_stock_movements(
        product_id=product_id,
        batch_id=batch_id,
        movement_type=movement_type,
    )


@router.get(
    "/inventory",
    status_code=status.HTTP_200_OK,
    summary="Calculate current available inventory per product",
)
def available_inventory():
    """Returns sellable (non-expired), expired, and total stock per product."""
    return stock_service.get_available_inventory()


@router.get(
    "/low-stock",
    status_code=status.HTTP_200_OK,
    summary="Identify low-stock products",
)
def low_stock_products():
    """Returns products whose sellable stock is at or below low_stock_threshold."""
    return stock_service.get_low_stock_products()
