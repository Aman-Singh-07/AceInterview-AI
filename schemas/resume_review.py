"""
schemas/resume_review.py

Session-scoped resume fact review, correction validation, and provenance model
(Phase 9C-C Workstream A).

Design invariants:
- Original extracted `candidate_profile` and deterministic `ats_score` are NEVER
  mutated by user review edits.
- Provenance is ALWAYS assigned server-side (`resume_extracted`, `user_corrected`,
  `ai_inferred`); client payloads cannot submit `provenance` or `verification_status`.
- User corrections are NEVER marked independently verified.
- Contact PII fields (email, phone, street address, IDs) are excluded from the
  review schema via `extra="forbid"`.
"""

from datetime import datetime, timezone
import hashlib
import json
import re
import secrets
from typing import Any, Dict, List, Literal, Mapping, Optional, Tuple
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

REVIEW_SCHEMA_VERSION = "1.0"

PROVENANCE_RESUME_EXTRACTED = "resume_extracted"
PROVENANCE_USER_CORRECTED = "user_corrected"
PROVENANCE_AI_INFERRED = "ai_inferred"

PROVENANCE_LABELS: Dict[str, str] = {
    PROVENANCE_RESUME_EXTRACTED: "Extracted from resume",
    PROVENANCE_USER_CORRECTED: "Edited by you",
    PROVENANCE_AI_INFERRED: "AI assessment",
}

VERIFICATION_STATUS_EXTRACTED_UNVERIFIED = "resume_extracted_unverified"
VERIFICATION_STATUS_USER_UNVERIFIED = "user_corrected_unverified"
VERIFICATION_LABEL_UNVERIFIED = "Not independently verified"

SKILL_BUCKETS: Tuple[str, ...] = (
    "programming_languages",
    "frameworks",
    "databases",
    "cloud_devops_tools",
    "other_tools",
)

SKILL_BUCKET_LABELS: Dict[str, str] = {
    "programming_languages": "Programming Languages",
    "frameworks": "Frameworks & Libraries",
    "databases": "Databases",
    "cloud_devops_tools": "Cloud & DevOps Tools",
    "other_tools": "Other Tools",
}

SECTION_LIMITS: Dict[str, int] = {
    "education": 10,
    "programming_languages": 40,
    "frameworks": 40,
    "databases": 40,
    "cloud_devops_tools": 40,
    "other_tools": 40,
    "projects": 20,
    "professional_experience": 20,
    "internships": 15,
    "certifications": 20,
    "achievements": 20,
    "competitive_programming": 15,
    "leadership": 15,
}

SECTION_LABELS: Dict[str, str] = {
    "education": "Education",
    "programming_languages": "Programming Languages",
    "frameworks": "Frameworks & Libraries",
    "databases": "Databases",
    "cloud_devops_tools": "Cloud & DevOps Tools",
    "other_tools": "Other Tools",
    "projects": "Projects",
    "professional_experience": "Work Experience",
    "internships": "Internships",
    "certifications": "Certifications",
    "achievements": "Achievements",
    "competitive_programming": "Competitive Programming",
    "leadership": "Leadership",
}

_SECTION_ID_PREFIX: Dict[str, str] = {
    "education": "edu",
    "programming_languages": "skill:programming_languages",
    "frameworks": "skill:frameworks",
    "databases": "skill:databases",
    "cloud_devops_tools": "skill:cloud_devops_tools",
    "other_tools": "skill:other_tools",
    "projects": "proj",
    "professional_experience": "exp",
    "internships": "intern",
    "certifications": "cert",
    "achievements": "ach",
    "competitive_programming": "cp",
    "leadership": "lead",
}

MAX_EDITS_PER_REQUEST = 50
MAX_TOTAL_EDITS_STORED = 120
MAX_TECHS_PER_ENTRY = 25

_DISALLOWED_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_USER_FACT_ID_RE = re.compile(r"^user:[a-z_]+:[0-9a-f]{12}$")

