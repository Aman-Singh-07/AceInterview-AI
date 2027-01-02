"""
services/dashboard_presenter.py

Pure presentation-layer adapter transforming existing Phase 3B/3C session and
assessment dictionaries into safe, user-friendly view data for
templates/dashboard.html.

Does NOT modify scoring weights, formulas, evidence verification, schemas,
cache keys, or version constants. Does NOT call any LLM or external service.
"""

from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

EXCERPT_PREVIEW_LIMIT = 160

_DEFAULT_CREDENTIAL_DISCLAIMER = (
    "Certifications and achievements are resume-reported and not independently authenticated."
)

_CONFIDENCE_META: Dict[str, dict] = {
    "high": {
        "label": "High",
        "text_class": "text-success",
        "border_class": "border-success",
        "icon": "bi-shield-check",
        "description": (
            "Readable PDF extraction and source-matched resume excerpt coverage are strong for the submitted resume."
        ),
    },
    "medium": {
        "label": "Medium",
        "text_class": "text-info",
        "border_class": "border-info",
        "icon": "bi-shield-exclamation",
        "description": (
            "Some extraction, evidence-coverage, or source-matching limitations reduced confidence in this estimate."
        ),
    },
    "low": {
        "label": "Low",
        "text_class": "text-warning",
        "border_class": "border-warning",
        "icon": "bi-exclamation-triangle",
        "description": (
            "Notable extraction or source-matching limitations affect the reliability of this estimate."
        ),
    },
    "insufficient_evidence": {
        "label": "Insufficient Evidence",
        "text_class": "text-warning",
        "border_class": "border-warning",
        "icon": "bi-question-circle",
        "description": (
            "Adequate source-matched resume evidence could not be established for this assessment."
        ),
    },
}

_EXTRACTION_QUALITY_META: Dict[str, dict] = {
    "good": {"label": "Good", "text_class": "text-success", "icon": "bi-file-earmark-check"},
    "partial": {"label": "Partial", "text_class": "text-info", "icon": "bi-file-earmark-diff"},
    "low": {"label": "Low", "text_class": "text-warning", "icon": "bi-file-earmark-x"},
}

_SUBCRITERIA_LABELS: Dict[str, str] = {
    "core_groups_evaluated": "Core Groups Evaluated",
    "preferred_groups_evaluated": "Preferred Groups Evaluated",
    "core_score": "Core Tier Points",
    "preferred_score": "Preferred Tier Points",
    "relevance": "Role Relevance",
    "technical_depth": "Technical Depth",
    "breadth_or_ownership": "Breadth / Ownership",
    "eligible_entries": "Source-Matched Entries Considered",
    "relevant_fulltime_roles": "Relevant Full-Time Roles",
    "matched": "Competencies Demonstrated",
    "evaluated": "Competencies Evaluated",
    "verified_quantified_metrics": "Source-Matched Quantified Metrics",
    "quantified_score": "Quantified Impact Points",
    "qualitative_items": "Qualitative / Award Items",
    "certifications_self_reported": "Self-Reported Certifications",
    "certifications_score": "Certification Points",
    "qualitative_score": "Qualitative & Certification Points",
    "section_organization": "Section Organization",
    "identifiable_entries": "Identifiable Entries",
    "description_clarity": "Description Clarity",
    "text_extractability": "Text Extractability",
    "encoding_integrity": "Encoding Integrity",
    "section_boundaries": "Section Boundaries",
}

_SKIP_SUBCRITERIA_KEYS = {"status", "reason"}

_PROFILE_WARNING_MESSAGES: Dict[str, str] = {
    "unverified_graduation_year_rejected": (
        "The graduation year could not be confirmed from the education evidence and was excluded."
    ),
    "unverified_summary_excluded": (
        "A generated summary statement could not be confirmed from the extracted source text and was excluded."
    ),
    "unverified_quantified_impact_flag_ignored": (
        "A quantified-impact indicator could not be confirmed from the supporting excerpt and was not counted."
    ),
    "seniority_downgraded_no_experience_evidence": (
        "Seniority level could not be confirmed without source-matched professional experience evidence."
    ),
    "profile_missing": (
        "Structured resume evidence could not be extracted for this assessment."
    ),
    "profile_schema_validation_failed": (
        "Part of the extracted resume structure could not be validated against the expected format."
    ),
}

