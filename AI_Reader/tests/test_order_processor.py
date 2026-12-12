"""Comprehensive automated tests for the WhatsApp Order Cleaner."""

from __future__ import annotations

import csv
import io
import json
import unittest
from unittest.mock import MagicMock, patch

from app import app
from order_processor.catalog import CATALOG_BY_SKU, convert_to_base_units
from order_processor.chunker import build_batches, segment_messages
from order_processor.llm_client import extract_json_object, resolve_credentials
from order_processor.pipeline import orders_to_csv, process_order_batch
from order_processor.sample_data import SAMPLE_TEXT, get_offline_sample_preview
from order_processor.validator import is_valid_shop_name, validate_parsed_batch


class CatalogAndMathTests(unittest.TestCase):
    def test_pack_conversions_exact_math(self) -> None:
        qty, err = convert_to_base_units(CATALOG_BY_SKU["P01"], 2, "peti")
        self.assertIsNone(err)
        self.assertEqual(qty, 96)

        qty, err = convert_to_base_units(CATALOG_BY_SKU["P03"], 3, "dozen")
        self.assertIsNone(err)
        self.assertEqual(qty, 36)

        qty, err = convert_to_base_units(CATALOG_BY_SKU["P03"], 1, "case")
        self.assertIsNone(err)
        self.assertEqual(qty, 96)

        qty, err = convert_to_base_units(CATALOG_BY_SKU["P04"], 1, "case")
        self.assertIsNone(err)
        self.assertEqual(qty, 24)

        qty, err = convert_to_base_units(CATALOG_BY_SKU["P09"], 1, "ctn")
        self.assertIsNone(err)
        self.assertEqual(qty, 48)

        qty, err = convert_to_base_units(CATALOG_BY_SKU["P10"], 2, "case")
        self.assertIsNone(err)
        self.assertEqual(qty, 18)

        qty, err = convert_to_base_units(CATALOG_BY_SKU["P02"], 500, "gm")
        self.assertIsNone(err)
        self.assertEqual(qty, 0.5)

        qty, err = convert_to_base_units(CATALOG_BY_SKU["P11"], 3, "bag")
        self.assertIsNone(err)
        self.assertEqual(qty, 3)

    def test_missing_pack_conversion_never_guesses(self) -> None:
        qty, err = convert_to_base_units(CATALOG_BY_SKU["P06"], 1, "carton")
        self.assertIsNone(qty)
        self.assertIn("n/a", err or "")

        qty, err = convert_to_base_units(CATALOG_BY_SKU["P02"], 1, "bori")
        self.assertIsNone(qty)
        self.assertIn("n/a", err or "")

        qty, err = convert_to_base_units(CATALOG_BY_SKU["P05"], 2, "peti")
        self.assertIsNone(qty)
        self.assertIsNotNone(err)

    def test_fractional_discrete_unit_rejected(self) -> None:
        qty, err = convert_to_base_units(CATALOG_BY_SKU["P01"], 2.5, "packet")
        self.assertIsNone(qty)
        self.assertIn("Fractional", err or "")


