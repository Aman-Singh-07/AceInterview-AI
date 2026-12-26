"""
agents/resume/resume_formatter.py

Parses, validates, and verifies structured resume + optional JD extraction
responses into versioned Pydantic models.

Phase 3C:
- Any unexpected LLM-emitted `ats_score` or `interview_score` is completely
  ignored; official scores are computed exclusively by services/ats_scorer.py.
- Privacy guarantee: never logs raw AI response bodies, raw JD text, or raw
  Pydantic validation input payloads.
"""

import logging
from typing import List, Optional, Sequence, Tuple
from pydantic import ValidationError

from schemas.candidate_profile import (
    CANDIDATE_SCHEMA_VERSION,
    EXTRACTION_VERSION,
    RESUME_PROMPT_VERSION,
    ROLE_CATALOG_VERSION,
    RUBRIC_VERSION,
    SCORING_ENGINE_VERSION,
    verify_and_build_candidate_profile,
    verify_and_build_jd_requirements,
)
from utils.json_cleaner import clean_and_parse_json, merge_with_fallback_meta

EXPECTED_KEYS = [
    "candidate_summary",
    "technical_skills",
    "missing_skills",
    "strengths",
    "improvements",
    "recommended_topics",
    "suggestions",
    "profile",
    "jd_requirements",
]

FALLBACK_DATA = {
    "candidate_summary": "Analysis currently unavailable.",
    "technical_skills": [],
    "missing_skills": [],
    "strengths": [],
    "improvements": [],
    "recommended_topics": [],
    "suggestions": ["Please try analyzing the resume again."],
}

_REQUIRED_STRING_KEYS = ("candidate_summary",)


def _clean_string_list(raw_list, drop_placeholders: bool = True) -> List[str]:
    if not isinstance(raw_list, list):
        return []
    out: List[str] = []
    for item in raw_list:
        if not isinstance(item, str):
            continue
        cleaned = item.strip()
        if not cleaned:
            continue
        if drop_placeholders and cleaned.lower() == "not found":
            continue
        out.append(cleaned)
    return out