ReviewSection = Literal[
    "education",
    "programming_languages",
    "frameworks",
    "databases",
    "cloud_devops_tools",
    "other_tools",
    "projects",
    "professional_experience",
    "internships",
    "certifications",
    "achievements",
    "competitive_programming",
    "leadership",
]


def _clean_plain_text(value: Any, max_len: int, *, required: bool = False, field_name: str = "field") -> str:
    if value is None:
        if required:
            raise ValueError(f"{field_name} is required.")
        return ""
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string.")
    if _DISALLOWED_CONTROL_CHAR_RE.search(value):
        raise ValueError(f"{field_name} contains unsupported control characters.")
    cleaned = re.sub(r"\s+", " ", value).strip()
    if required and not cleaned:
        raise ValueError(f"{field_name} cannot be empty.")
    if len(cleaned) > max_len:
        raise ValueError(f"{field_name} exceeds maximum length of {max_len} characters.")
    return cleaned


def _clean_tech_list(value: Any, max_items: int = MAX_TECHS_PER_ENTRY) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str):
        raw_items = [part.strip() for part in value.split(",")]
    elif isinstance(value, list):
        raw_items = value
    else:
        raise ValueError("technologies must be a list of strings.")
    out: List[str] = []
    seen = set()
    for item in raw_items:
        if not isinstance(item, str):
            raise ValueError("Each technology must be a string.")
        cleaned = _clean_plain_text(item, 60, required=False, field_name="technology")
        if not cleaned:
            continue
        low = cleaned.lower()
        if low in seen:
            continue
        seen.add(low)
        out.append(cleaned)
        if len(out) > max_items:
            raise ValueError(f"technologies cannot exceed {max_items} items.")
    return out


class EducationFactValue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    degree: str
    field: str = ""
    status: Literal["current", "completed", "unknown"] = "unknown"
    graduation_year: Optional[int] = Field(default=None, ge=1950, le=2040)
    gpa_or_score: Optional[str] = None

    @field_validator("degree", mode="before")
    @classmethod
    def _v_degree(cls, v: Any) -> str:
        return _clean_plain_text(v, 120, required=True, field_name="degree")

    @field_validator("field", mode="before")
    @classmethod
    def _v_field(cls, v: Any) -> str:
        return _clean_plain_text(v, 120, required=False, field_name="field")

    @field_validator("graduation_year", mode="before")
    @classmethod
    def _v_grad_year(cls, v: Any) -> Optional[int]:
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        if isinstance(v, bool):
            raise ValueError("graduation_year must be an integer year.")
        try:
            year = int(str(v).strip()) if isinstance(v, str) else int(v)
        except (TypeError, ValueError) as exc:
            raise ValueError("graduation_year must be an integer year.") from exc
        if isinstance(v, float) and not v.is_integer():
            raise ValueError("graduation_year must be an integer year.")
        if not (1950 <= year <= 2040):
            raise ValueError("graduation_year must be between 1950 and 2040.")
        return year

    @field_validator("gpa_or_score", mode="before")
    @classmethod
    def _v_gpa(cls, v: Any) -> Optional[str]:
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        return _clean_plain_text(v, 40, required=False, field_name="gpa_or_score") or None


class SkillFactValue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str

    @field_validator("name", mode="before")
    @classmethod
    def _v_name(cls, v: Any) -> str:
        return _clean_plain_text(v, 80, required=True, field_name="name")


class ProjectFactValue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    technologies: List[str] = Field(default_factory=list)
    summary: str = ""

    @field_validator("title", mode="before")
    @classmethod
    def _v_title(cls, v: Any) -> str:
        return _clean_plain_text(v, 140, required=True, field_name="title")

    @field_validator("technologies", mode="before")
    @classmethod
    def _v_techs(cls, v: Any) -> List[str]:
        return _clean_tech_list(v)

    @field_validator("summary", mode="before")
    @classmethod
    def _v_summary(cls, v: Any) -> str:
        return _clean_plain_text(v, 300, required=False, field_name="summary")


