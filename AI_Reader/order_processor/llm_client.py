"""Free-tier LLM provider client (Google Gemini, Groq, OpenRouter) using REST APIs."""

from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple
import requests

from .catalog import CATALOG


DEFAULT_MODELS: Dict[str, str] = {
    "gemini": "gemini-3.5-flash-lite",
    "groq": "llama-3.3-70b-versatile",
    "openrouter": "openrouter/free",
}

PROVIDER_LABELS: Dict[str, str] = {
    "gemini": "Google AI Studio (Gemini)",
    "groq": "Groq (Llama 3.3 70B)",
    "openrouter": "OpenRouter (Free Tier)",
}

ENV_KEY_MAP: Dict[str, str] = {
    "gemini": "GEMINI_API_KEY",
    "groq": "GROQ_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
}


class LLMConfigError(Exception):
    """Raised when no valid API key or provider configuration is present."""


class LLMAPIError(Exception):
    """Raised when an upstream LLM API request fails or returns unparseable JSON."""


def _catalog_prompt_block() -> str:
    lines = []
    for p in CATALOG:
        lines.append(
            f"- {p.sku}: {p.name} | base_unit={p.base_unit} | pack_conversions={p.pack_conversions_display}"
        )
    return "\n".join(lines)


SYSTEM_PROMPT = f"""You are a precision order-extraction engine for a small Indian FMCG wholesale distributor.
Your job is to parse raw, messy WhatsApp messages (English, Hindi, Hinglish, shorthand, and voice-note transcripts) into strict structured JSON.

PRODUCT CATALOG (STRICTLY 11 SKUs — NEVER invent or substitute SKUs):
{_catalog_prompt_block()}

CRITICAL RULES (FOLLOW EVERY RULE STRICTLY):
1. NEVER GUESS AMBIGUOUS PRODUCTS:
   - "surf excel" without an explicit size ("500g"/"half kg"/"aadha kilo" vs "1kg"/"1 kilo") MUST use matched_sku="AMBIGUOUS" and candidate_skus=["P07", "P08"].
   - Generic terms without the catalog product ("biscuit", "cold drink", "namak", "atta", "butter", "soap", "oil") MUST use matched_sku="UNLISTED" or "AMBIGUOUS".
   - If the customer explicitly specifies a WRONG pack size not in the catalog (e.g., "Coke 2L", "Thums Up 750ml", "Aashirvaad Atta 10kg", "Maggi 140g", "Parle-G 200g"), DO NOT force-match it! Set matched_sku="UNLISTED" and explain the size mismatch in item_confidence_issue.
   - Hinglish aliases you SHOULD recognize cleanly when unambiguous:
     * chini / cheeni / shakkar / sugar -> P02 (Sugar (loose))
     * parle g / parle-g / parleg -> P01 (Parle-G 80g)
     * maggi / maggie -> P03 (Maggi 70g)
     * coke / coca cola / coca-cola -> P04 (Coca-Cola 750ml)
     * amul butter -> P05 (Amul Butter 100g)
     * tata salt -> P06 (Tata Salt 1kg)
     * good day / goodday -> P09 (Good Day 75g)
     * thums up 2L / thumbs up 2L / thums up (only 1 SKU in catalog, unless wrong size stated) -> P10 (Thums Up 2L)
     * aashirvaad atta 5kg / "aashirvaad atta paanch kilo wala" -> P11 (Aashirvaad Atta 5kg)

2. EXTRACT RAW QUANTITY & UNIT — DO NOT MULTIPLY PACK CONVERSIONS YOURSELF:
   - Convert Hindi/Hinglish/English number words to numbers:
     ek=1, do=2, teen=3, char/chaar=4, paanch/panch=5, chhe/che=6, saat=7, aath=8, nau=9, das=10,
     aadha/half=0.5, dedh=1.5, dhai=2.5.
   - IMPORTANT: Do NOT confuse pack size descriptors ("80g", "70g", "750ml", "100g", "1kg", "500g", "75g", "2L", "5kg", "paanch kilo wala") with the order quantity!
     Example: "teen... aashirvaad atta paanch kilo wala" -> matched_sku="P11", quantity_value=3, quantity_unit="bag".
   - Keep the customer's stated unit in quantity_unit (e.g., "peti", "carton", "ctn", "case", "dozen", "kg", "g", "packet", "pack", "bottle", "bag", "bori"). Our deterministic calculator will perform the exact pack multiplication.
   - If NO quantity is stated for an item, set quantity_value=null and explain in item_confidence_issue.

3. NEVER INVENT SHOP NAMES:
   - Extract shop_name ONLY if an actual shop/customer name is present (e.g. "Sharma Store", "Gupta General Store", "Lakshmi Stores", "Raju Kirana", "Verma Traders").
   - If only a phone number is present (e.g. "+91-98XXXXXX21") or "no name", set shop_name=null and put the phone number in sender_contact.

4. CLASSIFY MESSAGE INTENT ACCURATELY:
   - "order": New order request with one or more requested products.
   - "cancellation": Request to cancel or remove items from a previous order (e.g. "cancel the sugar from my previous order"). NEVER treat cancellations as negative-quantity orders.
   - "repeat_reference": Reference to a previous order with no explicit items (e.g. "same as last week").
   - "non_order": Casual greetings, acknowledgments, payment chat, or non-order chatter (e.g. "Good morning sir", "Ok thanks").
   - "unclear": Gibberish or cannot determine intent.
   - For mixed messages containing BOTH a new item and a cancellation, set message_type="order" and mark each item's item_intent as "order" or "cancellation".

5. NOTES FIELD:
   - Extract delivery/urgency instructions into notes (e.g. "urgent", "deliver before Saturday", "morning delivery"). Leave "" if none. Do NOT put greetings, "bhaiya", or filler words into notes.

OUTPUT FORMAT:
Return ONLY a valid JSON object matching this schema:
{{
  "messages": [
    {{
      "message_index": 1,
      "message_type": "order" | "cancellation" | "repeat_reference" | "non_order" | "unclear",
      "shop_name": string | null,
      "sender_contact": string | null,
      "notes": string,
      "review_reason": string | null,
      "items": [
        {{
          "raw_item_text": string,
          "item_intent": "order" | "cancellation" | "repeat_reference",
          "matched_sku": "P01".."P11" | "AMBIGUOUS" | "UNLISTED" | null,
          "candidate_skus": ["P07", "P08"],
          "quantity_value": number | null,
          "quantity_unit": string,
          "item_notes": string,
          "item_confidence_issue": string | null
        }}
      ]
    }}
  ]
}}"""