class SampleAndGuardrailTests(unittest.TestCase):
    def test_sample_nine_messages_outputs_exact_rows_and_flags(self) -> None:
        result = get_offline_sample_preview()
        clean = result["clean_orders"]
        review = result["review_items"]

        self.assertEqual(result["summary"]["total_messages"], 9)
        self.assertEqual(len(clean), 7)
        self.assertEqual(len(review), 5)

        simplified = [
            (r["shop_name"], r["sku"], r["quantity"], r["notes"]) for r in clean
        ]
        self.assertEqual(
            simplified,
            [
                ("Sharma Store", "P01", 96, ""),
                ("Sharma Store", "P02", 5, ""),
                ("Gupta General Store", "P03", 36, "urgent"),
                ("Gupta General Store", "P04", 24, "urgent"),
                ("Lakshmi Stores", "P09", 48, "deliver before Saturday"),
                ("Lakshmi Stores", "P10", 6, "deliver before Saturday"),
                ("Raju Kirana", "P11", 3, ""),
            ],
        )

        categories = [item["issue_category"] for item in review]
        self.assertEqual(
            categories,
            [
                "Missing Order History",
                "Missing Shop Name",
                "Cancellation / Modification",
                "Ambiguous Product",
                "Non-Order / Casual Chat",
            ],
        )
        # Missing shop item should retain parsed preview rows for quick staff approval
        missing_shop_item = review[1]
        self.assertEqual(len(missing_shop_item["parsed_preview_items"]), 2)
        self.assertEqual(missing_shop_item["resolution_type"], "assign_shop")

        # Ambiguous surf excel should offer P07 and P08 candidates
        surf_item = review[3]
        self.assertEqual(surf_item["candidate_skus"], ["P07", "P08"])
        self.assertEqual(surf_item["resolution_type"], "pick_sku")

    def test_validator_blocks_llm_guessing_surf_excel(self) -> None:
        raw_msgs = ["2 surf excel - Lakshmi Stores", "2 surf excel 500g - Lakshmi Stores", "3 surf excel 1kg - Lakshmi Stores"]
        # Simulate an LLM carelessly guessing P07 on the first message!
        parsed = [
            {
                "message_index": 1,
                "message_type": "order",
                "shop_name": "Lakshmi Stores",
                "items": [{"raw_item_text": "2 surf excel", "matched_sku": "P07", "quantity_value": 2, "quantity_unit": "pack"}],
            },
            {
                "message_index": 2,
                "message_type": "order",
                "shop_name": "Lakshmi Stores",
                "items": [{"raw_item_text": "2 surf excel 500g", "matched_sku": "P07", "quantity_value": 2, "quantity_unit": "pack"}],
            },
            {
                "message_index": 3,
                "message_type": "order",
                "shop_name": "Lakshmi Stores",
                "items": [{"raw_item_text": "3 surf excel 1kg", "matched_sku": "P08", "quantity_value": 3, "quantity_unit": "pack"}],
            },
        ]
        clean, review = validate_parsed_batch(raw_msgs, parsed)
        self.assertEqual(len(clean), 2)
        self.assertEqual(clean[0]["sku"], "P07")
        self.assertEqual(clean[1]["sku"], "P08")
        self.assertEqual(len(review), 1)
        self.assertEqual(review[0]["issue_category"], "Ambiguous Product")
        self.assertEqual(review[0]["candidate_skus"], ["P07", "P08"])

    def test_validator_blocks_wrong_size_and_allows_modal_can(self) -> None:
        raw_msgs = [
            "send 2 coke 2L - Metro Mart",
            "can you send 1 case coke - Metro Mart",
        ]
        parsed = [
            {
                "message_index": 1,
                "message_type": "order",
                "shop_name": "Metro Mart",
                "items": [{"raw_item_text": "2 coke 2L", "matched_sku": "P04", "quantity_value": 2, "quantity_unit": "bottle"}],
            },
            {
                "message_index": 2,
                "message_type": "order",
                "shop_name": "Metro Mart",
                "items": [{"raw_item_text": "can you send 1 case coke", "matched_sku": "P04", "quantity_value": 1, "quantity_unit": "case"}],
            },
        ]
        clean, review = validate_parsed_batch(raw_msgs, parsed)
        self.assertEqual(len(clean), 1)
        self.assertEqual(clean[0]["quantity"], 24)
        self.assertEqual(len(review), 1)
        self.assertIn("2L", review[0]["reason"])

    def test_validator_rejects_phone_as_shop_name(self) -> None:
        self.assertFalse(is_valid_shop_name("+91-98XXXXXX21"))
        self.assertFalse(is_valid_shop_name("no name"))
        self.assertTrue(is_valid_shop_name("Gupta General Store"))

        clean, review = validate_parsed_batch(
            ["10 amul butter (+91-98XXXXXX21)"],
            [
                {
                    "message_index": 1,
                    "message_type": "order",
                    "shop_name": "+91-98XXXXXX21",
                    "items": [{"raw_item_text": "10 amul butter", "matched_sku": "P05", "quantity_value": 10, "quantity_unit": "pack"}],
                }
            ],
        )
        self.assertEqual(clean, [])
        self.assertEqual(len(review), 1)
        self.assertEqual(review[0]["issue_category"], "Missing Shop Name")
        self.assertIn("+91-98XXXXXX21", review[0]["reason"])

    def test_mixed_message_splits_clean_and_flagged_items(self) -> None:
        raw_msgs = ["2 surf excel and 5kg chini - Lakshmi Stores"]
        parsed = [
            {
                "message_index": 1,
                "message_type": "order",
                "shop_name": "Lakshmi Stores",
                "items": [
                    {"raw_item_text": "2 surf excel", "matched_sku": "AMBIGUOUS", "candidate_skus": ["P07", "P08"], "quantity_value": 2, "quantity_unit": "pack"},
                    {"raw_item_text": "5kg chini", "matched_sku": "P02", "quantity_value": 5, "quantity_unit": "kg"},
                ],
            }
        ]
        clean, review = validate_parsed_batch(raw_msgs, parsed)
        self.assertEqual(len(clean), 1)
        self.assertEqual(clean[0]["sku"], "P02")
        self.assertEqual(len(review), 1)
        self.assertEqual(review[0]["issue_category"], "Ambiguous Product")

    def test_dropped_message_index_flagged_never_silently_lost(self) -> None:
        clean, review = validate_parsed_batch(["2 peti parle g - A", "3 maggi - B"], [])
        self.assertEqual(clean, [])
        self.assertEqual(len(review), 2)
        self.assertEqual(review[0]["issue_category"], "Extraction Error")

    def test_cancellation_blocked_even_if_llm_marks_item_as_order(self) -> None:
        raw_msgs = ["cancel the sugar from my previous order. Sharma"]
        parsed = [
            {
                "message_index": 1,
                "message_type": "order",
                "shop_name": "Sharma",
                "items": [
                    {
                        "raw_item_text": "the sugar",
                        "item_intent": "order",
                        "matched_sku": "P02",
                        "quantity_value": 5,
                        "quantity_unit": "kg",
                    }
                ],
            }
        ]
        clean, review = validate_parsed_batch(raw_msgs, parsed)
        self.assertEqual(clean, [])
        self.assertEqual(len(review), 1)
        self.assertEqual(review[0]["issue_category"], "Cancellation / Modification")


