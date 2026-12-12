"""End-to-end order processing pipeline and safe Excel-ready CSV exporter."""

from __future__ import annotations

import csv
import io
from typing import Any, Dict, List, Optional

from .chunker import build_batches, segment_messages
from .llm_client import parse_batch_with_llm
from .validator import validate_parsed_batch


FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _sanitize_csv_cell(value: Any) -> str:
    text = "" if value is None else str(value)
    if text and text[0] in FORMULA_PREFIXES:
        return "'" + text
    return text


def _format_quantity_value(qty: Any) -> str:
    if isinstance(qty, int):
        return str(qty)
    try:
        num = float(qty)
        if abs(num - round(num)) < 1e-6:
            return str(int(round(num)))
        return f"{num:g}"
    except (TypeError, ValueError):
        return str(qty or "")


def compute_summary(
    total_messages: int,
    clean_orders: List[Dict[str, Any]],
    review_items: List[Dict[str, Any]],
) -> Dict[str, Any]:
    unique_shops = {
        str(row.get("shop_name", "")).strip().lower()
        for row in clean_orders
        if str(row.get("shop_name", "")).strip()
    }
    return {
        "total_messages": total_messages,
        "clean_order_rows": len(clean_orders),
        "review_items_count": len(review_items),
        "unique_clean_shops": len(unique_shops),
    }


def process_segmented_batch(
    batch_messages: List[str],
    *,
    provider: Optional[str] = None,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
) -> Dict[str, Any]:
    """Process one already-segmented batch of WhatsApp messages via LLM + validator."""
    cleaned_msgs = [str(m).strip() for m in (batch_messages or []) if str(m).strip()]
    if not cleaned_msgs:
        return {
            "clean_orders": [],
            "review_items": [],
            "provider_info": None,
            "summary": compute_summary(0, [], []),
        }

    parsed_messages, provider_info = parse_batch_with_llm(
        cleaned_msgs,
        provider=provider,
        api_key=api_key,
        model=model,
    )
    clean_orders, review_items = validate_parsed_batch(cleaned_msgs, parsed_messages)

    return {
        "clean_orders": clean_orders,
        "review_items": review_items,
        "provider_info": provider_info,
        "summary": compute_summary(len(cleaned_msgs), clean_orders, review_items),
    }


def process_order_batch(
    raw_text: str,
    *,
    provider: Optional[str] = None,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
    max_messages_per_batch: int = 18,
) -> Dict[str, Any]:
    """Process a raw pasted batch of WhatsApp messages end-to-end."""
    all_messages = segment_messages(raw_text)
    if not all_messages:
        return {
            "clean_orders": [],
            "review_items": [],
            "provider_info": None,
            "summary": compute_summary(0, [], []),
        }

    batches = build_batches(raw_text, max_messages_per_batch=max_messages_per_batch)
    all_clean: List[Dict[str, Any]] = []
    all_review: List[Dict[str, Any]] = []
    provider_info: Optional[Dict[str, str]] = None

    for batch in batches:
        result = process_segmented_batch(
            batch,
            provider=provider,
            api_key=api_key,
            model=model,
        )
        all_clean.extend(result["clean_orders"])
        all_review.extend(result["review_items"])
        if result.get("provider_info"):
            provider_info = result["provider_info"]

    return {
        "clean_orders": all_clean,
        "review_items": all_review,
        "provider_info": provider_info,
        "summary": compute_summary(len(all_messages), all_clean, all_review),
    }


def orders_to_csv(
    clean_orders: List[Dict[str, Any]],
    *,
    include_unit_in_quantity: bool = False,
) -> str:
    """
    Serialize clean order rows into an Excel-safe UTF-8 CSV with the four required columns:
    Shop Name, Product, Quantity (Base Units), Notes.
    """
    output = io.StringIO()
    # Prepend UTF-8 BOM so Microsoft Excel on Windows opens UTF-8 characters cleanly.
    output.write("\ufeff")
    writer = csv.writer(output, lineterminator="\r\n")
    writer.writerow(["Shop Name", "Product", "Quantity (Base Units)", "Notes"])

    for row in clean_orders or []:
        qty_str = _format_quantity_value(row.get("quantity"))
        if include_unit_in_quantity:
            unit_lbl = str(row.get("unit_label") or row.get("base_unit") or "").strip()
            qty_cell = f"{qty_str} {unit_lbl}".strip()
        else:
            qty_cell = qty_str

        writer.writerow(
            [
                _sanitize_csv_cell(row.get("shop_name", "")),
                _sanitize_csv_cell(row.get("product", "")),
                _sanitize_csv_cell(qty_cell),
                _sanitize_csv_cell(row.get("notes", "")),
            ]
        )

    return output.getvalue()
