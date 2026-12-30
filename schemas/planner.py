"""
schemas/planner.py

Strict Pydantic v2 contracts for AceInterview AI Phase 6:
Personalized DSA Roadmap & Career Guidance.

Guarantees:
- `extra="forbid"` on every write model so clients can never inject
  `provenance="server_verified"`, scores, test results, or assessment state.
- All profile fields are optional; partial/empty profiles remain valid.
- Explicit provenance labels distinguish user-provided input, session-extracted
  data, self-reported progress, browser-local untrusted practice evidence, and
  genuinely server-verified results.
"""

from datetime import date
import re
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

PLANNER_SCHEMA_VERSION = "1.0"
PLANNER_SESSION_KEY = "planner_state"

CAREER_TRACK_IDS = (
    "software_engineer",
    "backend_engineer",
    "ai_ml_engineer",
    "quantitative_developer",
    "swe_internship",
)

EXPERIENCE_LEVELS = ("unspecified", "beginner", "intermediate", "advanced")
INTENSITY_LEVELS = ("light", "balanced", "focused")
PRIMARY_LANGUAGES = ("unspecified", "javascript", "python", "cpp", "java")
LEARNING_STATUSES = ("not_started", "in_progress", "self_reported_complete", "needs_revision")

PROVENANCE_USER_PROVIDED = "user_provided"
PROVENANCE_SESSION_EXTRACTED = "session_extracted"
PROVENANCE_SELF_REPORTED = "self_reported"
PROVENANCE_BROWSER_LOCAL_UNTRUSTED = "browser_local_untrusted"
PROVENANCE_AI_STATIC_REVIEW = "ai_static_review"
PROVENANCE_AI_EVALUATED = "ai_evaluated"
PROVENANCE_SERVER_VERIFIED = "server_verified"
PROVENANCE_TRACK_DEFAULT = "track_default"

MAX_TERMS = 12
MAX_TERM_LEN = 60
MAX_NOTE_LEN = 200
MAX_CUSTOM_TRACK_SKILLS = 10
MAX_SKILL_TITLE_LEN = 80
MAX_SKILL_REASON_LEN = 240
MAX_PROGRESS_ENTRIES = 80
MAX_ACTION_ENTRIES = 80

ITEM_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{2,63}$")
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")

CareerTrackId = Literal[
    "software_engineer",
    "backend_engineer",
    "ai_ml_engineer",
    "quantitative_developer",
    "swe_internship",
]
ExperienceLevel = Literal["unspecified", "beginner", "intermediate", "advanced"]
IntensityLevel = Literal["light", "balanced", "focused"]
PrimaryLanguage = Literal["unspecified", "javascript", "python", "cpp", "java"]
LearningStatus = Literal["not_started", "in_progress", "self_reported_complete", "needs_revision"]
RecommendationAction = Literal["dismiss", "postpone", "restore"]
RecoveryStrategy = Literal["redistribute_next_week", "keep_light", "restore_postponed"]


