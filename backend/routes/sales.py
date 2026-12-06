"""FastAPI endpoints for recording FEFO sales, viewing revenue, and product-wise sales."""

from datetime import date

from fastapi import APIRouter, Path, Query, status

from schemas import ErrorResponse, SaleCreate
from services import sales_service

router = APIRouter(prefix="/api/sales", tags=["Sales"])


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Record a product sale with FEFO batch allocation",
    responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
def record_sale(payload: SaleCreate):
    """
    Records a sale atomically:
    - Allocates non-expired batches in FEFO order when batch_id is omitted.
    - Blocks expired batches and overselling.
    - Reduces batch stock and logs Stock_Movements.
    """
    return sales_service.record_sale(payload)


@router.get(
    "",
    status_code=status.HTTP_200_OK,
    summary="List recorded sales and sale items",
)
def list_sales(
    start_date: date | None = Query(default=None, description="Start date filter (YYYY-MM-DD)"),
    end_date: date | None = Query(default=None, description="End date filter (YYYY-MM-DD)"),
):
    """Lists sales invoices and batch-allocated line items."""
    return sales_service.list_sales(
        start_date=start_date.isoformat() if start_date else None,
        end_date=end_date.isoformat() if end_date else None,
    )


@router.get(
    "/summary",
    status_code=status.HTTP_200_OK,
    summary="Calculate total, daily, and monthly revenue & profit",
)
def sales_summary():
    """Returns total revenue, cost, gross profit, and daily/monthly totals."""
    return sales_service.get_sales_summary()


@router.get(
    "/product-summary",
    status_code=status.HTTP_200_OK,
    summary="Calculate product-wise sales breakdown",
)
def product_wise_sales():
    """Returns units sold, revenue, cost, and gross profit per product."""
    return sales_service.get_product_wise_sales()


@router.get(
    "/{sale_id}",
    status_code=status.HTTP_200_OK,
    summary="View individual sale invoice",
    responses={404: {"model": ErrorResponse}},
)
def get_sale(sale_id: int = Path(..., gt=0)):
    """Returns a single sale invoice and its Sale_Items."""
    return sales_service.get_sale_by_id(sale_id)