_REQUIREMENT_STATUS_META: Dict[str, dict] = {
    "demonstrated": {
        "label": "Demonstrated",
        "group": "demonstrated",
        "badge_class": "bg-success-subtle text-success border border-success",
        "icon": "bi-check-circle",
    },
    "transferable": {
        "label": "Partially Demonstrated (Transferable)",
        "group": "partial",
        "badge_class": "bg-info-subtle text-info border border-info",
        "icon": "bi-arrow-left-right",
    },
    "inferred": {
        "label": "Partially Demonstrated (Inferred)",
        "group": "partial",
        "badge_class": "bg-info-subtle text-info border border-info",
        "icon": "bi-info-circle",
    },
    "listed": {
        "label": "Listed, Not Demonstrated",
        "group": "listed",
        "badge_class": "bg-warning-subtle text-warning border border-warning",
        "icon": "bi-journal-text",
    },
    "negated": {
        "label": "Not Demonstrated (Excluded Statement)",
        "group": "not_demonstrated",
        "badge_class": "bg-secondary-subtle text-secondary border border-secondary",
        "icon": "bi-slash-circle",
    },
    "not_demonstrated": {
        "label": "Not Demonstrated",
        "group": "not_demonstrated",
        "badge_class": "bg-danger-subtle text-danger border border-danger",
        "icon": "bi-dash-circle",
    },
}

_TIER_LABELS: Dict[str, str] = {
    "required": "Required",
    "core": "Core",
    "preferred": "Preferred",
}

# Strict per-category source buckets so excerpts never bleed across unrelated categories.
_CATEGORY_SOURCE_BUCKETS: Dict[str, Tuple[str, ...]] = {
    "technical_skills": (
        "programming_languages",
        "frameworks",
        "databases",
        "cloud_devops_tools",
        "other_tools",
        "internships",
        "professional_experience",
        "projects",
    ),
    "projects_experience": (
        "internships",
        "professional_experience",
        "projects",
    ),
    "role_competencies": (
        "demonstrated_competencies",
        "internships",
        "professional_experience",
        "projects",
        "achievements",
        "competitive_programming",
        "leadership",
    ),
    "impact_achievements": (
        "internships",
        "professional_experience",
        "projects",
        "achievements",
        "competitive_programming",
        "leadership",
        "certifications",
    ),
    "structure_clarity": (
        "education",
        "programming_languages",
        "frameworks",
        "databases",
        "cloud_devops_tools",
        "other_tools",
        "internships",
        "professional_experience",
        "projects",
        "evidence_references",
    ),
    "machine_readability": (
        "education",
        "programming_languages",
        "frameworks",
        "databases",
        "cloud_devops_tools",
        "other_tools",
        "internships",
        "professional_experience",
        "projects",
        "evidence_references",
    ),
}

_CREDENTIAL_BUCKET_LABELS: Tuple[Tuple[str, str, bool], ...] = (
    ("certifications", "Certifications", True),
    ("achievements", "Achievements", False),
    ("competitive_programming", "Competitive Programming", False),
    ("leadership", "Leadership", False),
)


