"""Flask web application for converting messy WhatsApp orders into a clean CSV."""

from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
from typing import Any, Dict

from flask import Flask, Response, jsonify, render_template, request

from order_processor.catalog import (
    CATALOG_BY_SKU,
    catalog_as_dicts,
    convert_to_base_units,
)
from order_processor.chunker import build_batches, segment_messages
from order_processor.llm_client import (
    LLMAPIError,
    LLMConfigError,
    get_server_capabilities,
)
from order_processor.pipeline import (
    orders_to_csv,
    process_order_batch,
    process_segmented_batch,
)
from order_processor.sample_data import (
    SAMPLE_MESSAGES,
    SAMPLE_TEXT,
    get_offline_sample_preview,
)
from order_processor.validator import clean_notes, is_valid_shop_name


def _load_local_env() -> None:
    """Load key=value pairs from .env if present (without external dependencies)."""
    env_path = Path(__file__).resolve().parent / ".env"
    if not env_path.is_file():
        return
    try:
        for line in env_path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, val = stripped.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
    except OSError:
        pass


_load_local_env()

BASE_DIR = Path(__file__).resolve().parent
app = Flask(
    __name__,
    template_folder=str(BASE_DIR / "templates"),
    static_folder=str(BASE_DIR / "static"),
)
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024  # 2 MB cap


@app.get("/")
def index() -> str:
    return render_template(
        "index.html",
        capabilities=get_server_capabilities(),
        catalog=catalog_as_dicts(),
    )


@app.get("/api/health")
def health() -> Response:
    return jsonify({"status": "ok"})


@app.get("/api/status")
def status() -> Response:
    return jsonify(
        {
            "capabilities": get_server_capabilities(),
            "catalog": catalog_as_dicts(),
        }
    )


@app.get("/api/sample")
def get_sample() -> Response:
    return jsonify(
        {
            "sample_text": SAMPLE_TEXT,
            "message_count": len(SAMPLE_MESSAGES),
        }
    )


@app.post("/api/sample-preview")
def sample_preview() -> Response:
    return jsonify(get_offline_sample_preview())


@app.post("/api/segment")
def segment_input() -> tuple[Response, int] | Response:
    payload: Dict[str, Any] = request.get_json(silent=True) or {}
    raw_text = str(payload.get("raw_text") or "")
    if not raw_text.strip():
        return jsonify({"error": "Please paste one or more WhatsApp messages first."}), 400
    if len(raw_text) > 150_000:
        return jsonify({"error": "Input is too large (limit 150,000 characters per upload)."}), 400

    messages = segment_messages(raw_text)
    batches = build_batches(raw_text, max_messages_per_batch=18)
    return jsonify(
        {
            "total_messages": len(messages),
            "batch_count": len(batches),
            "batches": batches,
        }
    )


@app.post("/api/process-batch")
def process_single_batch() -> tuple[Response, int] | Response:
    payload: Dict[str, Any] = request.get_json(silent=True) or {}
    messages = payload.get("messages")
    if not isinstance(messages, list) or not messages:
        return jsonify({"error": "No messages provided in batch."}), 400
    if len(messages) > 35:
        return jsonify({"error": "Batch size exceeds maximum of 35 messages."}), 400

    provider = payload.get("provider")
    api_key = payload.get("api_key")
    model = payload.get("model")

    try:
        result = process_segmented_batch(
            [str(m) for m in messages],
            provider=provider,
            api_key=api_key,
            model=model,
        )
        return jsonify(result)
    except LLMConfigError as exc:
        return jsonify({"error": str(exc), "code": "missing_api_key"}), 400
    except LLMAPIError as exc:
        return jsonify({"error": str(exc), "code": "llm_error"}), 502


@app.post("/api/process")
def process_all() -> tuple[Response, int] | Response:
    payload: Dict[str, Any] = request.get_json(silent=True) or {}
    raw_text = str(payload.get("raw_text") or "")
    if not raw_text.strip():
        return jsonify({"error": "Please paste one or more WhatsApp messages first."}), 400
    if len(raw_text) > 150_000:
        return jsonify({"error": "Input is too large (limit 150,000 characters)."}), 400

    provider = payload.get("provider")
    api_key = payload.get("api_key")
    model = payload.get("model")

    try:
        result = process_order_batch(
            raw_text,
            provider=provider,
            api_key=api_key,
            model=model,
        )
        return jsonify(result)
    except LLMConfigError as exc:
        return jsonify({"error": str(exc), "code": "missing_api_key"}), 400
    except LLMAPIError as exc:
        return jsonify({"error": str(exc), "code": "llm_error"}), 502


@app.post("/api/resolve-review")
def resolve_review_item() -> tuple[Response, int] | Response:
    """
    Validate and convert a manually resolved review item (e.g., picking Surf Excel 500g vs 1kg)
    through the same deterministic unit-math engine before adding it to Clean Orders.
    """
    payload: Dict[str, Any] = request.get_json(silent=True) or {}
    sku = str(payload.get("sku") or "").strip()
    shop_name = str(payload.get("shop_name") or "").strip()
    notes = clean_notes(payload.get("notes"))
    source_message = str(payload.get("source_message") or "")
    qty_unit = str(payload.get("quantity_unit") or "base")

    if not is_valid_shop_name(shop_name):
        return jsonify({"error": "Please enter a valid retail shop name."}), 400
    if sku not in CATALOG_BY_SKU:
        return jsonify({"error": f"Invalid catalog SKU '{sku}'."}), 400

    try:
        qty_val = float(payload.get("quantity_value"))
    except (TypeError, ValueError):
        return jsonify({"error": "Quantity must be a positive number."}), 400

    product = CATALOG_BY_SKU[sku]
    base_qty, conv_error = convert_to_base_units(product, qty_val, qty_unit)
    if conv_error or base_qty is None:
        return jsonify({"error": conv_error or "Unable to convert quantity."}), 400

    return jsonify(
        {
            "order_row": {
                "id": f"resolved-{os.urandom(4).hex()}",
                "shop_name": shop_name,
                "sku": product.sku,
                "product": product.format_label(),
                "product_name": product.name,
                "quantity": base_qty,
                "base_unit": product.base_unit,
                "unit_label": product.unit_label(base_qty),
                "notes": notes,
                "source_message": source_message,
                "conversion_note": f"Resolved by staff: {base_qty} {product.unit_label(base_qty)}",
            }
        }
    )


@app.post("/api/export-csv")
def export_csv() -> tuple[Response, int] | Response:
    payload: Dict[str, Any] = request.get_json(silent=True) or {}
    clean_orders = payload.get("clean_orders")
    if not isinstance(clean_orders, list):
        return jsonify({"error": "Invalid clean_orders payload."}), 400

    include_unit = bool(payload.get("include_unit_in_quantity", False))
    csv_body = orders_to_csv(clean_orders, include_unit_in_quantity=include_unit)
    date_tag = datetime.now().strftime("%Y-%m-%d")
    return Response(
        csv_body,
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="whatsapp_orders_{date_tag}.csv"',
            "Cache-Control": "no-store",
        },
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