class ExperienceFactValue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    organization: str = ""
    duration_hint: str = ""
    technologies: List[str] = Field(default_factory=list)
    summary: str = ""

    @field_validator("title", mode="before")
    @classmethod
    def _v_title(cls, v: Any) -> str:
        return _clean_plain_text(v, 140, required=True, field_name="title")

    @field_validator("organization", mode="before")
    @classmethod
    def _v_org(cls, v: Any) -> str:
        return _clean_plain_text(v, 140, required=False, field_name="organization")

    @field_validator("duration_hint", mode="before")
    @classmethod
    def _v_dur(cls, v: Any) -> str:
        return _clean_plain_text(v, 80, required=False, field_name="duration_hint")

    @field_validator("technologies", mode="before")
    @classmethod
    def _v_techs(cls, v: Any) -> List[str]:
        return _clean_tech_list(v)

    @field_validator("summary", mode="before")
    @classmethod
    def _v_summary(cls, v: Any) -> str:
        return _clean_plain_text(v, 300, required=False, field_name="summary")


class AchievementFactValue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str

    @field_validator("description", mode="before")
    @classmethod
    def _v_desc(cls, v: Any) -> str:
        return _clean_plain_text(v, 240, required=True, field_name="description")


_SECTION_VALUE_MODELS: Dict[str, type[BaseModel]] = {
    "education": EducationFactValue,
    "programming_languages": SkillFactValue,
    "frameworks": SkillFactValue,
    "databases": SkillFactValue,
    "cloud_devops_tools": SkillFactValue,
    "other_tools": SkillFactValue,
    "projects": ProjectFactValue,
    "professional_experience": ExperienceFactValue,
    "internships": ExperienceFactValue,
    "certifications": AchievementFactValue,
    "achievements": AchievementFactValue,
    "competitive_programming": AchievementFactValue,
    "leadership": AchievementFactValue,
}


class ResumeFactEditRequest(BaseModel):
    """Single user edit request; `extra='forbid'` blocks client-sent provenance/verification flags."""

    model_config = ConfigDict(extra="forbid")

    section: ReviewSection
    op: Literal["edit", "add", "remove"]
    fact_id: Optional[str] = Field(default=None, max_length=64)
    value: Optional[Dict[str, Any]] = None


class ResumeFactReviewSubmission(BaseModel):
    """Top-level payload for POST /api/dashboard/facts/review."""

    model_config = ConfigDict(extra="forbid")

    action: Literal["save", "confirm", "clear_item", "clear_all"] = "save"
    fact_id: Optional[str] = Field(default=None, max_length=64)
    edits: List[ResumeFactEditRequest] = Field(default_factory=list, max_length=MAX_EDITS_PER_REQUEST)


def _extract_value_from_profile_entry(section: str, entry: Mapping[str, Any]) -> Dict[str, Any]:
    if section == "education":
        return {
            "degree": str(entry.get("degree") or "").strip(),
            "field": str(entry.get("field") or "").strip(),
            "status": entry.get("status") if entry.get("status") in ("current", "completed", "unknown") else "unknown",
            "graduation_year": entry.get("graduation_year") if isinstance(entry.get("graduation_year"), int) and not isinstance(entry.get("graduation_year"), bool) else None,
            "gpa_or_score": str(entry.get("gpa_or_score")).strip() if entry.get("gpa_or_score") else None,
        }
    if section in SKILL_BUCKETS:
        return {"name": str(entry.get("name") or "").strip()}
    if section == "projects":
        return {
            "title": str(entry.get("title") or "").strip(),
            "technologies": [str(t).strip() for t in (entry.get("technologies") or []) if isinstance(t, str) and t.strip()][:MAX_TECHS_PER_ENTRY],
            "summary": str(entry.get("summary") or "").strip() if entry.get("summary_verified") else "",
        }
    if section in ("professional_experience", "internships"):
        return {
            "title": str(entry.get("title") or "").strip(),
            "organization": str(entry.get("organization") or "").strip(),
            "duration_hint": str(entry.get("duration_hint") or "").strip(),
            "technologies": [str(t).strip() for t in (entry.get("technologies") or []) if isinstance(t, str) and t.strip()][:MAX_TECHS_PER_ENTRY],
            "summary": str(entry.get("summary") or "").strip() if entry.get("summary_verified") else "",
        }
    return {"description": str(entry.get("description") or "").strip()}


