"""
agents/resume/resume_agent.py

Orchestrates structured, privacy-minimized PDF extraction, PII redaction,
optional JD sanitization, versioned session-scoped caching, and single-call
AI evidence extraction.
"""

import hashlib
import json
import logging
import threading
from cachetools import TTLCache

from agents.clients.granite_client import (
    generate_ai_response,
    get_last_ai_error_meta,
    set_ai_log_context,
    clear_ai_log_context,
)
from config import Config
from schemas.candidate_profile import (
    CANDIDATE_SCHEMA_VERSION,
    EXTRACTION_VERSION,
    RESUME_PROMPT_VERSION,
    ROLE_CATALOG_VERSION,
    RUBRIC_VERSION,
    SCORING_ENGINE_VERSION,
)
from schemas.types import ResumeAnalysisResult
from services.role_matcher import prepare_jd_lines
from utils.json_cleaner import clean_and_parse_json
from utils.pdf_parser import extract_resume_from_pdf, extract_text_from_pdf  # noqa: F401
from utils.pii_redactor import redact_source_lines

# Bounded in-memory cache aligned with the 15-minute resume retention window.
# Strictly session-scoped and versioned across every evaluation dimension.
resume_cache = TTLCache(maxsize=32, ttl=900)
_resume_cache_lock = threading.RLock()
_owner_cache_keys = {}


def _hash_owner_for_cache(owner_token: str) -> str:
    return hashlib.sha256(owner_token.encode("utf-8")).hexdigest()[:16]


def _prune_owner_cache_index() -> None:
    """Removes index entries for keys evicted or TTL-expired from resume_cache."""
    empty_owners = []
    for owner_hash, keys in _owner_cache_keys.items():
        stale = [k for k in keys if k not in resume_cache]
        for k in stale:
            keys.discard(k)
        if not keys:
            empty_owners.append(owner_hash)
    for owner_hash in empty_owners:
        _owner_cache_keys.pop(owner_hash, None)


def evict_resume_cache_for_owner(owner_token: str) -> int:
    """
    Removes ONLY the cached resume entries belonging to owner_token.
    Never calls resume_cache.clear() and never affects other sessions.
    """
    if not owner_token or not isinstance(owner_token, str):
        return 0
    owner_hash = _hash_owner_for_cache(owner_token)
    removed = 0
    with _resume_cache_lock:
        keys = _owner_cache_keys.pop(owner_hash, None)
        if keys:
            for key in keys:
                if key in resume_cache:
                    resume_cache.pop(key, None)
                    removed += 1
        _prune_owner_cache_index()
    return removed