def detect_server_provider() -> Tuple[Optional[str], Optional[str]]:
    """
    Detect configured provider and key from environment variables.
    Returns (provider_name, api_key) without exposing the key.
    """
    preferred = (os.environ.get("LLM_PROVIDER") or "").strip().lower()
    if preferred in ENV_KEY_MAP:
        key = (os.environ.get(ENV_KEY_MAP[preferred]) or "").strip()
        if key:
            return preferred, key

    for provider in ("gemini", "groq", "openrouter"):
        key = (os.environ.get(ENV_KEY_MAP[provider]) or "").strip()
        if key:
            return provider, key

    return None, None


def get_server_capabilities() -> Dict[str, Any]:
    """Return non-sensitive metadata about available providers and server-side keys."""
    configured_providers = []
    for provider, env_var in ENV_KEY_MAP.items():
        if (os.environ.get(env_var) or "").strip():
            configured_providers.append(provider)
    active_provider, _ = detect_server_provider()
    return {
        "has_server_key": bool(active_provider),
        "active_provider": active_provider,
        "configured_providers": configured_providers,
        "providers": [
            {
                "id": pid,
                "label": PROVIDER_LABELS[pid],
                "default_model": DEFAULT_MODELS[pid],
                "server_key_configured": pid in configured_providers,
            }
            for pid in ("gemini", "groq", "openrouter")
        ],
    }


def extract_json_object(raw_text: str) -> Dict[str, Any]:
    """Parse JSON safely even if a free-tier LLM wraps it in markdown fences."""
    if not raw_text or not raw_text.strip():
        raise LLMAPIError("LLM returned an empty response.")

    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()

    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
        if isinstance(parsed, list):
            return {"messages": parsed}
    except json.JSONDecodeError:
        pass

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        try:
            parsed = json.loads(cleaned[start : end + 1])
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError as exc:
            raise LLMAPIError(f"Could not parse JSON from LLM output: {exc}") from exc

    raise LLMAPIError("LLM output did not contain a valid JSON object.")


def _build_user_prompt(batch_messages: List[str]) -> str:
    numbered = "\n".join(f"[MSG {i}] {msg}" for i, msg in enumerate(batch_messages, start=1))
    return (
        f"Parse the following {len(batch_messages)} WhatsApp message(s). "
        "Return one entry per message_index from 1 to "
        f"{len(batch_messages)} in the JSON `messages` array:\n\n{numbered}"
    )


def _post_with_retries(
    url: str,
    *,
    headers: Dict[str, str],
    json_payload: Dict[str, Any],
    timeout_seconds: int = 45,
    max_retries: int = 2,
) -> Dict[str, Any]:
    last_error = ""
    for attempt in range(max_retries + 1):
        try:
            resp = requests.post(
                url,
                headers=headers,
                json=json_payload,
                timeout=timeout_seconds,
            )
        except requests.RequestException as exc:
            last_error = f"Network error contacting LLM API: {exc.__class__.__name__}"
            if attempt < max_retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise LLMAPIError(last_error) from exc

        if resp.status_code in (429, 502, 503, 504) and attempt < max_retries:
            retry_after = resp.headers.get("Retry-After")
            wait_sec = 2.0 * (attempt + 1)
            if retry_after and retry_after.isdigit():
                wait_sec = min(float(retry_after), 8.0)
            time.sleep(wait_sec)
            continue

        if resp.status_code == 401 or resp.status_code == 403:
            raise LLMAPIError(
                f"Authentication failed (HTTP {resp.status_code}). Check that your API key is valid and active."
            )

        if resp.status_code == 429:
            raise LLMAPIError(
                "Free-tier rate limit reached (HTTP 429). Wait a few seconds and try again, or switch provider."
            )

        if not resp.ok:
            snippet = resp.text[:240].replace("\n", " ")
            raise LLMAPIError(f"LLM API returned HTTP {resp.status_code}: {snippet}")

        try:
            return resp.json()
        except ValueError as exc:
            raise LLMAPIError("LLM provider returned non-JSON HTTP body.") from exc

    raise LLMAPIError(last_error or "LLM request failed after retries.")