def _source_ref_for_entry(entry: Any) -> Optional[str]:
    if not isinstance(entry, Mapping):
        return None
    ev = entry.get("evidence")
    if isinstance(ev, Mapping) and ev.get("verification_status") == "verified":
        ref = ev.get("source_ref")
        if isinstance(ref, str) and ref.strip():
            return ref.strip().upper()
    return None


def _build_extracted_index(candidate_profile: Optional[Mapping[str, Any]]) -> Dict[str, Tuple[str, Dict[str, Any], Mapping[str, Any]]]:
    """Maps server-assigned `fact_id` -> `(section, normalized_value, raw_entry)`."""
    index: Dict[str, Tuple[str, Dict[str, Any], Mapping[str, Any]]] = {}
    if not isinstance(candidate_profile, Mapping):
        return index
    for section, prefix in _SECTION_ID_PREFIX.items():
        raw_items = candidate_profile.get(section)
        if not isinstance(raw_items, list):
            continue
        for idx, entry in enumerate(raw_items):
            if not isinstance(entry, Mapping):
                continue
            val = _extract_value_from_profile_entry(section, entry)
            # Skip empty entries defensively
            if not any(v for v in val.values() if v not in (None, "", [], "unknown")):
                continue
            fid = f"{prefix}:{idx}"
            index[fid] = (section, val, entry)
    return index


