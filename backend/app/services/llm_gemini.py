from __future__ import annotations

import json
import os
import re
from typing import Any

import httpx

from app.models import (
    DatasetProfile,
    FollowUpQuestion,
    FollowUpRequest,
    FollowUpResponse,
    LLMStatus,
    ObjectivesInput,
    ProtocolInput,
)

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
BASE_ALLOWED_MODELS = ["gemini-2.5-flash", "gemini-2.5-pro"]


def get_gemini_api_key() -> str:
    return (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()


def get_available_models() -> list[str]:
    default_m = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or "gemini-2.5-flash"
    models = list(BASE_ALLOWED_MODELS)
    if default_m not in models:
        models.insert(0, default_m)
    return models


def resolve_gemini_model(requested: str | None = None) -> str:
    default_m = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or "gemini-2.5-flash"
    if not requested or not requested.strip():
        return default_m
    choice = requested.strip()
    allowed = get_available_models()
    if choice not in allowed:
        raise ValueError(f"Unsupported Gemini model '{choice}'. Allowed: {', '.join(allowed)}")
    return choice


def get_llm_status() -> LLMStatus:
    key = get_gemini_api_key()
    model = resolve_gemini_model(None)
    available = get_available_models()
    if key:
        return LLMStatus(
            provider="gemini",
            configured=True,
            model=model,
            available_models=available,
            message=f"Connected to Gemini ({model}).",
        )
    return LLMStatus(
        provider="gemini",
        configured=False,
        model=model,
        available_models=available,
        message="GEMINI_API_KEY is not set. Using deterministic fallback until connected.",
    )


def _compact_profile(dataset: DatasetProfile) -> dict[str, Any]:
    return {
        "file_name": dataset.file_name,
        "format": dataset.format,
        "row_count": dataset.row_count,
        "variables": [
            {
                "name": v.name,
                "clean_name": v.clean_name,
                "label": v.label,
                "scale": v.scale,
                "role": v.role,
                "missing_pct": v.missing_pct,
                "summary": v.summary,
                "levels": v.levels[:10],
                "ref_level": v.ref_level,
            }
            for v in dataset.variables
            if v.include
        ],
    }


def _strip_code_fences(text: str) -> str:
    cleaned = text.strip()
    m = re.match(r"^```(?:r|R|json)?\s*\n([\s\S]*?)\n```$", cleaned)
    return m.group(1).strip() if m else cleaned


def _call_gemini(
    prompt: str,
    system_instruction: str,
    response_mime_type: str = "text/plain",
    timeout_sec: float = 60.0,
    model: str | None = None,
) -> str:
    api_key = get_gemini_api_key()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured.")

    chosen_model = resolve_gemini_model(model)
    url = f"{GEMINI_API_BASE}/models/{chosen_model}:generateContent"

    payload: dict[str, Any] = {
        "systemInstruction": {"parts": [{"text": system_instruction}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": response_mime_type,
        },
    }

    with httpx.Client(timeout=timeout_sec) as client:
        resp = client.post(
            url,
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
            },
            json=payload,
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"Gemini API error ({resp.status_code}): {resp.text[:300]}")
        data = resp.json()

    candidates = data.get("candidates") or []
    if not candidates:
        raise RuntimeError("Gemini API returned no candidates.")
    parts = (candidates[0].get("content") or {}).get("parts") or []
    text = "".join(str(p.get("text") or "") for p in parts).strip()
    if not text:
        raise RuntimeError("Gemini API returned an empty response.")
    return text


def generate_gemini_follow_up_questions(
    req: FollowUpRequest, model: str | None = None
) -> FollowUpResponse:
    system_prompt = (
        "You are a senior biostatistician and quantitative research methodologist. "
        "Given a dataset schema profile (never raw patient rows), research objectives, and optional study protocol, "
        "return strictly valid JSON with keys: "
        '{"detected_flags": ["..."], "questions": [{"id": "q1", "category": "...", "question": "...", '
        '"rationale": "...", "options": ["...", "..."], "recommended": "..."}]}. '
        "Generate 4 to 6 concise, high-value methodological follow-up questions covering study design, "
        "data management/recoding, missingness, distributional assumptions, and multivariate confounding."
    )
    user_payload = {
        "dataset_profile": _compact_profile(req.dataset),
        "objectives": req.objectives.model_dump(),
        "protocol": {
            "text": (req.protocol.text or "")[:4000],
            "inclusion_criteria": req.protocol.inclusion_criteria,
            "primary_hypothesis": req.protocol.primary_hypothesis,
        },
    }
    raw = _call_gemini(
        prompt=json.dumps(user_payload, indent=2),
        system_instruction=system_prompt,
        response_mime_type="application/json",
        model=model or req.model,
    )
    parsed = json.loads(_strip_code_fences(raw))
    questions = [FollowUpQuestion(**q) for q in parsed.get("questions", [])]
    flags = [str(f) for f in parsed.get("detected_flags", [])]
    return FollowUpResponse(questions=questions, detected_flags=flags)


def refine_r_script_with_gemini(
    script: str,
    instruction: str,
    dataset: DatasetProfile,
    objectives: ObjectivesInput | None = None,
    protocol: ProtocolInput | None = None,
    model: str | None = None,
) -> tuple[str, str, str]:
    chosen_model = resolve_gemini_model(model)
    system_prompt = (
        "You are an expert R programmer and biostatistician. "
        "Modify the provided R script strictly according to the researcher's instruction while preserving "
        "reproducibility, tidyverse/gtsummary/rstatix best practices, and valid column names from the dataset profile. "
        'Return strictly valid JSON: {"updated_script": "...", "explanation": "Brief 1-2 sentence summary of changes."}.'
    )
    user_payload = {
        "instruction": instruction,
        "dataset_profile": _compact_profile(dataset),
        "objectives": objectives.model_dump() if objectives else {},
        "protocol_excerpt": (protocol.text or "")[:2000] if protocol else "",
        "current_script": script,
    }
    raw = _call_gemini(
        prompt=json.dumps(user_payload, indent=2),
        system_instruction=system_prompt,
        response_mime_type="application/json",
        model=chosen_model,
    )
    parsed = json.loads(_strip_code_fences(raw))
    updated = _strip_code_fences(str(parsed.get("updated_script") or script))
    explanation = str(parsed.get("explanation") or "Updated R script using Gemini.")
    return updated, explanation, chosen_model


def autofix_r_script_with_gemini(
    script: str,
    stderr: str,
    error_summary: str,
    dataset: DatasetProfile,
    model: str | None = None,
) -> tuple[str, str, str]:
    chosen_model = resolve_gemini_model(model)
    system_prompt = (
        "You are an expert R debugging assistant. "
        "Given a failing R script, the sandboxed R error output, and the dataset profile, "
        "diagnose the root cause and return a corrected, runnable R script. "
        'Return strictly valid JSON: {"fixed_script": "...", "diagnosis": "Brief 1-2 sentence explanation of the fix."}.'
    )
    user_payload = {
        "error_summary": error_summary,
        "stderr": stderr[:4000],
        "dataset_profile": _compact_profile(dataset),
        "failing_script": script,
    }
    raw = _call_gemini(
        prompt=json.dumps(user_payload, indent=2),
        system_instruction=system_prompt,
        response_mime_type="application/json",
        model=chosen_model,
    )
    parsed = json.loads(_strip_code_fences(raw))
    fixed = _strip_code_fences(str(parsed.get("fixed_script") or script))
    diagnosis = str(parsed.get("diagnosis") or "Applied automated fix using Gemini.")
    return fixed, diagnosis, chosen_model