# Explicit presentation-only phrase replacements for legacy scorer wording
# originating in services/ats_scorer.py (kept untouched). Never alters scores,
# matching logic, evidence references, or dict keys.
_PRESENTER_SCORER_PHRASES: Tuple[Tuple[str, str], ...] = (
    (
        "Clean text extraction with verified supporting evidence references.",
        "Clean text extraction with source-matched resume references.",
    ),
    (
        "No verified project, internship, or work entries extracted from the resume.",
        "No source-matched project, internship, or work entries extracted from the resume.",
    ),
    (
        "Entries lacked verified source excerpts.",
        "Entries lacked source-matched resume excerpts.",
    ),
    (
        "Mid/senior target expects verified domain-relevant full-time engineering ownership;",
        "Mid/senior target expects source-matched domain-relevant full-time engineering ownership;",
    ),
    (
        "deduplicated verified entries",
        "deduplicated source-matched entries",
    ),
    (
        "Competency not demonstrated in verified resume excerpts.",
        "Competency not demonstrated in source-matched resume excerpts.",
    ),
    (
        "strictly inside verified resume source excerpts",
        "strictly inside source-matched resume excerpts",
    ),
    (
        "and verified excerpt readability",
        "and source-matched excerpt readability",
    ),
    (
        "No verified candidate evidence items were extracted;",
        "No source-matched candidate evidence items were extracted;",
    ),
    (
        "evidence confidence reflects verified evidence coverage,",
        "evidence confidence reflects source-matched evidence coverage,",
    ),
    (
        "Evidence verification confidence:",
        "Evidence source-match confidence:",
    ),
)


def _present_scorer_text(text: str) -> str:
    if not text:
        return text
    out = text
    for src, dst in _PRESENTER_SCORER_PHRASES:
        if src in out:
            out = out.replace(src, dst)
    if out.startswith("Verified ") and " quantified metric(s)," in out:
        out = "Source-matched " + out[len("Verified "):]
    return out


def _clean_text(value, max_len: int = 400) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = " ".join(value.split()).strip()
    return cleaned[:max_len]


def _safe_nonneg_int(value) -> int:
    if isinstance(value, bool) or value is None:
        return 0
    try:
        parsed = int(value)
        return max(0, parsed)
    except (TypeError, ValueError):
        return 0


def _truncate_excerpt(excerpt: str, limit: int = EXCERPT_PREVIEW_LIMIT) -> Tuple[str, bool]:
    if len(excerpt) <= limit:
        return excerpt, False
    cut = excerpt[:limit].rstrip()
    last_space = cut.rfind(" ")
    if last_space >= int(limit * 0.65):
        cut = cut[:last_space].rstrip(" ,;:-")
    return f"{cut}...", True


def _is_verified_evidence(ev) -> bool:
    """Strictly requires verification_status == 'verified' before exposing any evidence."""
    if not isinstance(ev, Mapping):
        return False
    if str(ev.get("verification_status") or "").strip().lower() != "verified":
        return False
    return bool(_clean_text(ev.get("source_ref"), 40) and _clean_text(ev.get("excerpt"), 300))


def _format_evidence_item(ev: Mapping) -> dict:
    ref = _clean_text(ev.get("source_ref"), 40)
    section = _clean_text(ev.get("source_section"), 64).replace("_", " ").title()
    full_excerpt = _clean_text(ev.get("excerpt"), 300)
    preview, truncated = _truncate_excerpt(full_excerpt)
    return {
        "source_ref": ref,
        "source_section": section or "Resume",
        "preview": preview,
        "excerpt": full_excerpt,
        "truncated": truncated,
    }


def _collect_verified_evidence_by_ref(
    profile: Optional[Mapping],
    bucket_names: Iterable[str],
) -> Dict[str, List[dict]]:
    by_ref: Dict[str, List[dict]] = {}
    seen: set = set()
    if not isinstance(profile, Mapping):
        return by_ref

    for bucket in bucket_names:
        items = profile.get(bucket)
        if not isinstance(items, list):
            continue
        for entry in items:
            if not isinstance(entry, Mapping):
                continue
            ev = entry if bucket == "evidence_references" else entry.get("evidence")
            if not _is_verified_evidence(ev):
                continue
            formatted = _format_evidence_item(ev)
            dedup_key = (formatted["source_ref"], formatted["excerpt"])
            if dedup_key in seen:
                continue
            seen.add(dedup_key)
            by_ref.setdefault(formatted["source_ref"], []).append(formatted)
    return by_ref


def _build_subcriteria_rows(subcriteria: Optional[Mapping]) -> List[dict]:
    if not isinstance(subcriteria, Mapping):
        return []
    rows: List[dict] = []
    for raw_key, raw_val in subcriteria.items():
        if raw_key in _SKIP_SUBCRITERIA_KEYS:
            continue
        label = _SUBCRITERIA_LABELS.get(str(raw_key), str(raw_key).replace("_", " ").title())
        val = _clean_text(str(raw_val), 60) if raw_val is not None else ""
        if not val or val.lower() in ("none", "null"):
            continue
        rows.append({"label": label, "value": val})
    return rows


