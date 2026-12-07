import json
from functools import lru_cache
from pathlib import Path

from app.models.schemas import MockOrderOut, MockOrderLookupContractOut

_MOCK_ORDERS_PATH = Path(__file__).resolve().parent.parent / "data" / "mock_orders.json"


@lru_cache(maxsize=1)
def _load_mock_orders() -> tuple[MockOrderOut, ...]:
    raw_items = json.loads(_MOCK_ORDERS_PATH.read_text(encoding="utf-8"))
    return tuple(MockOrderOut(**item) for item in raw_items)


def list_mock_orders() -> list[MockOrderOut]:
    """Return all mock test orders used for Phase 3.2 Order Status Lookup automation."""
    return list(_load_mock_orders())


def lookup_mock_order(
    order_reference: str | None,
    reference_id: str | None = None,
) -> MockOrderLookupContractOut:
    """
    Look up a mock order using the exact UiPath output contract:
    - out_referenceId
    - out_orderStatus
    - out_trackingNumber
    - out_estimatedDelivery
    - out_summary
    Handles valid orders, unknown references, and missing order references deterministically.
    """
    cleaned_ref = (order_reference or "").strip()
    out_ref = (reference_id or cleaned_ref or "UNSPECIFIED").strip()

    if not cleaned_ref:
        return MockOrderLookupContractOut(
            found=False,
            order=None,
            out_referenceId=out_ref,
            out_orderStatus="MISSING_ORDER_REFERENCE",
            out_trackingNumber="",
            out_estimatedDelivery="",
            out_summary="Order reference is missing; unable to look up shipment status.",
        )

    target = cleaned_ref.upper()
    for order in _load_mock_orders():
        if order.order_reference.upper() == target:
            return MockOrderLookupContractOut(
                found=True,
                order=order,
                out_referenceId=(reference_id or order.order_reference).strip(),
                out_orderStatus=order.order_status,
                out_trackingNumber=order.tracking_number,
                out_estimatedDelivery=order.estimated_delivery,
                out_summary=(
                    f"Order {order.order_reference} for {order.customer_name} is {order.order_status}. "
                    f"Tracking: {order.tracking_number}. Estimated delivery: {order.estimated_delivery}."
                ),
            )

    return MockOrderLookupContractOut(
        found=False,
        order=None,
        out_referenceId=out_ref,
        out_orderStatus="NOT_FOUND",
        out_trackingNumber="",
        out_estimatedDelivery="",
        out_summary=f"No order matching reference '{cleaned_ref}' was found in the mock order catalog.",
    )
