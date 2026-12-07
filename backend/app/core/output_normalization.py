import json
from typing import Any

MAX_NORMALIZE_DEPTH = 4
MALFORMED_OUTPUT_PREFIX = "Malformed UiPath output:"


def _try_unwrap_json_string(value: str) -> tuple[bool, Any]:
    """
    Unwrap a string only when it is explicitly delimited as a JSON string
    (``"..."``) or embedded JSON object/array (``{...}`` / ``[...]``) and parses cleanly.
    Leaves plain strings, numeric/boolean-like strings, and strings with
    internal unescaped quotes completely untouched.
    """
    stripped = value.strip()
    if len(stripped) < 2:
        return False, value

    if stripped.startswith('"') and stripped.endswith('"'):
        try:
            parsed = json.loads(stripped)
        except ValueError:
            return False, value
        if isinstance(parsed, str):
            return True, parsed
        return False, value

    if (stripped.startswith("{") and stripped.endswith("}")) or (
        stripped.startswith("[") and stripped.endswith("]")
    ):
        try:
            parsed = json.loads(stripped)
        except ValueError:
            return False, value
        if isinstance(parsed, (dict, list)):
            return True, parsed
        return False, value

    return False, value


def normalize_output_value(value: Any, _depth: int = 0) -> Any:
    """Recursively normalize doubly-encoded JSON string values without altering ordinary strings."""
    if _depth >= MAX_NORMALIZE_DEPTH:
        return value
    if isinstance(value, dict):
        return {str(k): normalize_output_value(v, _depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [normalize_output_value(item, _depth + 1) for item in value]
    if isinstance(value, str):
        changed, unwrapped = _try_unwrap_json_string(value)
        if changed:
            return normalize_output_value(unwrapped, _depth + 1)
        return value
    return value


def normalize_output_arguments(raw: Any) -> dict[str, Any]:
    """
    Parse and normalize UiPath Orchestrator OutputArguments into a structured dict.
    Handles raw dicts, JSON strings, doubly-serialized JSON strings, and quoted string values.
    """
    current = raw
    for _ in range(MAX_NORMALIZE_DEPTH):
        if isinstance(current, dict):
            return {str(k): normalize_output_value(v) for k, v in current.items()}
        if isinstance(current, str):
            stripped = current.strip()
            if not stripped:
                return {}
            try:
                current = json.loads(stripped)
            except ValueError:
                return {}
            continue
        if current is None:
            return {}
        return {"value": normalize_output_value(current)}

    if isinstance(current, dict):
        return {str(k): normalize_output_value(v) for k, v in current.items()}
    return {}


def parse_output_arguments_with_status(raw: Any) -> tuple[dict[str, Any], str | None]:
    """
    Parse and normalize UiPath Orchestrator OutputArguments while reporting whether
    a non-empty payload was malformed (invalid JSON or non-object root).
    """
    if raw is None:
        return {}, None
    if isinstance(raw, str):
        stripped = raw.strip()
        if not stripped:
            return {}, None
        normalized = normalize_output_arguments(stripped)
        if not normalized:
            # Distinguish legitimately empty JSON object "{}" from malformed payload
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, dict) and parsed == {}:
                    return {}, None
            except ValueError:
                pass
            return {}, f"{MALFORMED_OUTPUT_PREFIX} OutputArguments could not be parsed as a JSON object."
        return normalized, None
    if isinstance(raw, dict):
        return normalize_output_arguments(raw), None
    return {}, f"{MALFORMED_OUTPUT_PREFIX} Expected JSON object for OutputArguments, got {type(raw).__name__}."


def _scalar_str_or_error(val: Any, field_name: str) -> tuple[str | None, str | None]:
    if val is None:
        return None, None
    if isinstance(val, (dict, list)):
        return None, f"{MALFORMED_OUTPUT_PREFIX} Field '{field_name}' must be a scalar value, not {type(val).__name__}."
    text = str(val).strip()
    return (text if text else None), None


def parse_order_lookup_result(
    output_arguments: dict[str, Any] | None,
    *,
    error_details: str | None = None,
    action: str | None = None,
    status: str | None = None,
) -> dict[str, Any] | None:
    """
    Extract a structured OrderLookupResultOut payload from normalized execution output arguments.
    Returns None when the job does not represent an order-lookup result (e.g., legacy v1.0.0 jobs).
    """
    is_order_action = (action or "").strip().lower() == "order_status_lookup"

    if error_details and error_details.startswith(MALFORMED_OUTPUT_PREFIX):
        return {
            "lookup_status": "MALFORMED",
            "reference_id": None,
            "order_status": None,
            "tracking_number": None,
            "estimated_delivery": None,
            "summary": None,
            "error_message": error_details,
        }

    args = output_arguments or {}
    has_order_keys = any(
        k in args for k in ("out_orderStatus", "out_trackingNumber", "out_estimatedDelivery")
    )

    if not args:
        if is_order_action and status == "SUCCEEDED":
            msg = f"{MALFORMED_OUTPUT_PREFIX} UiPath completed without returning order lookup output arguments."
            return {
                "lookup_status": "MALFORMED",
                "reference_id": None,
                "order_status": None,
                "tracking_number": None,
                "estimated_delivery": None,
                "summary": None,
                "error_message": msg,
            }
        return None

    if not has_order_keys and not is_order_action:
        return None

    ref_id, err_ref = _scalar_str_or_error(args.get("out_referenceId"), "out_referenceId")
    order_status, err_os = _scalar_str_or_error(args.get("out_orderStatus"), "out_orderStatus")
    tracking, err_trk = _scalar_str_or_error(args.get("out_trackingNumber"), "out_trackingNumber")
    est_delivery, err_eta = _scalar_str_or_error(args.get("out_estimatedDelivery"), "out_estimatedDelivery")
    summary, err_sum = _scalar_str_or_error(args.get("out_summary"), "out_summary")

    first_err = err_ref or err_os or err_trk or err_eta or err_sum
    if first_err:
        return {
            "lookup_status": "MALFORMED",
            "reference_id": ref_id,
            "order_status": order_status,
            "tracking_number": tracking,
            "estimated_delivery": est_delivery,
            "summary": summary,
            "error_message": first_err,
        }

    if not order_status:
        msg = f"{MALFORMED_OUTPUT_PREFIX} Required field 'out_orderStatus' is missing or empty."
        return {
            "lookup_status": "MALFORMED",
            "reference_id": ref_id,
            "order_status": None,
            "tracking_number": tracking,
            "estimated_delivery": est_delivery,
            "summary": summary,
            "error_message": msg,
        }

    normalized_status = order_status.upper().replace(" ", "_")
    if normalized_status in ("MISSING_ORDER_REFERENCE", "MISSING_REFERENCE", "NO_ORDER_REFERENCE"):
        lookup_status = "MISSING_REFERENCE"
    elif normalized_status in ("NOT_FOUND", "UNKNOWN", "UNKNOWN_ORDER", "ORDER_NOT_FOUND"):
        lookup_status = "NOT_FOUND"
    else:
        lookup_status = "FOUND"

    return {
        "lookup_status": lookup_status,
        "reference_id": ref_id,
        "order_status": order_status,
        "tracking_number": tracking,
        "estimated_delivery": est_delivery,
        "summary": summary,
        "error_message": None,
    }


def normalize_optional_output_arguments(raw: Any) -> dict[str, Any] | None:
    """Normalize optional output_arguments field for storage and API responses, preserving None."""
    if raw is None:
        return None
    if isinstance(raw, str) and not raw.strip():
        return None
    return normalize_output_arguments(raw)