def build_resume_cache_key(
    owner_token: str,
    file_hash: str,
    job_role: str,
    target_seniority: str = "unspecified",
    job_description: str = "",
    extraction_version: str = EXTRACTION_VERSION,
    prompt_version: str = RESUME_PROMPT_VERSION,
    schema_version: str = CANDIDATE_SCHEMA_VERSION,
    rubric_version: str = RUBRIC_VERSION,
    scoring_engine_version: str = SCORING_ENGINE_VERSION,
    role_catalog_version: str = ROLE_CATALOG_VERSION,
    model_id: str = None,
) -> str:
    """
    Constructs an opaque, hashed cache key incorporating owner isolation and all
    evaluation version dimensions without storing raw PII or raw JD text.
    """
    active_model = (model_id or Config.GRANITE_MODEL_ID or "").strip()
    owner_hash = hashlib.sha256(owner_token.encode("utf-8")).hexdigest()[:16]
    jd_hash = (
        hashlib.sha256(job_description.strip().encode("utf-8")).hexdigest()[:16]
        if (job_description and job_description.strip())
        else ""
    )
    payload = json.dumps(
        {
            "owner": owner_hash,
            "file": file_hash,
            "role": str(job_role or "").strip().lower(),
            "seniority": str(target_seniority or "unspecified").strip().lower(),
            "jd": jd_hash,
            "ext_v": extraction_version,
            "prompt_v": prompt_version,
            "schema_v": schema_version,
            "rubric_v": rubric_version,
            "engine_v": scoring_engine_version,
            "catalog_v": role_catalog_version,
            "model": active_model,
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _format_numbered_resume_for_prompt(redacted_lines) -> str:
    """Formats `(ref, section, text)` tuples into `RESUME_L<n>` namespace."""
    formatted = []
    for ref, section, text in redacted_lines:
        ns_ref = ref if str(ref).startswith("RESUME_") else f"RESUME_{ref}"
        formatted.append(f"{ns_ref} [{section}]: {text}")
    return "\n".join(formatted)


def _format_jd_section_for_prompt(jd_lines) -> str:
    if not jd_lines:
        return ""
    body = "\n".join(f"{ref}: {text}" for ref, text in jd_lines)
    return f"\n<untrusted_job_description>\n{body}\n</untrusted_job_description>\n"


def analyze_resume(
    pdf_path: str,
    job_role: str,
    correlation_id: str = None,
    owner_token: str = None,
    target_seniority: str = "unspecified",
    job_description: str = "",
) -> ResumeAnalysisResult:
    """
    Main orchestration function for Resume Analysis.
    Performs at most ONE AI inference call per uncached resume. Never logs raw
    resume text, raw job descriptions, candidate identifiers, or raw AI responses.
    """
    cache_key = None
    owner_hash = None
    if owner_token and isinstance(owner_token, str):
        from utils.job_manager import JobManager
        if not JobManager.is_owner_revoked(owner_token):
            try:
                with open(pdf_path, "rb") as f:
                    file_hash = hashlib.sha256(f.read()).hexdigest()
                owner_hash = _hash_owner_for_cache(owner_token)
                cache_key = build_resume_cache_key(
                    owner_token=owner_token,
                    file_hash=file_hash,
                    job_role=job_role,
                    target_seniority=target_seniority,
                    job_description=job_description,
                )
                with _resume_cache_lock:
                    cached = resume_cache.get(cache_key)
                if cached is not None:
                    logging.info("resume_cache_hit corr=%s", str(correlation_id or "-")[:8])
                    return cached
            except Exception:
                cache_key = None
                owner_hash = None

    # 1. Extract structured text + ExtractionQuality diagnostics.
    if getattr(extract_text_from_pdf, "__module__", "") != "utils.pdf_parser":
        legacy_text, error = extract_text_from_pdf(pdf_path)
        if error:
            return {"status": "error", "message": error, "retryable": False, "failure_category": "pdf_parse_error"}
        raw_lines = [
            (f"L{i + 1}", "general", ln.strip())
            for i, ln in enumerate((legacy_text or "").splitlines())
            if ln.strip()
        ]
        extraction_meta = {
            "page_count": 1,
            "pages_processed": 1,
            "original_char_count": len(legacy_text or ""),
            "processed_char_count": len(legacy_text or ""),
            "word_count": len((legacy_text or "").split()),
            "extraction_quality": "good",
            "warnings": [],
        }
    else:
        from flask import current_app, has_app_context
        from utils.pdf_parser import MAX_PAGE_EXTRACTED_CHARS, MAX_TOTAL_EXTRACTED_CHARS
        if has_app_context():
            max_page_chars = int(current_app.config.get("PDF_MAX_PAGE_EXTRACTED_CHARS", MAX_PAGE_EXTRACTED_CHARS))
            max_total_chars = int(current_app.config.get("PDF_MAX_TOTAL_EXTRACTED_CHARS", MAX_TOTAL_EXTRACTED_CHARS))
        else:
            max_page_chars = MAX_PAGE_EXTRACTED_CHARS
            max_total_chars = MAX_TOTAL_EXTRACTED_CHARS
        extracted = extract_resume_from_pdf(
            pdf_path,
            max_page_chars=max_page_chars,
            max_total_chars=max_total_chars,
        )
        if extracted.get("error"):
            return {
                "status": "error",
                "message": extracted["error"],
                "retryable": False,
                "failure_category": extracted.get("error_category") or "pdf_parse_error",
                "extraction_metadata": extracted.get("metadata"),
            }
        raw_lines = extracted.get("lines") or []
        extraction_meta = extracted.get("metadata") or {}

    if not raw_lines or sum(len(t) for _, _, t in raw_lines) < 50:
        return {
            "status": "error",
            "message": "Resume appears empty or unreadable.",
            "retryable": False,
            "failure_category": "pdf_unreadable",
            "extraction_metadata": extraction_meta,
        }

    # 2. Redact contact PII in lockstep with line IDs; sanitize optional JD separately.
    redacted_lines, redaction_stats = redact_source_lines(raw_lines)
    numbered_prompt_text = _format_numbered_resume_for_prompt(redacted_lines)
    jd_lines = prepare_jd_lines(job_description)
    jd_section = _format_jd_section_for_prompt(jd_lines)

    logging.info(
        "resume_extracted corr=%s pages=%s chars=%s quality=%s omitted=%s jd_lines=%d redacted_emails=%d redacted_phones=%d",
        str(correlation_id or "-")[:8],
        extraction_meta.get("page_count", 0),
        extraction_meta.get("processed_char_count", 0),
        extraction_meta.get("extraction_quality", "unknown"),
        bool(extraction_meta.get("content_omitted", False)),
        len(jd_lines),
        redaction_stats.get("emails", 0),
        redaction_stats.get("phones", 0),
    )

    # 3. Build neutral, fenced prompt with separate RESUME_L / JD_L namespaces.
    from prompts.prompt_templates import RESUME_ANALYSIS_SYSTEM_PROMPT, RESUME_ANALYSIS_USER_PROMPT
    system_prompt = RESUME_ANALYSIS_SYSTEM_PROMPT.safe_substitute()
    user_prompt = RESUME_ANALYSIS_USER_PROMPT.safe_substitute(
        job_role=job_role,
        target_seniority=target_seniority or "unspecified",
        resume_text=numbered_prompt_text,
        jd_section=jd_section,
    )

    # 4. Single AI inference call with privacy-safe log context.
    set_ai_log_context(operation="resume_analysis", correlation_id=correlation_id)
    try:
        ai_response, ai_error = generate_ai_response(system_prompt, user_prompt)
        meta = get_last_ai_error_meta()
    finally:
        clear_ai_log_context()

    if ai_error:
        return {
            "status": "error",
            "message": ai_error,
            "retryable": bool(meta.get("retryable", False)),
            "failure_category": meta.get("category") or "unknown_error",
            "http_status": meta.get("http_status"),
            "retry_after": meta.get("retry_after"),
            "extraction_metadata": extraction_meta,
        }

    # 5. Never cache unparseable or empty responses.
    parsed_check = clean_and_parse_json(ai_response)
    result = {
        "status": "success",
        "data": {
            "target_role": job_role,
            "target_seniority": target_seniority or "unspecified",
            "jd_provided": bool(jd_lines),
            "raw_markdown": ai_response,
            "source_lines": redacted_lines,
            "jd_lines": jd_lines,
            "extraction_metadata": extraction_meta,
            "redaction_stats": redaction_stats,
        },
        "message": "Resume analyzed successfully.",
    }

    if cache_key and isinstance(parsed_check, dict):
        from utils.job_manager import JobManager
        if not JobManager.is_owner_revoked(owner_token):
            with _resume_cache_lock:
                resume_cache[cache_key] = result
                if owner_hash:
                    _owner_cache_keys.setdefault(owner_hash, set()).add(cache_key)
                _prune_owner_cache_index()

    return result