def _neutralize_requirement_note(status: str, raw_note: str) -> str:
    note = _clean_text(raw_note, 260)
    low = note.lower()
    if status in ("not_demonstrated", "negated"):
        if not note or low in ("not demonstrated in resume.", "not demonstrated."):
            return "Not demonstrated in the submitted resume evidence."
    if "not demonstrated in resume" in low:
        return note.replace("Not demonstrated in resume", "Not demonstrated in the submitted resume evidence")
    return _present_scorer_text(note) or (
        "Not demonstrated in the submitted resume evidence."
        if status in ("not_demonstrated", "negated")
        else ""
    )


def _format_requirement_item(item: Mapping) -> Optional[dict]:
    if not isinstance(item, Mapping):
        return None
    label = _clean_text(item.get("label"), 140)
    if not label:
        return None
    raw_status = str(item.get("status") or "not_demonstrated").strip().lower()
    meta = _REQUIREMENT_STATUS_META.get(raw_status, _REQUIREMENT_STATUS_META["not_demonstrated"])
    raw_tier = str(item.get("tier") or "core").strip().lower()
    tier_label = _TIER_LABELS.get(raw_tier, raw_tier.replace("_", " ").title())
    credit_raw = _clean_text(str(item.get("credit_ratio") or ""), 20)
    credit_display = ""
    if credit_raw:
        try:
            float(credit_raw)
            credit_display = f"{credit_raw}\u00d7"
        except ValueError:
            credit_display = ""
    ev_refs = [
        _clean_text(r, 40)
        for r in (item.get("evidence_refs") or [])
        if isinstance(r, str) and _clean_text(r, 40)
    ][:6]
    matched_skill = _clean_text(item.get("matched_skill"), 80) or None
    return {
        "label": label,
        "tier_label": tier_label,
        "status_key": raw_status,
        "status_label": meta["label"],
        "status_group": meta["group"],
        "badge_class": meta["badge_class"],
        "icon": meta["icon"],
        "credit_display": credit_display,
        "matched_skill": matched_skill,
        "note": _neutralize_requirement_note(raw_status, item.get("note") or ""),
        "evidence_refs": ev_refs,
    }


def _humanize_profile_warning(raw_warning) -> Optional[str]:
    if not isinstance(raw_warning, str):
        return None
    code = raw_warning.strip()
    if not code:
        return None
    if code in _PROFILE_WARNING_MESSAGES:
        return _PROFILE_WARNING_MESSAGES[code]
    # Keep unknown warnings readable and neutral without exposing raw snake_case codes.
    cleaned = _clean_text(code.replace("_", " "), 240)
    if not cleaned:
        return None
    return cleaned[0].upper() + cleaned[1:]