class ChunkerAndCsvTests(unittest.TestCase):
    def test_whatsapp_export_segmentation_preserves_multiline(self) -> None:
        export_text = (
            "\u200e[12/12/2026, 9:14 AM] Sharma Store: 2 peti parle g\n"
            "5kg chini\n"
            "\u200e[12/12/2026, 9:16 AM] +91 98111 22334: 10 amul butter"
        )
        msgs = segment_messages(export_text)
        self.assertEqual(len(msgs), 2)
        self.assertIn("5kg chini", msgs[0])
        self.assertNotIn("\u200e", msgs[0])

    def test_200_message_batch_chunking(self) -> None:
        big_text = "\n".join(f"{i}. 2 peti parle g - Shop {i}" for i in range(1, 201))
        batches = build_batches(big_text, max_messages_per_batch=18)
        total = sum(len(b) for b in batches)
        self.assertEqual(total, 200)
        self.assertEqual(len(batches), 12)

    def test_csv_format_and_formula_injection_protection(self) -> None:
        rows = [
            {
                "shop_name": "Sharma, Store",
                "product": "P01 - Parle-G 80g",
                "quantity": 96,
                "unit_label": "packets",
                "notes": "=cmd|' /C calc'!A0",
            }
        ]
        csv_text = orders_to_csv(rows, include_unit_in_quantity=False)
        self.assertTrue(csv_text.startswith("\ufeff"))
        parsed = list(csv.reader(io.StringIO(csv_text.lstrip("\ufeff"))))
        self.assertEqual(parsed[0], ["Shop Name", "Product", "Quantity (Base Units)", "Notes"])
        self.assertEqual(parsed[1][0], "Sharma, Store")
        self.assertEqual(parsed[1][1], "P01 - Parle-G 80g")
        self.assertEqual(parsed[1][2], "96")
        self.assertTrue(parsed[1][3].startswith("'="))