def _validate_section_value(section: str, raw_value: Any) -> Dict[str, Any]:
    if not isinstance(raw_value, dict):
        raise ValueError(f"Value for section '{section}' must be an object.")
    model_cls = _SECTION_VALUE_MODELS[section]
    try:
        validated = model_cls(**raw_value)
    except ValidationError as exc:
        msgs = []
        for err in exc.errors()[:2]:
            loc = ".".join(str(x) for x in err.get("loc") or ())
            msg = str(err.get("msg") or "Invalid value")
            if msg.startswith("Value error, "):
                msg = msg[len("Value error, "):]
            msgs.append(f"{loc}: {msg}" if loc else msg)
        raise ValueError("; ".join(msgs) or f"Invalid fields for '{section}'.") from exc
    return validated.model_dump(mode="json")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def apply_resume_fact_review_submission(
    candidate_profile: Optional[Mapping[str, Any]],
    existing_corrections: Optional[Mapping[str, Any]],
    raw_payload: Any,
) -> Tuple[Optional[Dict[str, Any]], bool, Optional[str]]:
    """
    Validates and merges a user review/correction payload into the current
    session's correction overlay while preserving original extracted values.

    Returns `(updated_corrections_or_none, confirmed_flag, error_message_or_none)`.
    """
    if not isinstance(raw_payload, dict):
        return None, False, "Invalid or missing JSON object."
    try:
        sub = ResumeFactReviewSubmission(**raw_payload)
    except ValidationError as exc:
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(x) for x in first.get("loc") or ())
        msg = str(first.get("msg") or "Invalid review submission.")
        if msg.startswith("Value error, "):
            msg = msg[len("Value error, "):]
        return None, False, (f"{loc}: {msg}" if loc else msg)

    now_iso = _utc_now_iso()
    extracted_index = _build_extracted_index(candidate_profile)
    prior_edits = {}
    if isinstance(existing_corrections, Mapping) and isinstance(existing_corrections.get("edits"), Mapping):
        prior_edits = {k: dict(v) for k, v in existing_corrections["edits"].items() if isinstance(v, Mapping)}

    if sub.action == "clear_all":
        return {"schema_version": REVIEW_SCHEMA_VERSION, "updated_at": now_iso, "edits": {}}, False, None

    if sub.action == "clear_item":
        if not sub.fact_id or not isinstance(sub.fact_id, str):
            return None, False, "Missing fact_id for clear_item."
        prior_edits.pop(sub.fact_id, None)
        return {"schema_version": REVIEW_SCHEMA_VERSION, "updated_at": now_iso, "edits": prior_edits}, False, None

    # Count active items per section before applying new edits to enforce collection bounds.
    def _section_active_count(sec: str, edits_map: Mapping[str, Mapping[str, Any]]) -> int:
        count = 0
        for fid, (e_sec, _, _) in extracted_index.items():
            if e_sec != sec:
                continue
            ov = edits_map.get(fid)
            if ov and ov.get("action") == "remove":
                continue
            count += 1
        for fid, ov in edits_map.items():
            if ov.get("section") == sec and ov.get("action") == "add":
                count += 1
        return count

    updated_edits = dict(prior_edits)
    for edit in sub.edits:
        sec = edit.section
        if edit.op == "add":
            if _section_active_count(sec, updated_edits) >= SECTION_LIMITS[sec]:
                return None, False, f"Maximum limit of {SECTION_LIMITS[sec]} entries reached for {SECTION_LABELS[sec]}."
            if len(updated_edits) >= MAX_TOTAL_EDITS_STORED:
                return None, False, "Maximum number of session edits reached."
            try:
                clean_val = _validate_section_value(sec, edit.value)
            except ValueError as exc:
                return None, False, str(exc)
            new_id = f"user:{sec}:{secrets.token_hex(6)}"
            updated_edits[new_id] = {
                "section": sec,
                "action": "add",
                "original": None,
                "value": clean_val,
                "provenance": PROVENANCE_USER_CORRECTED,
                "verification_status": VERIFICATION_STATUS_USER_UNVERIFIED,
                "edited_at": now_iso,
            }
            continue

        fid = edit.fact_id
        if not fid or not isinstance(fid, str):
            return None, False, f"fact_id is required for '{edit.op}'."

        if fid in extracted_index:
            orig_sec, orig_val, _ = extracted_index[fid]
            if orig_sec != sec:
                return None, False, "fact_id does not match the specified section."
            if edit.op == "remove":
                updated_edits[fid] = {
                    "section": sec,
                    "action": "remove",
                    "original": orig_val,
                    "value": None,
                    "provenance": PROVENANCE_USER_CORRECTED,
                    "verification_status": VERIFICATION_STATUS_USER_UNVERIFIED,
                    "edited_at": now_iso,
                }
            else:
                try:
                    clean_val = _validate_section_value(sec, edit.value)
                except ValueError as exc:
                    return None, False, str(exc)
                if clean_val == orig_val:
                    # Reverting back to the exact extracted value removes the override cleanly.
                    updated_edits.pop(fid, None)
                else:
                    updated_edits[fid] = {
                        "section": sec,
                        "action": "edit",
                        "original": orig_val,
                        "value": clean_val,
                        "provenance": PROVENANCE_USER_CORRECTED,
                        "verification_status": VERIFICATION_STATUS_USER_UNVERIFIED,
                        "edited_at": now_iso,
                    }
            continue

        # Editing or removing a user-added item already stored in this session.
        if _USER_FACT_ID_RE.match(fid) and fid in updated_edits and updated_edits[fid].get("action") == "add":
            if updated_edits[fid].get("section") != sec:
                return None, False, "fact_id does not match the specified section."
            if edit.op == "remove":
                updated_edits.pop(fid, None)
            else:
                try:
                    clean_val = _validate_section_value(sec, edit.value)
                except ValueError as exc:
                    return None, False, str(exc)
                updated_edits[fid] = {
                    "section": sec,
                    "action": "add",
                    "original": None,
                    "value": clean_val,
                    "provenance": PROVENANCE_USER_CORRECTED,
                    "verification_status": VERIFICATION_STATUS_USER_UNVERIFIED,
                    "edited_at": now_iso,
                }
            continue

        return None, False, "Unknown or invalid fact_id."

    confirmed = sub.action == "confirm"
    return {
        "schema_version": REVIEW_SCHEMA_VERSION,
        "updated_at": now_iso,
        "edits": updated_edits,
    }, confirmed, None