def _build_confidence_view(
    assessment: Optional[Mapping],
    data: Mapping,
    extraction_meta: Optional[Mapping],
) -> dict:
    raw_conf = None
    if isinstance(assessment, Mapping):
        raw_conf = assessment.get("assessment_confidence")
    if not raw_conf:
        raw_conf = data.get("assessment_confidence")
    conf_key = str(raw_conf or "").strip().lower()
    if conf_key not in _CONFIDENCE_META:
        conf_meta = {
            "label": "Unavailable",
            "text_class": "text-secondary",
            "border_class": "border-secondary",
            "icon": "bi-info-circle",
            "description": "Evidence confidence diagnostics are not available for this session.",
        }
        conf_key = ""
    else:
        conf_meta = _CONFIDENCE_META[conf_key]

    eq_raw = str((extraction_meta or {}).get("extraction_quality") or "").strip().lower()
    eq_meta = _EXTRACTION_QUALITY_META.get(
        eq_raw,
        {"label": "Unavailable", "text_class": "text-secondary", "icon": "bi-file-earmark"},
    )

    reasons: List[str] = []
    if isinstance(assessment, Mapping) and isinstance(assessment.get("confidence_reasons"), list):
        for r in assessment["confidence_reasons"]:
            text = _present_scorer_text(_clean_text(r, 280))
            if text:
                reasons.append(text)

    summary_text = ""
    if isinstance(assessment, Mapping):
        summary_text = _present_scorer_text(_clean_text(assessment.get("confidence_summary"), 320))

    authenticity_raw = (
        assessment.get("authenticity_status") if isinstance(assessment, Mapping) else None
    )
    authenticity_label = (
        "Resume-reported (not independently authenticated)"
        if not authenticity_raw or authenticity_raw == "resume_reported_unauthenticated"
        else _clean_text(str(authenticity_raw).replace("_", " ").capitalize(), 120)
    )

    return {
        "key": conf_key,
        "label": conf_meta["label"],
        "text_class": conf_meta["text_class"],
        "border_class": conf_meta["border_class"],
        "icon": conf_meta["icon"],
        "description": conf_meta["description"],
        "summary": summary_text,
        "reasons": reasons,
        "extraction_label": eq_meta["label"],
        "extraction_text_class": eq_meta["text_class"],
        "extraction_icon": eq_meta["icon"],
        "authenticity_label": authenticity_label,
    }


def _build_categories_view(
    assessment: Optional[Mapping],
    profile: Optional[Mapping],
    req_missing_by_cat: Dict[str, List[str]],
) -> List[dict]:
    if not isinstance(assessment, Mapping):
        return []
    raw_cats = assessment.get("categories")
    if not isinstance(raw_cats, list):
        return []

    out: List[dict] = []
    for cat in raw_cats:
        if not isinstance(cat, Mapping):
            continue
        key = _clean_text(cat.get("key"), 64)
        label = _clean_text(cat.get("label"), 120) or key.replace("_", " ").title()
        max_points = _safe_nonneg_int(cat.get("max_points"))
        applicable = bool(cat.get("applicable", True))
        awarded = None if not applicable else _safe_nonneg_int(cat.get("awarded_points"))
        pct = 0
        if applicable and max_points > 0 and awarded is not None:
            pct = max(0, min(100, round((awarded / max_points) * 100)))

        explanation = _present_scorer_text(_clean_text(cat.get("explanation"), 420))
        subcriteria_rows = _build_subcriteria_rows(cat.get("subcriteria")) if applicable else []

        ev_refs: List[str] = []
        if applicable and isinstance(cat.get("evidence_refs"), list):
            for r in cat["evidence_refs"]:
                rc = _clean_text(r, 40)
                if rc and rc not in ev_refs:
                    ev_refs.append(rc)

        # Strictly look up verified excerpts only within buckets belonging to this category.
        buckets = _CATEGORY_SOURCE_BUCKETS.get(key, ())
        excerpts_by_ref = _collect_verified_evidence_by_ref(profile, buckets) if (applicable and buckets) else {}
        evidence_items: List[dict] = []
        refs_without_excerpt: List[str] = []
        seen_ev: set = set()
        for ref in ev_refs:
            matched_items = excerpts_by_ref.get(ref) or []
            if not matched_items:
                refs_without_excerpt.append(ref)
                continue
            for item in matched_items[:3]:
                dk = (item["source_ref"], item["excerpt"])
                if dk not in seen_ev:
                    seen_ev.add(dk)
                    evidence_items.append(item)

        missing_items = list(req_missing_by_cat.get(key, []))
        if applicable and key == "projects_experience":
            sc = cat.get("subcriteria") if isinstance(cat.get("subcriteria"), Mapping) else {}
            if str(sc.get("eligible_entries") or "") == "0":
                missing_items.append("No source-matched project, internship, or work excerpts matched this category.")
        elif applicable and key == "impact_achievements":
            sc = cat.get("subcriteria") if isinstance(cat.get("subcriteria"), Mapping) else {}
            if str(sc.get("verified_quantified_metrics") or "") == "0":
                missing_items.append("No source-matched quantified outcome metrics were detected in the submitted excerpts.")

        out.append({
            "key": key,
            "label": label,
            "max_points": max_points,
            "applicable": applicable,
            "awarded_points": awarded,
            "is_zero": applicable and awarded == 0,
            "pct": pct,
            "explanation": explanation,
            "subcriteria_rows": subcriteria_rows,
            "evidence_refs": ev_refs,
            "evidence_items": evidence_items[:12],
            "refs_without_excerpt": refs_without_excerpt,
            "missing_items": missing_items,
            "bar_class": (
                "bg-score-strong" if pct >= 80
                else ("bg-score-good" if pct >= 55 else ("bg-score-moderate" if pct >= 30 else "bg-score-needs-work"))
            ),
        })
    return out