def _clean_text(value: str, max_len: int, field_name: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string.")
    if _CTRL_RE.search(value):
        raise ValueError(f"{field_name} contains unsupported control characters.")
    cleaned = " ".join(value.strip().split())
    if not allow_empty and not cleaned:
        raise ValueError(f"{field_name} cannot be empty.")
    if len(cleaned) > max_len:
        raise ValueError(f"{field_name} exceeds maximum length of {max_len} characters.")
    return cleaned


def _clean_term_list(values: Optional[List[str]], field_name: str) -> List[str]:
    if values is None:
        return []
    if not isinstance(values, list):
        raise ValueError(f"{field_name} must be a list of strings.")
    if len(values) > MAX_TERMS:
        raise ValueError(f"{field_name} supports at most {MAX_TERMS} items.")
    seen = set()
    out: List[str] = []
    for raw in values:
        item = _clean_text(raw, MAX_TERM_LEN, field_name)
        key = item.lower()
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


class PreparationProfileInput(BaseModel):
    """All fields optional so users can start with incomplete information."""

    model_config = ConfigDict(extra="forbid")

    target_track: Optional[CareerTrackId] = None
    primary_language: Optional[PrimaryLanguage] = None
    experience_level: Optional[ExperienceLevel] = None
    strengths: Optional[List[str]] = None
    weak_topics: Optional[List[str]] = None
    weekly_hours: Optional[int] = Field(default=None, ge=1, le=40)
    intensity: Optional[IntensityLevel] = None
    target_date: Optional[str] = None

    @field_validator("strengths")
    @classmethod
    def _validate_strengths(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        return None if v is None else _clean_term_list(v, "strengths")

    @field_validator("weak_topics")
    @classmethod
    def _validate_weak_topics(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        return None if v is None else _clean_term_list(v, "weak_topics")

    @field_validator("target_date")
    @classmethod
    def _validate_target_date(cls, v: Optional[str]) -> Optional[str]:
        if v is None or v == "":
            return None
        if not isinstance(v, str):
            raise ValueError("target_date must be an ISO YYYY-MM-DD string.")
        cleaned = v.strip()
        if not cleaned:
            return None
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", cleaned):
            raise ValueError("target_date must use YYYY-MM-DD format.")
        date.fromisoformat(cleaned)
        return cleaned


class RoadmapProgressUpdate(BaseModel):
    """
    Manual user-reported status change. Server ALWAYS assigns
    provenance='self_reported'; clients cannot supply provenance or scores.
    """

    model_config = ConfigDict(extra="forbid")

    item_id: str
    status: LearningStatus
    note: Optional[str] = None

    @field_validator("item_id")
    @classmethod
    def _validate_item_id(cls, v: str) -> str:
        if not isinstance(v, str) or not ITEM_ID_RE.fullmatch(v):
            raise ValueError("Invalid roadmap item_id format.")
        return v

    @field_validator("note")
    @classmethod
    def _validate_note(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = _clean_text(v, MAX_NOTE_LEN, "note", allow_empty=True)
        return cleaned or None


class RecommendationActionInput(BaseModel):
    """Dismiss, postpone, or restore a recommendation item."""

    model_config = ConfigDict(extra="forbid")

    item_id: str
    action: RecommendationAction
    reason: Optional[str] = None

    @field_validator("item_id")
    @classmethod
    def _validate_item_id(cls, v: str) -> str:
        if not isinstance(v, str) or not ITEM_ID_RE.fullmatch(v):
            raise ValueError("Invalid recommendation item_id format.")
        return v

    @field_validator("reason")
    @classmethod
    def _validate_reason(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = _clean_text(v, MAX_NOTE_LEN, "reason", allow_empty=True)
        return cleaned or None


class CustomTrackSkillInput(BaseModel):
    """Add/remove custom skills or hide/restore default skills inside a career track."""

    model_config = ConfigDict(extra="forbid")

    track_id: CareerTrackId
    action: Literal["add", "remove", "hide_default", "restore_default", "reset_track"]
    skill_id: Optional[str] = None
    title: Optional[str] = None
    why_it_matters: Optional[str] = None
    estimated_hours: Optional[int] = Field(default=None, ge=1, le=40)

    @field_validator("skill_id")
    @classmethod
    def _validate_skill_id(cls, v: Optional[str]) -> Optional[str]:
        if v is None or v == "":
            return None
        if not ITEM_ID_RE.fullmatch(v):
            raise ValueError("Invalid skill_id format.")
        return v

    @field_validator("title")
    @classmethod
    def _validate_title(cls, v: Optional[str]) -> Optional[str]:
        return None if v is None else _clean_text(v, MAX_SKILL_TITLE_LEN, "title")

    @field_validator("why_it_matters")
    @classmethod
    def _validate_why(cls, v: Optional[str]) -> Optional[str]:
        return None if v is None else _clean_text(v, MAX_SKILL_REASON_LEN, "why_it_matters")


class PlanRegenerateInput(BaseModel):
    """Regenerate weekly study plan with an explicit missed-task recovery choice."""

    model_config = ConfigDict(extra="forbid")

    strategy: RecoveryStrategy = "redistribute_next_week"
    weekly_hours: Optional[int] = Field(default=None, ge=1, le=40)
    intensity: Optional[IntensityLevel] = None
    target_date: Optional[str] = None

    @field_validator("target_date")
    @classmethod
    def _validate_target_date(cls, v: Optional[str]) -> Optional[str]:
        if v is None or v == "":
            return None
        cleaned = v.strip()
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", cleaned):
            raise ValueError("target_date must use YYYY-MM-DD format.")
        date.fromisoformat(cleaned)
        return cleaned


class PlannerResetInput(BaseModel):
    """Reset preferences, progress, custom track edits, or all planner data."""

    model_config = ConfigDict(extra="forbid")

    scope: Literal["all", "profile", "progress", "tracks"] = "all"


class StoredPlannerState(BaseModel):
    """Bounded, versioned server-session planner record (no resume/score duplicates)."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = PLANNER_SCHEMA_VERSION
    profile: Dict[str, object] = Field(default_factory=dict)
    progress: Dict[str, Dict[str, object]] = Field(default_factory=dict)
    recommendation_actions: Dict[str, Dict[str, object]] = Field(default_factory=dict)
    custom_track_skills: Dict[str, List[Dict[str, object]]] = Field(default_factory=dict)
    hidden_default_skills: Dict[str, List[str]] = Field(default_factory=dict)
    last_recovery_strategy: RecoveryStrategy = "redistribute_next_week"
    updated_at: Optional[str] = None