class LLMHelpersAndRoutesTests(unittest.TestCase):
    def test_extract_json_object_handles_markdown_fences(self) -> None:
        fenced = "Sure, here is the JSON:\n```json\n{\"messages\": [{\"message_index\": 1}]}\n```"
        data = extract_json_object(fenced)
        self.assertEqual(data["messages"][0]["message_index"], 1)

    def test_credential_prefix_inference(self) -> None:
        p, _, _ = resolve_credentials(provider="", api_key="gsk_test_123")
        self.assertEqual(p, "groq")
        p2, _, _ = resolve_credentials(provider="", api_key="sk-or-test-123")
        self.assertEqual(p2, "openrouter")
        p3, _, _ = resolve_credentials(provider="", api_key="AIzaTest123")
        self.assertEqual(p3, "gemini")

    def test_flask_routes_and_mocked_llm_pipeline(self) -> None:
        client = app.test_client()
        self.assertEqual(client.get("/").status_code, 200)
        self.assertEqual(client.get("/api/health").get_json()["status"], "ok")

        sample_resp = client.get("/api/sample").get_json()
        self.assertEqual(sample_resp["message_count"], 9)

        seg_resp = client.post("/api/segment", json={"raw_text": SAMPLE_TEXT})
        self.assertEqual(seg_resp.status_code, 200)
        self.assertEqual(seg_resp.get_json()["total_messages"], 9)

        # Test mocked Gemini response via /api/process
        mock_llm_json = {
            "messages": [
                {
                    "message_index": 1,
                    "message_type": "order",
                    "shop_name": "Raju Kirana",
                    "sender_contact": None,
                    "notes": "deliver today",
                    "items": [
                        {
                            "raw_item_text": "teen aashirvaad atta paanch kilo wala",
                            "item_intent": "order",
                            "matched_sku": "P11",
                            "quantity_value": 3,
                            "quantity_unit": "bag",
                        }
                    ],
                }
            ]
        }
        mock_resp = MagicMock()
        mock_resp.ok = True
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": json.dumps(mock_llm_json)}]}}]
        }

        with patch("order_processor.llm_client.requests.post", return_value=mock_resp):
            proc_resp = client.post(
                "/api/process",
                json={
                    "raw_text": "[voice note transcript] haan bhaiya wo... teen... aashirvaad atta paanch kilo wala... Raju Kirana, deliver today",
                    "provider": "gemini",
                    "api_key": "AIzaFakeKeyForTest",
                },
            )
        self.assertEqual(proc_resp.status_code, 200)
        proc_data = proc_resp.get_json()
        self.assertEqual(len(proc_data["clean_orders"]), 1)
        self.assertEqual(proc_data["clean_orders"][0]["sku"], "P11")
        self.assertEqual(proc_data["clean_orders"][0]["quantity"], 3)
        self.assertEqual(proc_data["clean_orders"][0]["notes"], "deliver today")

        # Test /api/resolve-review for ambiguous Surf Excel -> P08
        res_resp = client.post(
            "/api/resolve-review",
            json={
                "sku": "P08",
                "shop_name": "Lakshmi Stores",
                "quantity_value": 2,
                "quantity_unit": "pack",
                "notes": "",
            },
        )
        self.assertEqual(res_resp.status_code, 200)
        self.assertEqual(res_resp.get_json()["order_row"]["product"], "P08 - Surf Excel 1kg")

        # Test CSV download route
        csv_resp = client.post("/api/export-csv", json={"clean_orders": proc_data["clean_orders"]})
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn("text/csv", csv_resp.content_type)
        self.assertIn("P11 - Aashirvaad Atta 5kg", csv_resp.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