def compute_corrections_digest(corrections: Optional[Mapping[str, Any]]) -> str:
    """Short deterministic SHA-256 digest of active user edits for cache invalidation."""
    if not isinstance(corrections, Mapping):
        return ""
    edits = corrections.get("edits")
    if not isinstance(edits, Mapping) or not edits:
        return ""
    canonical = json.dumps(edits, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def build_reviewed_facts_snapshot(
    candidate_profile: Optional[Mapping[str, Any]],
    corrections: Optional[Mapping[str, Any]] = None,
    *,
    ai_inferred: Optional[Mapping[str, Any]] = None,
    reviewed_at: Optional[str] = None,
    confirmed: bool = False,
) -> Dict[str, Any]:
    """
    Produces the unified, provenance-tagged view of extracted + user-corrected
    resume facts without mutating `candidate_profile` or claiming independent
    verification.
    """
    edits_map: Mapping[str, Mapping[str, Any]] = {}
    if isinstance(corrections, Mapping) and isinstance(corrections.get("edits"), Mapping):
        edits_map = corrections["edits"]

    extracted_index = _build_extracted_index(candidate_profile)
    sections_out: Dict[str, List[Dict[str, Any]]] = {sec: [] for sec in SECTION_LIMITS}

    extracted_count = 0
    edited_count = 0
    added_count = 0
    removed_count = 0

    for sec in SECTION_LIMITS:
        prefix = _SECTION_ID_PREFIX[sec]
        # Walk extracted facts in original order.
        idx = 0
        while True:
            fid = f"{prefix}:{idx}"
            if fid not in extracted_index:
                # Check if raw profile had an empty skipped slot before stopping
                raw_list = candidate_profile.get(sec) if isinstance(candidate_profile, Mapping) else None
                if not isinstance(raw_list, list) or idx >= len(raw_list):
                    break
                idx += 1
                continue
            _, orig_val, raw_entry = extracted_index[fid]
            ov = edits_map.get(fid) if isinstance(edits_map.get(fid), Mapping) else None
            src_ref = _source_ref_for_entry(raw_entry)

            if ov and ov.get("action") == "remove":
                removed_count += 1
                sections_out[sec].append({
                    "fact_id": fid,
                    "section": sec,
                    "provenance": PROVENANCE_USER_CORRECTED,
                    "provenance_label": PROVENANCE_LABELS[PROVENANCE_USER_CORRECTED],
                    "verification_status": VERIFICATION_STATUS_USER_UNVERIFIED,
                    "verification_label": VERIFICATION_LABEL_UNVERIFIED,
                    "source_ref": src_ref,
                    "is_edited": True,
                    "is_added": False,
                    "is_removed": True,
                    "original": orig_val,
                    "current": None,
                })
            elif ov and ov.get("action") == "edit" and isinstance(ov.get("value"), Mapping):
                edited_count += 1
                sections_out[sec].append({
                    "fact_id": fid,
                    "section": sec,
                    "provenance": PROVENANCE_USER_CORRECTED,
                    "provenance_label": PROVENANCE_LABELS[PROVENANCE_USER_CORRECTED],
                    "verification_status": VERIFICATION_STATUS_USER_UNVERIFIED,
                    "verification_label": VERIFICATION_LABEL_UNVERIFIED,
                    "source_ref": src_ref,
                    "is_edited": True,
                    "is_added": False,
                    "is_removed": False,
                    "original": orig_val,
                    "current": dict(ov["value"]),
                })
            else:
                extracted_count += 1
                sections_out[sec].append({
                    "fact_id": fid,
                    "section": sec,
                    "provenance": PROVENANCE_RESUME_EXTRACTED,
                    "provenance_label": PROVENANCE_LABELS[PROVENANCE_RESUME_EXTRACTED],
                    "verification_status": VERIFICATION_STATUS_EXTRACTED_UNVERIFIED,
                    "verification_label": VERIFICATION_LABEL_UNVERIFIED,
                    "source_ref": src_ref,
                    "is_edited": False,
                    "is_added": False,
                    "is_removed": False,
                    "original": orig_val,
                    "current": dict(orig_val),
                })
            idx += 1

        # Append user-added items strictly tagged `user_corrected`.
        for fid in sorted(edits_map.keys()):
            ov = edits_map.get(fid)
            if not isinstance(ov, Mapping):
                continue
            if ov.get("section") != sec or ov.get("action") != "add":
                continue
            if not isinstance(ov.get("value"), Mapping):
                continue
            added_count += 1
            sections_out[sec].append({
                "fact_id": fid,
                "section": sec,
                "provenance": PROVENANCE_USER_CORRECTED,
                "provenance_label": PROVENANCE_LABELS[PROVENANCE_USER_CORRECTED],
                "verification_status": VERIFICATION_STATUS_USER_UNVERIFIED,
                "verification_label": VERIFICATION_LABEL_UNVERIFIED,
                "source_ref": None,
                "is_edited": True,
                "is_added": True,
                "is_removed": False,
                "original": None,
                "current": dict(ov["value"]),
            })

    ai_items: List[Dict[str, Any]] = []
    if isinstance(ai_inferred, Mapping):
        for key, label in (
            ("missing_skills", "Unverified / Missing Skills (Assessment)"),
            ("strengths", "Strength Observations (Assessment)"),
            ("recommended_topics", "Recommended Study Topics (Assessment)"),
        ):
            raw_vals = ai_inferred.get(key)
            if not isinstance(raw_vals, list):
                continue
            cleaned = [str(v).strip() for v in raw_vals if isinstance(v, str) and v.strip() and str(v).strip().lower() != "not found"]
            if cleaned:
                ai_items.append({
                    "key": key,
                    "label": label,
                    "values": cleaned[:12],
                    "provenance": PROVENANCE_AI_INFERRED,
                    "provenance_label": PROVENANCE_LABELS[PROVENANCE_AI_INFERRED],
                })

    has_profile = isinstance(candidate_profile, Mapping) and bool(candidate_profile)
    has_corrections = bool(edited_count or added_count or removed_count)
    return {
        "schema_version": REVIEW_SCHEMA_VERSION,
        "has_profile": has_profile,
        "has_any_facts": has_profile or has_corrections,
        "has_corrections": has_corrections,
        "confirmed": bool(confirmed),
        "reviewed_at": reviewed_at,
        "score_recalculated": False,
        "score_notice": (
            "Edits update downstream interview and roadmap preparation context in this temporary session. "
            "They do not recalculate the deterministic ATS score or make facts independently verified."
        ),
        "provenance_legend": [
            {"key": PROVENANCE_RESUME_EXTRACTED, "label": PROVENANCE_LABELS[PROVENANCE_RESUME_EXTRACTED]},
            {"key": PROVENANCE_USER_CORRECTED, "label": PROVENANCE_LABELS[PROVENANCE_USER_CORRECTED]},
            {"key": PROVENANCE_AI_INFERRED, "label": PROVENANCE_LABELS[PROVENANCE_AI_INFERRED]},
            {"key": "unverified", "label": VERIFICATION_LABEL_UNVERIFIED},
        ],
        "counts": {
            "extracted": extracted_count,
            "edited": edited_count,
            "added": added_count,
            "removed": removed_count,
            "total_active": extracted_count + edited_count + added_count,
        },
        "section_labels": dict(SECTION_LABELS),
        "skill_buckets": list(SKILL_BUCKETS),
        "sections": sections_out,
        "ai_inferred": ai_items,
    }


def _format_single_fact_line(section: str, val: Mapping[str, Any]) -> str:
    if section == "education":
        parts = [str(val.get("degree") or "")]
        if val.get("field"):
            parts.append(f"in {val['field']}")
        if val.get("graduation_year"):
            parts.append(f"({val['graduation_year']})")
        if val.get("gpa_or_score"):
            parts.append(f"Score: {val['gpa_or_score']}")
        return " ".join(p for p in parts if p).strip()
    if section in SKILL_BUCKETS:
        return str(val.get("name") or "").strip()
    if section == "projects":
        techs = ", ".join(val.get("technologies") or [])
        base = str(val.get("title") or "").strip()
        if techs:
            base += f" [{techs}]"
        if val.get("summary"):
            base += f": {val['summary']}"
        return base.strip()
    if section in ("professional_experience", "internships"):
        base = str(val.get("title") or "").strip()
        if val.get("organization"):
            base += f" at {val['organization']}"
        if val.get("duration_hint"):
            base += f" ({val['duration_hint']})"
        techs = ", ".join(val.get("technologies") or [])
        if techs:
            base += f" [{techs}]"
        if val.get("summary"):
            base += f": {val['summary']}"
        return base.strip()
    return str(val.get("description") or "").strip()


def format_reviewed_facts_for_prompt(
    candidate_profile: Optional[Mapping[str, Any]],
    corrections: Optional[Mapping[str, Any]] = None,
    *,
    max_chars: int = 2400,
) -> Tuple[str, str]:
    """
    Returns `(resume_extracted_summary, user_corrected_summary)` strictly
    separated by provenance for downstream AI prompts. Callers are responsible
    for PII redaction and XML-boundary escaping.
    """
    snap = build_reviewed_facts_snapshot(candidate_profile, corrections)
    extracted_lines: List[str] = []
    corrected_lines: List[str] = []

    for sec in SECTION_LIMITS:
        label = SECTION_LABELS[sec]
        ext_vals: List[str] = []
        cor_vals: List[str] = []
        for item in snap["sections"].get(sec) or []:
            if item["is_removed"] or not item.get("current"):
                continue
            line = _format_single_fact_line(sec, item["current"])
            if not line:
                continue
            if item["provenance"] == PROVENANCE_USER_CORRECTED:
                tag = "added" if item["is_added"] else "edited"
                cor_vals.append(f"{line} ({tag})")
            else:
                ext_vals.append(line)
        if ext_vals:
            extracted_lines.append(f"{label}: " + "; ".join(ext_vals))
        if cor_vals:
            corrected_lines.append(f"{label}: " + "; ".join(cor_vals))

    ext_text = "\n".join(extracted_lines)
    cor_text = "\n".join(corrected_lines)
    if len(ext_text) > max_chars:
        ext_text = ext_text[: max_chars - 3].rstrip() + "..."
    if len(cor_text) > max_chars:
        cor_text = cor_text[: max_chars - 3].rstrip() + "..."
    return ext_text, cor_text


def get_effective_skill_names(
    candidate_profile: Optional[Mapping[str, Any]],
    corrections: Optional[Mapping[str, Any]] = None,
    fallback_skills: Optional[List[str]] = None,
) -> Tuple[List[str], List[str]]:
    """
    Returns `(extracted_skill_names, user_corrected_skill_names)` without
    treating user edits as extracted resume facts.
    """
    extracted: List[str] = []
    corrected: List[str] = []
    seen_ext = set()
    seen_cor = set()

    if isinstance(candidate_profile, Mapping) and candidate_profile:
        snap = build_reviewed_facts_snapshot(candidate_profile, corrections)
        for bucket in SKILL_BUCKETS:
            for item in snap["sections"].get(bucket) or []:
                if item["is_removed"] or not item.get("current"):
                    continue
                name = str(item["current"].get("name") or "").strip()
                if not name:
                    continue
                low = name.lower()
                if item["provenance"] == PROVENANCE_USER_CORRECTED:
                    if low not in seen_cor:
                        seen_cor.add(low)
                        corrected.append(name)
                else:
                    if low not in seen_ext:
                        seen_ext.add(low)
                        extracted.append(name)
    else:
        for raw in (fallback_skills or []):
            name = str(raw).strip()
            if name and name.lower() != "not found" and name.lower() not in seen_ext:
                seen_ext.add(name.lower())
                extracted.append(name)
        if isinstance(corrections, Mapping) and isinstance(corrections.get("edits"), Mapping):
            for ov in corrections["edits"].values():
                if (
                    isinstance(ov, Mapping)
                    and ov.get("section") in SKILL_BUCKETS
                    and ov.get("action") in ("add", "edit")
                    and isinstance(ov.get("value"), Mapping)
                ):
                    name = str(ov["value"].get("name") or "").strip()
                    if name and name.lower() not in seen_cor:
                        seen_cor.add(name.lower())
                        corrected.append(name)
    return extracted, corrected
