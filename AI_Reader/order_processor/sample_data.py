"""Sample WhatsApp batch messages and offline sample preview payload."""

from __future__ import annotations

from typing import Any, Dict, List

from .chunker import segment_messages
from .pipeline import compute_summary
from .validator import validate_parsed_batch


SAMPLE_MESSAGES: List[str] = [
    "bhaiya 2 peti parle g aur 5kg chini bhej do - Sharma Store",
    "Send 3 dozen Maggi + 1 case coke to Gupta General Store pls urgent",
    "same as last week - Verma Traders",
    "10 amul butter, 4 tata salt (sent from +91-98XXXXXX21, no name)",
    "cancel the sugar from my previous order. Sharma",
    "2 surf excel - Lakshmi Stores",
    "Need 1 ctn good day & 6 thums up 2L, deliver before Saturday - Lakshmi Stores",
    "[voice note transcript] haan bhaiya wo... teen... aashirvaad atta paanch kilo wala... Raju Kirana",
    "Good morning sir",
]

SAMPLE_TEXT: str = "\n".join(SAMPLE_MESSAGES)

# Simulated structured extraction ONLY for the unaltered 9-message sample preview
# when a user has not entered an API key yet. Still passes through the full
# deterministic validator and base-unit math engine.
_SAMPLE_LLM_EXTRACTION: List[Dict[str, Any]] = [
    {
        "message_index": 1,
        "message_type": "order",
        "shop_name": "Sharma Store",
        "sender_contact": None,
        "notes": "",
        "review_reason": None,
        "items": [
            {
                "raw_item_text": "2 peti parle g",
                "item_intent": "order",
                "matched_sku": "P01",
                "candidate_skus": ["P01"],
                "quantity_value": 2,
                "quantity_unit": "peti",
                "item_notes": "",
                "item_confidence_issue": None,
            },
            {
                "raw_item_text": "5kg chini",
                "item_intent": "order",
                "matched_sku": "P02",
                "candidate_skus": ["P02"],
                "quantity_value": 5,
                "quantity_unit": "kg",
                "item_notes": "",
                "item_confidence_issue": None,
            },
        ],
    },
    {
        "message_index": 2,
        "message_type": "order",
        "shop_name": "Gupta General Store",
        "sender_contact": None,
        "notes": "urgent",
        "review_reason": None,
        "items": [
            {
                "raw_item_text": "3 dozen Maggi",
                "item_intent": "order",
                "matched_sku": "P03",
                "candidate_skus": ["P03"],
                "quantity_value": 3,
                "quantity_unit": "dozen",
                "item_notes": "urgent",
                "item_confidence_issue": None,
            },
            {
                "raw_item_text": "1 case coke",
                "item_intent": "order",
                "matched_sku": "P04",
                "candidate_skus": ["P04"],
                "quantity_value": 1,
                "quantity_unit": "case",
                "item_notes": "urgent",
                "item_confidence_issue": None,
            },
        ],
    },
    {
        "message_index": 3,
        "message_type": "repeat_reference",
        "shop_name": "Verma Traders",
        "sender_contact": None,
        "notes": "",
        "review_reason": 'Customer asked for "same as last week", and no order history is connected.',
        "items": [],
    },
    {
        "message_index": 4,
        "message_type": "order",
        "shop_name": None,
        "sender_contact": "+91-98XXXXXX21",
        "notes": "",
        "review_reason": None,
        "items": [
            {
                "raw_item_text": "10 amul butter",
                "item_intent": "order",
                "matched_sku": "P05",
                "candidate_skus": ["P05"],
                "quantity_value": 10,
                "quantity_unit": "pack",
                "item_notes": "",
                "item_confidence_issue": None,
            },
            {
                "raw_item_text": "4 tata salt",
                "item_intent": "order",
                "matched_sku": "P06",
                "candidate_skus": ["P06"],
                "quantity_value": 4,
                "quantity_unit": "pack",
                "item_notes": "",
                "item_confidence_issue": None,
            },
        ],
    },
    {
        "message_index": 5,
        "message_type": "cancellation",
        "shop_name": "Sharma",
        "sender_contact": None,
        "notes": "",
        "review_reason": "Cancellation request for sugar from a previous order; requires manual adjustment.",
        "items": [],
    },
    {
        "message_index": 6,
        "message_type": "order",
        "shop_name": "Lakshmi Stores",
        "sender_contact": None,
        "notes": "",
        "review_reason": None,
        "items": [
            {
                "raw_item_text": "2 surf excel",
                "item_intent": "order",
                "matched_sku": "AMBIGUOUS",
                "candidate_skus": ["P07", "P08"],
                "quantity_value": 2,
                "quantity_unit": "pack",
                "item_notes": "",
                "item_confidence_issue": "Ambiguous between Surf Excel 500g (P07) and 1kg (P08).",
            }
        ],
    },
    {
        "message_index": 7,
        "message_type": "order",
        "shop_name": "Lakshmi Stores",
        "sender_contact": None,
        "notes": "deliver before Saturday",
        "review_reason": None,
        "items": [
            {
                "raw_item_text": "1 ctn good day",
                "item_intent": "order",
                "matched_sku": "P09",
                "candidate_skus": ["P09"],
                "quantity_value": 1,
                "quantity_unit": "ctn",
                "item_notes": "deliver before Saturday",
                "item_confidence_issue": None,
            },
            {
                "raw_item_text": "6 thums up 2L",
                "item_intent": "order",
                "matched_sku": "P10",
                "candidate_skus": ["P10"],
                "quantity_value": 6,
                "quantity_unit": "bottle",
                "item_notes": "deliver before Saturday",
                "item_confidence_issue": None,
            },
        ],
    },
    {
        "message_index": 8,
        "message_type": "order",
        "shop_name": "Raju Kirana",
        "sender_contact": None,
        "notes": "",
        "review_reason": None,
        "items": [
            {
                "raw_item_text": "teen... aashirvaad atta paanch kilo wala",
                "item_intent": "order",
                "matched_sku": "P11",
                "candidate_skus": ["P11"],
                "quantity_value": 3,
                "quantity_unit": "bag",
                "item_notes": "",
                "item_confidence_issue": None,
            }
        ],
    },
    {
        "message_index": 9,
        "message_type": "non_order",
        "shop_name": None,
        "sender_contact": None,
        "notes": "",
        "review_reason": 'Casual greeting ("Good morning sir") — excluded from order sheet.',
        "items": [],
    },
]


def get_offline_sample_preview() -> Dict[str, Any]:
    """Run the deterministic validator against the 9-message sample preview."""
    raw_msgs = segment_messages(SAMPLE_TEXT)
    clean_orders, review_items = validate_parsed_batch(raw_msgs, _SAMPLE_LLM_EXTRACTION)
    return {
        "clean_orders": clean_orders,
        "review_items": review_items,
        "provider_info": {
            "provider": "offline_sample_preview",
            "provider_label": "Sample Preview (No API Key)",
            "model": "pre-parsed sample",
        },
        "summary": compute_summary(len(raw_msgs), clean_orders, review_items),
        "is_offline_preview": True,
    }