def parse_granite_json_with_meta(
    raw_text,
    *,
    target_role: str = "Software Engineer",
    target_seniority: str = "unspecified",
    source_lines: Optional[Sequence[Tuple[str, str, str]]] = None,
    jd_lines: Optional[Sequence[Tuple[str, str]]] = None,
    extraction_metadata: Optional[dict] = None,
    jd_provided: bool = False,
):
    """
    Cleans, validates, and verifies an AI extraction payload.
    Returns `(data_dict, quality, missing_fields)`.
    Never accepts or trusts LLM-generated `ats_score` or `interview_score`.
    """
    if not raw_text or not str(raw_text).strip():
        logging.error("resume_parse_failed reason=empty_output")
        data = dict(FALLBACK_DATA)
        data["ats_score"] = None
        data["interview_score"] = None
        data["candidate_profile"] = None
        data["ai_jd_requirements"] = []
        data["extraction_quality"] = extraction_metadata if isinstance(extraction_metadata, dict) else None
        data["schema_version"] = CANDIDATE_SCHEMA_VERSION
        data["rubric_version"] = RUBRIC_VERSION
        data["scoring_engine_version"] = SCORING_ENGINE_VERSION
        data["role_catalog_version"] = ROLE_CATALOG_VERSION
        return data, "fallback", list(FALLBACK_DATA.keys())

    parsed = clean_and_parse_json(raw_text, expected_keys=EXPECTED_KEYS)
    if parsed is None or not isinstance(parsed, dict):
        logging.error("resume_parse_failed reason=no_recoverable_json")
        data = dict(FALLBACK_DATA)
        data["ats_score"] = None
        data["interview_score"] = None
        data["candidate_profile"] = None
        data["ai_jd_requirements"] = []
        data["extraction_quality"] = extraction_metadata if isinstance(extraction_metadata, dict) else None
        data["schema_version"] = CANDIDATE_SCHEMA_VERSION
        data["rubric_version"] = RUBRIC_VERSION
        data["scoring_engine_version"] = SCORING_ENGINE_VERSION
        data["role_catalog_version"] = ROLE_CATALOG_VERSION
        return data, "fallback", list(FALLBACK_DATA.keys())

    merged, _, missing_fields = merge_with_fallback_meta(
        parsed,
        FALLBACK_DATA,
        reject_blank_strings=True,
    )

    # Explicitly discard any LLM-emitted score fields — backend owns scoring exclusively.
    merged.pop("ats_score", None)
    merged["ats_score"] = None
    merged["interview_score"] = None

    for list_key in ("technical_skills", "missing_skills", "strengths", "improvements", "recommended_topics", "suggestions"):
        if list_key in parsed and isinstance(parsed.get(list_key), list):
            merged[list_key] = _clean_string_list(parsed.get(list_key))
        elif list_key not in parsed:
            merged[list_key] = list(FALLBACK_DATA[list_key])

    candidate_profile_dict = None
    rejected_claims_count = 0
    profile_warnings: List[str] = []
    if isinstance(parsed.get("profile"), dict):
        try:
            profile_obj, rejected_claims_count, profile_warnings = verify_and_build_candidate_profile(
                parsed["profile"],
                target_role=target_role,
                source_lines=source_lines or (),
                extraction_metadata=extraction_metadata,
                target_seniority=target_seniority,
                jd_provided=jd_provided,
            )
            if profile_obj is not None:
                candidate_profile_dict = profile_obj.model_dump(mode="json")
                verified_skills = profile_obj.all_verified_skill_names()
                merged["technical_skills"] = verified_skills
                missing_fields = [f for f in missing_fields if f not in ("technical_skills", "missing_skills")]
        except ValidationError as exc:
            err_types = sorted({e.get("type", "validation_error") for e in exc.errors()})
            logging.warning(
                "candidate_profile_validation_failed error_count=%d types=%s",
                len(exc.errors()),
                ",".join(err_types[:8]),
            )
            profile_warnings.append("profile_schema_validation_failed")
            if "profile" not in missing_fields:
                missing_fields.append("profile")

    # Verify optional AI-extracted JD requirements strictly against JD_L<n> namespace only.
    verified_jd_reqs = []
    if jd_lines and isinstance(parsed.get("jd_requirements"), list):
        verified_jd_reqs = [
            r.model_dump(mode="json")
            for r in verify_and_build_jd_requirements(parsed.get("jd_requirements"), jd_lines)
        ]

    for req_str in _REQUIRED_STRING_KEYS:
        val = parsed.get(req_str)
        if not isinstance(val, str) or not val.strip():
            merged[req_str] = FALLBACK_DATA[req_str]
            if req_str not in missing_fields:
                missing_fields.append(req_str)

    has_substantive_content = (
        ("candidate_summary" not in missing_fields)
        or (candidate_profile_dict is not None)
    )
    if not has_substantive_content or len(missing_fields) >= len(FALLBACK_DATA):
        quality = "fallback"
    elif (
        missing_fields
        or (isinstance(extraction_metadata, dict) and extraction_metadata.get("content_omitted"))
        or (isinstance(extraction_metadata, dict) and extraction_metadata.get("partial_extraction"))
    ):
        quality = "partial"
    else:
        quality = "valid"

    merged["candidate_profile"] = candidate_profile_dict
    merged["ai_jd_requirements"] = verified_jd_reqs
    merged["extraction_quality"] = extraction_metadata if isinstance(extraction_metadata, dict) else None
    merged["rejected_claims_count"] = rejected_claims_count
    merged["profile_warnings"] = profile_warnings
    merged["schema_version"] = CANDIDATE_SCHEMA_VERSION
    merged["extraction_version"] = EXTRACTION_VERSION
    merged["prompt_version"] = RESUME_PROMPT_VERSION
    merged["rubric_version"] = RUBRIC_VERSION
    merged["scoring_engine_version"] = SCORING_ENGINE_VERSION
    merged["role_catalog_version"] = ROLE_CATALOG_VERSION

    logging.info(
        "resume_parse_done quality=%s has_profile=%s jd_reqs=%d missing_count=%d rejected_claims=%d",
        quality,
        candidate_profile_dict is not None,
        len(verified_jd_reqs),
        len(missing_fields),
        rejected_claims_count,
    )
    return merged, quality, missing_fields


def parse_granite_json(raw_text):
    """Backward-compatible wrapper returning the normalized extraction dictionary."""
    data, _, _ = parse_granite_json_with_meta(raw_text)
    return data
