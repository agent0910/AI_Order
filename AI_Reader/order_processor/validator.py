"""Deterministic validation, anti-guessing guardrails, and base-unit math."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple
import uuid

from .catalog import (
    CATALOG_BY_SKU,
    Product,
    convert_to_base_units,
    normalize_unit,
)

INVALID_SHOP_TOKENS = {
    "",
    "unknown",
    "unknown shop",
    "no name",
    "none",
    "null",
    "n/a",
    "na",
    "anonymous",
    "unidentified",
    "missing",
    "customer",
    "shop",
    "retailer",
    "sir",
    "bhaiya",
    "bhai",
}

PHONE_LIKE_RE = re.compile(r"^(?:\+?\d[\d\s\-xX*().]{5,})$")

# Explicit variant size keywords to guard against silent variant substitution
SURF_500G_RE = re.compile(
    r"(?:\b500\s*(?:g|gm|gms|gram|grams)?\b|\bhalf\s*(?:kg|kilo)\b|\baadha\s*(?:kg|kilo)\b|\b0\.5\s*(?:kg|kilo)\b|\bchh?ota\b)",
    re.IGNORECASE,
)
SURF_1KG_RE = re.compile(
    r"(?:\b1\s*(?:kg|kgs|kilo|kilos)\b|\b1000\s*(?:g|gm|gms|gram)\b|\bek\s*(?:kg|kilo)\b|\bbada\b)",
    re.IGNORECASE,
)

CONFLICTING_SIZE_RULES: Dict[str, Tuple[re.Pattern[str], str]] = {
    "P01": (re.compile(r"\b(?:50|100|150|200|250|500)\s*(?:g|gm|gms|gram)\b|\b1\s*kg\b", re.IGNORECASE), "80g"),
    "P03": (re.compile(r"\b(?:140|280|420|560)\s*(?:g|gm|gms|gram)\b|\bfamily\s*pack\b", re.IGNORECASE), "70g"),
    "P04": (re.compile(r"\b(?:200|250|300|330|500|600)\s*ml\b|\b(?:1|1\.25|1\.5|2|2\.25)\s*(?:l|ltr|litre|liter)s?\b|\b\d+\s*ml\s*can\b|\bcoke\s+cans?\b", re.IGNORECASE), "750ml"),
    "P05": (re.compile(r"\b(?:20|50|200|250|500)\s*(?:g|gm|gms|gram)\b|\b1\s*kg\b", re.IGNORECASE), "100g"),
    "P06": (re.compile(r"\b(?:200|500)\s*(?:g|gm|gms|gram)\b|\b(?:2|5)\s*kg\b", re.IGNORECASE), "1kg"),
    "P09": (re.compile(r"\b(?:100|150|200|250|600)\s*(?:g|gm|gms|gram)\b", re.IGNORECASE), "75g"),
    "P10": (re.compile(r"\b(?:200|250|300|500|600|750)\s*ml\b|\b(?:1|1\.25|1\.5)\s*(?:l|ltr|litre|liter)s?\b|\b\d+\s*ml\s*can\b", re.IGNORECASE), "2L"),
    "P11": (re.compile(r"\b(?:1|2|10|25|50)\s*(?:kg|kilo)\b", re.IGNORECASE), "5kg"),
}

CANCELLATION_MSG_RE = re.compile(
    r"\b(?:cancel|cancelled|canceled|nahi\s+chahiye|mat\s+bhejna|hata\s+do|radd|remove\s+.*previous)\b",
    re.IGNORECASE,
)
REPEAT_ORDER_RE = re.compile(
    r"\b(?:same\s+as\s+last|repeat\s+(?:last|previous)|pichle\s+hafte|last\s+week\s+order|pehle\s+jaisa)\b",
    re.IGNORECASE,
)


def is_valid_shop_name(shop_name: Optional[str]) -> bool:
    if not shop_name:
        return False
    cleaned = re.sub(r"\s+", " ", str(shop_name)).strip(" -:.,;()[]{}")
    lowered = cleaned.lower()
    if lowered in INVALID_SHOP_TOKENS:
        return False
    if PHONE_LIKE_RE.match(cleaned):
        return False
    # Reject strings that are just masked numbers/digits or "sent from +91..."
    if re.search(r"(?:sent\s+from|no\s+name|\+91|\d{4,})", lowered):
        # Allow genuine shop names that happen to include a short number like "Shop 24",
        # but block masked/full phone numbers or "no name" phrases.
        digits_or_mask = len(re.findall(r"[\dX*]", cleaned))
        letters = len(re.findall(r"[a-zA-Z]", cleaned))
        if digits_or_mask >= 6 or "no name" in lowered or "sent from" in lowered:
            return False
        if letters < 2:
            return False
    return len(re.findall(r"[a-zA-Z]", cleaned)) >= 2


def clean_shop_display(shop_name: Optional[str], sender_contact: Optional[str]) -> str:
    if is_valid_shop_name(shop_name):
        return re.sub(r"\s+", " ", str(shop_name)).strip(" -:.,;")
    if sender_contact:
        return f"Unknown ({str(sender_contact).strip()})"
    return "Unknown Shop"


def clean_notes(notes: Optional[str]) -> str:
    if not notes:
        return ""
    cleaned = re.sub(r"\s+", " ", str(notes)).strip()
    if cleaned.lower() in {"none", "null", "n/a", "na", "-"}:
        return ""
    return cleaned


def _make_review_item(
    *,
    original_message: str,
    shop_name: Optional[str],
    sender_contact: Optional[str],
    issue_category: str,
    reason: str,
    resolution_type: str = "dismiss_only",
    raw_item_text: str = "",
    candidate_skus: Optional[List[str]] = None,
    quantity_value: Optional[float] = None,
    quantity_unit: Optional[str] = None,
    notes: str = "",
    parsed_preview_items: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    return {
        "id": uuid.uuid4().hex[:10],
        "original_message": original_message,
        "shop_name": shop_name.strip() if is_valid_shop_name(shop_name) else "",
        "shop_display": clean_shop_display(shop_name, sender_contact),
        "sender_contact": (sender_contact or "").strip(),
        "issue_category": issue_category,
        "reason": reason,
        "resolution_type": resolution_type,
        "raw_item_text": raw_item_text,
        "candidate_skus": candidate_skus or [],
        "quantity_value": quantity_value,
        "quantity_unit": quantity_unit or "",
        "notes": notes,
        "parsed_preview_items": parsed_preview_items or [],
    }


def _check_deterministic_ambiguity(
    matched_sku: Optional[str],
    raw_item_text: str,
    candidate_skus: List[str],
) -> Tuple[Optional[str], List[str], Optional[str]]:
    """
    Guard against LLM guessing on multi-SKU brands (Surf Excel) or mismatched sizes.
    Returns (verified_sku, candidate_skus, error_reason).
    """
    text = raw_item_text or ""
    lowered = text.lower()

    # Trap #2: Surf Excel MUST explicitly specify 500g or 1kg
    if matched_sku in ("P07", "P08") or "surf" in lowered:
        has_500 = bool(SURF_500G_RE.search(text))
        has_1kg = bool(SURF_1KG_RE.search(text))
        if has_500 and not has_1kg:
            return "P07", ["P07"], None
        if has_1kg and not has_500:
            return "P08", ["P08"], None
        return (
            "AMBIGUOUS",
            ["P07", "P08"],
            'Product "Surf Excel" is ambiguous: catalog has both Surf Excel 500g (P07) and Surf Excel 1kg (P08). Staff must confirm pack size.',
        )

    if matched_sku == "AMBIGUOUS":
        cands = [s for s in candidate_skus if s in CATALOG_BY_SKU]
        cand_desc = ", ".join(
            f"{CATALOG_BY_SKU[s].name} ({s})" for s in cands
        ) or "multiple catalog items"
        return (
            "AMBIGUOUS",
            cands,
            f'Ambiguous product "{raw_item_text}": matches {cand_desc}. Staff must confirm exact SKU.',
        )

    if not matched_sku or matched_sku == "UNLISTED" or matched_sku not in CATALOG_BY_SKU:
        return (
            "UNLISTED",
            [],
            f'Product "{raw_item_text or "unknown item"}" could not be matched strictly to the 11-item catalog (P01–P11).',
        )

    # Check if customer asked for a pack size that does not match the catalog SKU
    rule = CONFLICTING_SIZE_RULES.get(matched_sku)
    if rule:
        pattern, expected_size = rule
        match = pattern.search(text)
        if match:
            product = CATALOG_BY_SKU[matched_sku]
            return (
                "UNLISTED",
                [matched_sku],
                f'Size mismatch for "{raw_item_text}": customer mentioned "{match.group(0)}", but catalog only lists {product.name} ({expected_size}).',
            )

    return matched_sku, [matched_sku], None


def _build_conversion_note(product: Product, raw_qty: float, raw_unit: Optional[str], base_qty: int | float) -> str:
    norm_unit = normalize_unit(raw_unit)
    qty_str = f"{int(raw_qty)}" if abs(raw_qty - round(raw_qty)) < 1e-6 else f"{raw_qty:g}"
    base_str = f"{int(base_qty)}" if isinstance(base_qty, int) or abs(base_qty - round(base_qty)) < 1e-6 else f"{base_qty:g}"
    if norm_unit in product.pack_conversions:
        factor = product.pack_conversions[norm_unit]
        if factor != 1:
            factor_str = f"{int(factor)}" if abs(factor - round(factor)) < 1e-6 else f"{factor:g}"
            return f"{qty_str} {raw_unit or norm_unit} × {factor_str} = {base_str} {product.unit_label(base_qty)}"
    return f"{base_str} {product.unit_label(base_qty)}"


def validate_parsed_batch(
    raw_messages: List[str],
    parsed_messages: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Validate LLM-extracted message objects deterministically.
    Returns (clean_orders, review_items).
    """
    clean_orders: List[Dict[str, Any]] = []
    review_items: List[Dict[str, Any]] = []

    by_index: Dict[int, Dict[str, Any]] = {}
    for entry in parsed_messages or []:
        if not isinstance(entry, dict):
            continue
        idx = entry.get("message_index")
        if isinstance(idx, int) and 1 <= idx <= len(raw_messages):
            by_index[idx] = entry

    for idx, orig_msg in enumerate(raw_messages, start=1):
        entry = by_index.get(idx)
        if not entry:
            review_items.append(
                _make_review_item(
                    original_message=orig_msg,
                    shop_name=None,
                    sender_contact=None,
                    issue_category="Extraction Error",
                    reason="AI parser did not return structured output for this message. Please review manually.",
                )
            )
            continue

        msg_type = str(entry.get("message_type") or "unclear").strip().lower()
        shop_name = entry.get("shop_name")
        sender_contact = entry.get("sender_contact")
        msg_notes = clean_notes(entry.get("notes"))
        review_reason = (entry.get("review_reason") or "").strip()
        items = entry.get("items") if isinstance(entry.get("items"), list) else []

        # Deterministic Trap #3 checks on message-level intent
        if msg_type == "cancellation" or (CANCELLATION_MSG_RE.search(orig_msg) and not items):
            review_items.append(
                _make_review_item(
                    original_message=orig_msg,
                    shop_name=shop_name,
                    sender_contact=sender_contact,
                    issue_category="Cancellation / Modification",
                    reason=review_reason or "Customer requested cancelling or modifying a previous order. Must be handled manually against order records.",
                    notes=msg_notes,
                )
            )
            continue

        if msg_type == "repeat_reference" or (REPEAT_ORDER_RE.search(orig_msg) and not items):
            review_items.append(
                _make_review_item(
                    original_message=orig_msg,
                    shop_name=shop_name,
                    sender_contact=sender_contact,
                    issue_category="Missing Order History",
                    reason=review_reason or "Customer requested repeating a previous order, but no order history is connected.",
                    notes=msg_notes,
                )
            )
            continue

        if msg_type == "non_order":
            review_items.append(
                _make_review_item(
                    original_message=orig_msg,
                    shop_name=shop_name,
                    sender_contact=sender_contact,
                    issue_category="Non-Order / Casual Chat",
                    reason=review_reason or "Casual chat or non-order message — excluded from CSV.",
                    notes=msg_notes,
                )
            )
            continue

        # Whole-message cancellation check even if a weaker LLM marked it as an order
        if CANCELLATION_MSG_RE.search(orig_msg) and not re.search(
            r"\b(?:send|need|bhej|bhejo|bhejna|chahiye|de\s+do|add|plus|also)\b",
            orig_msg,
            re.IGNORECASE,
        ):
            review_items.append(
                _make_review_item(
                    original_message=orig_msg,
                    shop_name=shop_name,
                    sender_contact=sender_contact,
                    issue_category="Cancellation / Modification",
                    reason=review_reason or "Cancellation request for a previous order. Must be handled manually.",
                    notes=msg_notes,
                )
            )
            continue

        # Whole-message repeat-order check even if LLM missed message_type
        if REPEAT_ORDER_RE.search(orig_msg) and not items:
            review_items.append(
                _make_review_item(
                    original_message=orig_msg,
                    shop_name=shop_name,
                    sender_contact=sender_contact,
                    issue_category="Missing Order History",
                    reason=review_reason or "Customer requested repeating a previous order, but no order history is connected.",
                    notes=msg_notes,
                )
            )
            continue

        if not items:
            review_items.append(
                _make_review_item(
                    original_message=orig_msg,
                    shop_name=shop_name,
                    sender_contact=sender_contact,
                    issue_category="Unclear Message",
                    reason=review_reason or "Could not identify clear catalog items or quantities in this message.",
                    notes=msg_notes,
                )
            )
            continue

        shop_ok = is_valid_shop_name(shop_name)
        if not shop_ok and not sender_contact and shop_name and PHONE_LIKE_RE.match(str(shop_name).strip()):
            sender_contact = str(shop_name).strip()
        pending_clean_for_missing_shop: List[Dict[str, Any]] = []

        for raw_item in items:
            if not isinstance(raw_item, dict):
                continue

            item_intent = str(raw_item.get("item_intent") or "order").strip().lower()
            raw_item_text = str(raw_item.get("raw_item_text") or orig_msg).strip()
            item_notes = clean_notes(raw_item.get("item_notes")) or msg_notes

            if item_intent == "cancellation" or CANCELLATION_MSG_RE.search(raw_item_text):
                review_items.append(
                    _make_review_item(
                        original_message=orig_msg,
                        shop_name=shop_name,
                        sender_contact=sender_contact,
                        issue_category="Cancellation / Modification",
                        reason=raw_item.get("item_confidence_issue")
                        or f'Cancellation item ("{raw_item_text}") requires manual adjustment of previous order.',
                        raw_item_text=raw_item_text,
                        notes=item_notes,
                    )
                )
                continue

            if item_intent == "repeat_reference":
                review_items.append(
                    _make_review_item(
                        original_message=orig_msg,
                        shop_name=shop_name,
                        sender_contact=sender_contact,
                        issue_category="Missing Order History",
                        reason=raw_item.get("item_confidence_issue")
                        or "Repeat order reference cannot be resolved without prior order history.",
                        raw_item_text=raw_item_text,
                        notes=item_notes,
                    )
                )
                continue

            raw_sku = raw_item.get("matched_sku")
            candidates = raw_item.get("candidate_skus") if isinstance(raw_item.get("candidate_skus"), list) else []
            verified_sku, verified_cands, sku_error = _check_deterministic_ambiguity(
                raw_sku, raw_item_text, [str(c) for c in candidates]
            )

            qty_raw = raw_item.get("quantity_value")
            try:
                qty_val: Optional[float] = float(qty_raw) if qty_raw is not None else None
            except (TypeError, ValueError):
                qty_val = None

            qty_unit = raw_item.get("quantity_unit") or "base"

            if verified_sku == "AMBIGUOUS":
                review_items.append(
                    _make_review_item(
                        original_message=orig_msg,
                        shop_name=shop_name,
                        sender_contact=sender_contact,
                        issue_category="Ambiguous Product",
                        reason=sku_error or "Ambiguous product variant.",
                        resolution_type="pick_sku" if verified_cands and shop_ok else "dismiss_only",
                        raw_item_text=raw_item_text,
                        candidate_skus=verified_cands,
                        quantity_value=qty_val,
                        quantity_unit=str(qty_unit),
                        notes=item_notes,
                    )
                )
                continue

            if verified_sku == "UNLISTED" or verified_sku not in CATALOG_BY_SKU:
                review_items.append(
                    _make_review_item(
                        original_message=orig_msg,
                        shop_name=shop_name,
                        sender_contact=sender_contact,
                        issue_category="Unlisted / Mismatched Product",
                        reason=sku_error or f'Item "{raw_item_text}" does not match catalog P01–P11.',
                        resolution_type="pick_sku" if verified_cands and shop_ok else "dismiss_only",
                        raw_item_text=raw_item_text,
                        candidate_skus=verified_cands,
                        quantity_value=qty_val,
                        quantity_unit=str(qty_unit),
                        notes=item_notes,
                    )
                )
                continue

            product = CATALOG_BY_SKU[verified_sku]

            if qty_val is None or qty_val <= 0:
                review_items.append(
                    _make_review_item(
                        original_message=orig_msg,
                        shop_name=shop_name,
                        sender_contact=sender_contact,
                        issue_category="Missing Quantity",
                        reason=raw_item.get("item_confidence_issue")
                        or f'No clear numeric quantity found for {product.format_label()} in "{raw_item_text}".',
                        raw_item_text=raw_item_text,
                        candidate_skus=[product.sku],
                        notes=item_notes,
                    )
                )
                continue

            base_qty, conv_error = convert_to_base_units(product, qty_val, str(qty_unit))
            if conv_error or base_qty is None:
                review_items.append(
                    _make_review_item(
                        original_message=orig_msg,
                        shop_name=shop_name,
                        sender_contact=sender_contact,
                        issue_category="Unit Conversion Needed",
                        reason=conv_error or f'Cannot convert unit "{qty_unit}" for {product.name}.',
                        raw_item_text=raw_item_text,
                        candidate_skus=[product.sku],
                        quantity_value=qty_val,
                        quantity_unit=str(qty_unit),
                        notes=item_notes,
                    )
                )
                continue

            order_row = {
                "id": uuid.uuid4().hex[:10],
                "shop_name": clean_shop_display(shop_name, sender_contact) if shop_ok else "",
                "sku": product.sku,
                "product": product.format_label(),
                "product_name": product.name,
                "quantity": base_qty,
                "base_unit": product.base_unit,
                "unit_label": product.unit_label(base_qty),
                "notes": item_notes,
                "source_message": orig_msg,
                "conversion_note": _build_conversion_note(product, qty_val, str(qty_unit), base_qty),
            }

            if shop_ok:
                clean_orders.append(order_row)
            else:
                pending_clean_for_missing_shop.append(order_row)

        if not shop_ok and pending_clean_for_missing_shop:
            preview_summary = ", ".join(
                f"{r['quantity']} {r['unit_label']} {r['product']}"
                for r in pending_clean_for_missing_shop
            )
            contact_hint = (
                f" (sender phone: {sender_contact})"
                if sender_contact
                else " (no shop name or contact found)"
            )
            review_items.append(
                _make_review_item(
                    original_message=orig_msg,
                    shop_name="",
                    sender_contact=sender_contact,
                    issue_category="Missing Shop Name",
                    reason=(
                        f"Shop name is missing{contact_hint}. "
                        f"Parsed items awaiting shop confirmation: {preview_summary}."
                    ),
                    resolution_type="assign_shop",
                    notes=msg_notes,
                    parsed_preview_items=pending_clean_for_missing_shop,
                )
            )

    return clean_orders, review_items