def _build_requirements_view(
    assessment: Optional[Mapping],
) -> Tuple[dict, Dict[str, List[str]]]:
    empty = {
        "has_any": False,
        "jd_mode": False,
        "heading": "Target Role Alignment",
        "demonstrated": [],
        "partial": [],
        "listed": [],
        "not_demonstrated": [],
        "transferable_notes": [],
        "unsupported_jd_dimensions": [],
    }
    if not isinstance(assessment, Mapping):
        return empty, {}

    jd_mode = bool(
        assessment.get("jd_provided")
        or assessment.get("assessment_mode") == "job_description_match"
    )
    groups: Dict[str, List[dict]] = {
        "demonstrated": [],
        "partial": [],
        "listed": [],
        "not_demonstrated": [],
    }
    missing_by_cat: Dict[str, List[str]] = {
        "technical_skills": [],
        "role_competencies": [],
    }

    for source_key in ("matched_requirements", "unsupported_requirements"):
        raw_list = assessment.get(source_key)
        if not isinstance(raw_list, list):
            continue
        for raw_item in raw_list:
            formatted = _format_requirement_item(raw_item)
            if formatted is None:
                continue
            groups[formatted["status_group"]].append(formatted)
            if formatted["status_group"] == "not_demonstrated":
                raw_note = str(raw_item.get("note") or "").lower()
                if "competency" in raw_note:
                    missing_by_cat["role_competencies"].append(
                        f"{formatted['label']} — Not demonstrated in the submitted resume evidence."
                    )
                else:
                    missing_by_cat["technical_skills"].append(
                        f"{formatted['label']} — Not demonstrated in the submitted resume evidence."
                    )

    transferable_notes = [
        _clean_text(n, 260)
        for n in (assessment.get("transferable_competencies") or [])
        if isinstance(n, str) and _clean_text(n, 260)
    ]
    unsupported_dims = [
        _clean_text(d, 260)
        for d in (assessment.get("unsupported_jd_dimensions") or [])
        if isinstance(d, str) and _clean_text(d, 260)
    ]
    has_any = any(groups.values()) or bool(unsupported_dims) or bool(transferable_notes)

    return {
        "has_any": has_any,
        "jd_mode": jd_mode,
        "heading": "Job Description Alignment" if jd_mode else "Target Role Alignment",
        "demonstrated": groups["demonstrated"],
        "partial": groups["partial"],
        "listed": groups["listed"],
        "not_demonstrated": groups["not_demonstrated"],
        "transferable_notes": transferable_notes,
        "unsupported_jd_dimensions": unsupported_dims,
    }, missing_by_cat


