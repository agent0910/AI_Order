"""Smart WhatsApp message segmentation and batch chunking for ~200-message workloads."""

from __future__ import annotations

import re
from typing import List


# WhatsApp exports often include invisible directional markers and BOMs.
INVISIBLE_CHARS_RE = re.compile(r"[\u200e\u200f\u202a-\u202e\ufeff]")

# Matches WhatsApp Web/Mobile export headers, e.g.:
# [12/12/2026, 9:14 AM] Sharma Store: ...
# 12/12/26, 09:14 - +91 98111 22334: ...
WHATSAPP_TIMESTAMP_RE = re.compile(
    r"^(?:\[\d{1,2}[/-]\d{1,2}[/-]\d{2,4},?\s+\d{1,2}:\d{2}(?::\d{2})?(?:\s*[APap][Mm])?\]|"
    r"\d{1,2}[/-]\d{1,2}[/-]\d{2,4},?\s+\d{1,2}:\d{2}(?:\s*[APap][Mm])?\s*[-–])"
)

NUMBERED_MSG_RE = re.compile(r"^\s*\d{1,3}[\.\)]\s+\S")
SEPARATOR_LINE_RE = re.compile(r"^\s*[-=_*]{3,}\s*$")


def clean_raw_text(raw_text: str) -> str:
    """Normalize line endings and strip invisible WhatsApp export markers."""
    cleaned = INVISIBLE_CHARS_RE.sub("", raw_text or "")
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    return cleaned.strip()


def segment_messages(raw_text: str) -> List[str]:
    """
    Split a raw pasted WhatsApp batch into logical individual messages
    without breaking multi-line messages apart when delimiters exist.
    """
    text = clean_raw_text(raw_text)
    if not text:
        return []

    lines = text.split("\n")
    non_empty_lines = [ln for ln in lines if ln.strip()]
    if not non_empty_lines:
        return []

    # 1. WhatsApp timestamp export format
    ts_count = sum(1 for ln in non_empty_lines if WHATSAPP_TIMESTAMP_RE.match(ln.strip()))
    if ts_count >= 1:
        messages: List[str] = []
        current: List[str] = []
        for ln in lines:
            stripped = ln.strip()
            if not stripped:
                continue
            if WHATSAPP_TIMESTAMP_RE.match(stripped):
                if current:
                    messages.append("\n".join(current))
                current = [stripped]
            else:
                if current:
                    current.append(stripped)
                else:
                    current = [stripped]
        if current:
            messages.append("\n".join(current))
        return messages

    # 2. Explicit separator lines (---, ===) or blank-line paragraphs
    has_separators = any(SEPARATOR_LINE_RE.match(ln) for ln in lines)
    has_blank_paragraphs = "\n\n" in re.sub(r"\n[ \t]+\n", "\n\n", text)
    if has_separators or has_blank_paragraphs:
        blocks: List[str] = []
        current = []
        for ln in lines:
            if not ln.strip() or SEPARATOR_LINE_RE.match(ln):
                if current:
                    blocks.append("\n".join(current))
                    current = []
            else:
                current.append(ln.strip())
        if current:
            blocks.append("\n".join(current))
        if len(blocks) >= 2:
            return blocks

    # 3. Numbered list format (e.g. "1. bhaiya...", "2. Send...")
    numbered_count = sum(1 for ln in non_empty_lines if NUMBERED_MSG_RE.match(ln))
    if numbered_count >= 2 and numbered_count >= len(non_empty_lines) * 0.5:
        messages = []
        current = []
        for ln in non_empty_lines:
            if NUMBERED_MSG_RE.match(ln):
                if current:
                    messages.append("\n".join(current))
                current = [ln.strip()]
            else:
                current.append(ln.strip())
        if current:
            messages.append("\n".join(current))
        return messages

    # 4. Default: each non-empty line is one message, except explicit sub-items
    # (bullets/indented lines) immediately under a header line ending with ":".
    messages = []
    for ln in non_empty_lines:
        stripped = ln.strip()
        is_indented_or_bullet = bool(re.match(r"^(?:\s{2,}\S|[•*]\s+\S|-\s+\S)", ln))
        if messages and is_indented_or_bullet and messages[-1].rstrip().endswith(":"):
            messages[-1] = f"{messages[-1]}\n{stripped}"
        elif messages and re.match(r"^[•*]\s+\S", stripped):
            messages[-1] = f"{messages[-1]}\n{stripped}"
        else:
            messages.append(stripped)
    return messages


def build_batches(raw_text: str, max_messages_per_batch: int = 18, max_chars_per_batch: int = 3500) -> List[List[str]]:
    """
    Group segmented messages into LLM-sized batches so even a 200-message
    daily paste stays well under free-tier LLM output token limits.
    """
    messages = segment_messages(raw_text)
    if not messages:
        return []

    batches: List[List[str]] = []
    current_batch: List[str] = []
    current_chars = 0

    for msg in messages:
        msg_len = len(msg) + 8
        would_exceed_count = len(current_batch) >= max_messages_per_batch
        would_exceed_chars = current_batch and (current_chars + msg_len > max_chars_per_batch)
        if would_exceed_count or would_exceed_chars:
            batches.append(current_batch)
            current_batch = []
            current_chars = 0
        current_batch.append(msg)
        current_chars += msg_len

    if current_batch:
        batches.append(current_batch)

    return batches