def _call_gemini(api_key: str, model: str, user_prompt: str) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }
    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {
            "temperature": 0.0,
            "responseMimeType": "application/json",
        },
    }
    data = _post_with_retries(url, headers=headers, json_payload=payload)
    candidates = data.get("candidates") or []
    if not candidates:
        raise LLMAPIError("Gemini returned no candidates.")
    parts = (candidates[0].get("content") or {}).get("parts") or []
    text = "".join(part.get("text", "") for part in parts if isinstance(part, dict))
    if not text:
        raise LLMAPIError("Gemini returned an empty response body.")
    return text


def _call_openai_compatible(
    url: str,
    api_key: str,
    model: str,
    user_prompt: str,
    *,
    use_json_format: bool,
    extra_headers: Optional[Dict[str, str]] = None,
) -> str:
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    if extra_headers:
        headers.update(extra_headers)
    payload: Dict[str, Any] = {
        "model": model,
        "temperature": 0.0,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    }
    if use_json_format:
        payload["response_format"] = {"type": "json_object"}

    data = _post_with_retries(url, headers=headers, json_payload=payload)
    choices = data.get("choices") or []
    if not choices:
        raise LLMAPIError("LLM provider returned no completion choices.")
    content = (choices[0].get("message") or {}).get("content") or ""
    if not content:
        raise LLMAPIError("LLM provider returned empty completion content.")
    return content


def resolve_credentials(
    provider: Optional[str] = None,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
) -> Tuple[str, str, str]:
    """Resolve effective (provider, api_key, model) from request args or server env."""
    chosen_provider = (provider or "").strip().lower()
    chosen_key = (api_key or "").strip()

    if chosen_provider and chosen_provider not in DEFAULT_MODELS:
        raise LLMConfigError(f"Unsupported provider '{chosen_provider}'. Choose gemini, groq, or openrouter.")

    if not chosen_key:
        if chosen_provider:
            chosen_key = (os.environ.get(ENV_KEY_MAP[chosen_provider]) or "").strip()
        else:
            auto_provider, auto_key = detect_server_provider()
            if auto_provider and auto_key:
                chosen_provider = auto_provider
                chosen_key = auto_key

    if not chosen_provider:
        if chosen_key.startswith("gsk_"):
            chosen_provider = "groq"
        elif chosen_key.startswith("sk-or-"):
            chosen_provider = "openrouter"
        else:
            chosen_provider = "gemini"

    if not chosen_key:
        raise LLMConfigError(
            "No LLM API key is configured. Add a free Gemini, Groq, or OpenRouter key in API Settings "
            "or set GEMINI_API_KEY / GROQ_API_KEY / OPENROUTER_API_KEY on the server."
        )

    chosen_model = (model or "").strip() or os.environ.get("LLM_MODEL", "").strip() or DEFAULT_MODELS[chosen_provider]
    return chosen_provider, chosen_key, chosen_model


def parse_batch_with_llm(
    batch_messages: List[str],
    *,
    provider: Optional[str] = None,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, str]]:
    """
    Send one batch of segmented WhatsApp messages to the selected free-tier LLM
    and return (parsed_message_dicts, provider_metadata).
    """
    eff_provider, eff_key, eff_model = resolve_credentials(provider, api_key, model)
    user_prompt = _build_user_prompt(batch_messages)

    if eff_provider == "gemini":
        raw_content = _call_gemini(eff_key, eff_model, user_prompt)
    elif eff_provider == "groq":
        raw_content = _call_openai_compatible(
            "https://api.groq.com/openai/v1/chat/completions",
            eff_key,
            eff_model,
            user_prompt,
            use_json_format=True,
        )
    elif eff_provider == "openrouter":
        raw_content = _call_openai_compatible(
            "https://openrouter.ai/api/v1/chat/completions",
            eff_key,
            eff_model,
            user_prompt,
            use_json_format=False,
            extra_headers={
                "HTTP-Referer": "https://whatsapp-order-cleaner.local",
                "X-Title": "WhatsApp FMCG Order Cleaner",
            },
        )
    else:
        raise LLMConfigError(f"Unsupported provider: {eff_provider}")

    parsed = extract_json_object(raw_content)
    messages_list = parsed.get("messages")
    if not isinstance(messages_list, list):
        raise LLMAPIError("LLM JSON response did not include a 'messages' list.")

    return messages_list, {
        "provider": eff_provider,
        "provider_label": PROVIDER_LABELS[eff_provider],
        "model": eff_model,
    }
