from __future__ import annotations

import io
import os
import re

from docx import Document
from pypdf import PdfReader

from app.models import ProtocolExtract, StudyDesign


def _detect_design(text: str) -> StudyDesign | None:
    low = text.lower()
    if any(k in low for k in ["cox", "kaplan", "hazard ratio", "time-to-event", "survival", "censoring"]):
        return "survival"
    if any(k in low for k in ["randomized", "randomised", "rct", "placebo", "allocation", "clinical trial"]):
        return "rct"
    if any(k in low for k in ["longitudinal", "repeated measures", "mixed-effects", "multilevel", "clustered"]):
        return "longitudinal_clustered"
    if any(k in low for k in ["case-control", "case control", "matched controls"]):
        return "case_control"
    if any(k in low for k in ["cohort", "prospective", "retrospective follow-up"]):
        return "cohort"
    if any(k in low for k in ["cross-sectional", "cross sectional", "survey"]):
        return "cross_sectional"
    return None


def _detect_alpha(text: str) -> str | None:
    m = re.search(r"(?:alpha|significance level|p\s*<)\s*[=:]?\s*(0\.\d+)", text, re.IGNORECASE)
    if m and m.group(1) in {"0.05", "0.01", "0.10", "0.001"}:
        return m.group(1)
    return None


def _extract_snippet(text: str, pattern: str) -> str:
    m = re.search(pattern, text, re.IGNORECASE)
    if not m:
        return ""
    snippet = m.group(1).strip()
    snippet = re.sub(r"\s+", " ", snippet)
    return snippet[:280]


def parse_protocol_file(file_bytes: bytes, file_name: str) -> ProtocolExtract:
    ext = os.path.splitext(file_name or "")[1].lstrip(".").lower() or "txt"

    if ext == "pdf":
        reader = PdfReader(io.BytesIO(file_bytes))
        pages = [page.extract_text() or "" for page in reader.pages]
        text = "\n\n".join(p.strip() for p in pages if p.strip())
    elif ext == "docx":
        doc = Document(io.BytesIO(file_bytes))
        paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        text = "\n".join(paragraphs)
    elif ext in {"txt", "md", "markdown"}:
        text = file_bytes.decode("utf-8", errors="replace").strip()
    else:
        raise ValueError(f"Unsupported protocol format: .{ext}. Use PDF, DOCX, TXT, or MD.")

    trimmed = text[:20000]
    suggested_design = _detect_design(trimmed)
    suggested_alpha = _detect_alpha(trimmed)
    suggested_inclusion = _extract_snippet(
        trimmed, r"inclusion\s+criteria\s*[:\-]\s*([^\n\.]+(?:\.[^\n\.]+)?)"
    )
    suggested_hypothesis = _extract_snippet(
        trimmed, r"(?:primary\s+)?hypothesis\s*[:\-]\s*([^\n\.]+(?:\.[^\n\.]+)?)"
    )

    return ProtocolExtract(
        file_name=file_name,
        format=ext,
        char_count=len(text),
        text=trimmed,
        suggested_design=suggested_design,
        suggested_alpha=suggested_alpha,
        suggested_inclusion=suggested_inclusion,
        suggested_hypothesis=suggested_hypothesis,
    )