def _build_verification_view(
    assessment: Optional[Mapping],
    data: Mapping,
    extraction_meta: Optional[Mapping],
) -> dict:
    rej_count = _safe_nonneg_int(data.get("rejected_claims_count"))
    if rej_count == 0 and isinstance(assessment, Mapping):
        rej_count = _safe_nonneg_int(assessment.get("rejected_claims_count"))

    dup_count = _safe_nonneg_int(assessment.get("duplicate_entries_removed")) if isinstance(assessment, Mapping) else 0

    warnings: List[str] = []
    seen_w: set = set()
    for raw_w in (data.get("profile_warnings") or []):
        msg = _humanize_profile_warning(raw_w)
        if msg and msg not in seen_w:
            seen_w.add(msg)
            warnings.append(msg)

    extraction_notes: List[str] = []
    if isinstance(extraction_meta, Mapping):
        if extraction_meta.get("suspected_reading_order_issues") or extraction_meta.get("suspected_multicolumn"):
            extraction_notes.append(
                "Some PDF content may not have been extracted in its original reading order."
            )
        if extraction_meta.get("suspected_encoding_issues"):
            extraction_notes.append(
                "Some characters could not be decoded cleanly from the PDF font encoding."
            )
        if extraction_meta.get("content_omitted"):
            extraction_notes.append(
                "Part of the resume exceeded the single-request input limit and was not evaluated."
            )

    rejected_message = ""
    if rej_count == 1:
        rejected_message = (
            "1 resume claim could not be matched to the extracted source text and was excluded from scoring."
        )
    elif rej_count > 1:
        rejected_message = (
            f"{rej_count} resume claims could not be matched to the extracted source text and were excluded from scoring."
        )

    duplicate_message = ""
    if dup_count == 1:
        duplicate_message = "1 overlapping experience or project entry was consolidated so evidence is counted once."
    elif dup_count > 1:
        duplicate_message = (
            f"{dup_count} overlapping experience or project entries were consolidated so evidence is counted once."
        )

    has_feedback = bool(rej_count > 0 or warnings or dup_count > 0 or extraction_notes)
    return {
        "has_feedback": has_feedback,
        "rejected_claims_count": rej_count,
        "rejected_message": rejected_message,
        "duplicate_entries_removed": dup_count,
        "duplicate_message": duplicate_message,
        "warnings": warnings,
        "extraction_notes": extraction_notes,
    }


def _build_credentials_view(
    assessment: Optional[Mapping],
    profile: Optional[Mapping],
) -> dict:
    disclaimer = _DEFAULT_CREDENTIAL_DISCLAIMER
    if isinstance(assessment, Mapping) and _clean_text(assessment.get("credential_disclaimer"), 300):
        disclaimer = _clean_text(assessment.get("credential_disclaimer"), 300)

    groups: List[dict] = []
    if isinstance(profile, Mapping):
        for bucket_key, heading, is_cert in _CREDENTIAL_BUCKET_LABELS:
            raw_items = profile.get(bucket_key)
            if not isinstance(raw_items, list):
                continue
            verified_entries: List[dict] = []
            for entry in raw_items:
                if not isinstance(entry, Mapping):
                    continue
                ev = entry.get("evidence")
                if not _is_verified_evidence(ev):
                    continue
                desc = _clean_text(entry.get("description"), 260)
                if not desc:
                    continue
                verified_entries.append({
                    "description": desc,
                    "is_certification": is_cert,
                    "evidence": _format_evidence_item(ev),
                })
            if verified_entries:
                groups.append({
                    "key": bucket_key,
                    "label": heading,
                    "is_certification": is_cert,
                    "entries": verified_entries,
                })

    return {
        "has_items": bool(groups),
        "disclaimer": disclaimer,
        "groups": groups,
    }


def build_dashboard_evidence_view(data: Optional[Mapping]) -> dict:
    """
    Constructs a safe, display-ready transparency view model from existing
    `get_full_resume_profile()` output without mutating `data` or recomputing scores.
    """
    safe_data = data if isinstance(data, Mapping) else {}
    raw_assessment = safe_data.get("resume_assessment")
    assessment = raw_assessment if isinstance(raw_assessment, Mapping) else None
    raw_profile = safe_data.get("candidate_profile")
    profile = raw_profile if isinstance(raw_profile, Mapping) else None
    raw_eq = safe_data.get("extraction_quality")
    extraction_meta = raw_eq if isinstance(raw_eq, Mapping) else None

    requirements, missing_by_cat = _build_requirements_view(assessment)
    return {
        "is_deterministic": assessment is not None,
        "confidence": _build_confidence_view(assessment, safe_data, extraction_meta),
        "categories": _build_categories_view(assessment, profile, missing_by_cat),
        "requirements": requirements,
        "verification": _build_verification_view(assessment, safe_data, extraction_meta),
        "credentials": _build_credentials_view(assessment, profile),
    }
