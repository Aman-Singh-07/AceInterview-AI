"""
schemas/interview.py

Explicit Pydantic v2 data contracts and lifecycle completion invariants for the
AceInterview AI interview subsystem (Phase 4B).
"""

import math
import re
from typing import Any, Dict, List, Literal, Optional, Sequence, Tuple
from pydantic import BaseModel, ConfigDict, Field, field_validator

INTERVIEW_SCHEMA_VERSION = "1.0"
INTERVIEW_CONTEXT_VERSION = "1.0"

VALID_INTERVIEW_TYPES = ("HR", "Technical", "Mixed")
VALID_DIFFICULTIES = ("Easy", "Medium", "Hard")
CANONICAL_QUESTION_CATEGORIES = ("HR", "Technical")
MIN_QUESTIONS = 1
MAX_QUESTIONS = 10
DEFAULT_INTERVIEW_PRESET = "standard"

# Centralized interview duration presets (Phase 9C-C Workstream B).
# Durations are explicitly advisory estimates, never hard time limits.
INTERVIEW_PRESETS: Dict[str, Dict[str, Any]] = {
    "quick": {
        "key": "quick",
        "label": "Quick",
        "num_questions": 4,
        "estimated_minutes": 10,
        "duration_label": "Approximately 10 minutes",
        "description": "Focused warm-up covering core concepts for a quick check-in.",
    },
    "standard": {
        "key": "standard",
        "label": "Standard",
        "num_questions": 7,
        "estimated_minutes": 20,
        "duration_label": "Approximately 20 minutes",
        "description": "Balanced practice with room for targeted follow-ups.",
    },
    "comprehensive": {
        "key": "comprehensive",
        "label": "Comprehensive",
        "num_questions": 10,
        "estimated_minutes": 35,
        "duration_label": "Approximately 35 minutes",
        "description": "Thorough mock session exploring breadth, depth, and trade-offs.",
    },
}

InterviewPresetKey = Literal["quick", "standard", "comprehensive"]


def resolve_interview_preset(raw_preset: Any) -> Dict[str, Any]:
    """Validates and returns a copy of a centralized interview preset spec."""
    if not isinstance(raw_preset, str):
        raise ValueError("Preset must be one of: quick, standard, comprehensive.")
    key = raw_preset.strip().lower()
    if key not in INTERVIEW_PRESETS:
        raise ValueError("Invalid interview preset. Choose quick, standard, or comprehensive.")
    return dict(INTERVIEW_PRESETS[key])


def get_interview_preset_choices() -> List[Dict[str, Any]]:
    """Returns ordered preset specs for templates and API clients."""
    return [dict(INTERVIEW_PRESETS[k]) for k in ("quick", "standard", "comprehensive")]
MAX_FOLLOWUPS_PER_QUESTION = 1
MAX_FOLLOWUPS_PER_INTERVIEW = 3
WEAK_DIMENSION_RATING_THRESHOLD = 2
MAX_ROLE_LENGTH = 100
MAX_ANSWER_LENGTH = 10000
MAX_QUESTION_LENGTH = 2000

# Documented Phase 4C deterministic near-duplicate thresholds on normalized content tokens.
NEAR_DUP_JACCARD_THRESHOLD = 0.70
NEAR_DUP_CONTAINMENT_THRESHOLD = 0.85
NEAR_DUP_SHORT_JACCARD_THRESHOLD = 0.80

_QUESTION_STOPWORDS = frozenset({
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "do", "does", "did", "can", "could", "would", "should", "will", "shall",
    "you", "your", "yourself", "we", "our", "me", "my", "in", "on", "at",
    "to", "for", "of", "with", "by", "from", "as", "about", "into", "that",
    "this", "these", "those", "it", "its", "and", "or", "but", "if", "when",
    "where", "why", "how", "what", "which", "who", "tell", "explain",
    "describe", "walk", "through", "please", "give", "example", "using",
    "use", "used", "time", "situation", "experience", "question", "system",
    "approach", "handle", "work", "worked",
})

# Disallow ASCII control characters (NUL, BEL, BS, VT, FF, ESC, etc.) while
# preserving tabs, newlines, carriage returns, Unicode, code, and punctuation.
_DISALLOWED_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

InterviewType = Literal["HR", "Technical", "Mixed"]
InterviewDifficulty = Literal["Easy", "Medium", "Hard"]
InterviewQuestionCategory = Literal["HR", "Technical"]
InterviewLifecycleStatus = Literal[
    "not_attempted",
    "in_progress",
    "completed",
    "provisional",
    "failed",
    "fallback",
]
InterviewQualityStatus = Literal["valid", "partial", "fallback", "failed"]
InterviewEvaluationStatus = Literal["valid", "partial", "fallback", "not_evaluable"]
InterviewRubricType = Literal["Technical", "HR"]
InterviewContextMode = Literal["role_only", "profile_grounded", "profile_and_jd"]
InterviewFactProvenance = Literal["resume_extracted", "user_corrected"]
InterviewStudyKind = Literal["demonstrated_gap", "not_demonstrated", "additional_practice"]
InterviewStudySource = Literal["ai_evaluation", "deterministic_fallback"]
InterviewStudyStatus = Literal[
    "available",
    "deterministic_fallback",
    "not_needed",
    "unavailable",
    "ai_not_configured",
]


def validate_no_disallowed_control_chars(value: str, field_name: str = "input") -> str:
    """Rejects unexpected ASCII control characters without mutating legitimate content."""
    if _DISALLOWED_CONTROL_CHAR_RE.search(value):
        raise ValueError(f"{field_name} contains unsupported control characters.")
    return value


def _reject_bool_int(value: Any) -> Any:
    if isinstance(value, bool):
        raise ValueError("Boolean value is not valid for an integer field.")
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            raise ValueError("Integer value cannot be empty.")
        return int(stripped)
    if isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            raise ValueError("Value must be an integer.")
        return int(value)
    return value


class InterviewConfig(BaseModel):
    """Validated configuration matching the existing interview setup options."""

    model_config = ConfigDict(extra="ignore")

    interview_type: InterviewType
    difficulty: InterviewDifficulty
    num_questions: int = Field(..., ge=MIN_QUESTIONS, le=MAX_QUESTIONS)
    interview_role: str = Field(..., min_length=1, max_length=MAX_ROLE_LENGTH)
    target_role: Optional[str] = Field(default=None, max_length=MAX_ROLE_LENGTH)
    skills_summary: str = Field(
        default="Not identified from resume analysis",
        max_length=4000,
    )
    missing_skills_summary: str = Field(
        default="Not yet identified",
        max_length=4000,
    )

    @field_validator("num_questions", mode="before")
    @classmethod
    def _validate_num_questions(cls, value: Any) -> Any:
        return _reject_bool_int(value)

    @field_validator("interview_role", mode="before")
    @classmethod
    def _validate_role(cls, value: Any) -> str:
        if not isinstance(value, str):
            raise ValueError("Invalid target role.")
        cleaned = value.strip()
        if not cleaned or len(cleaned) > MAX_ROLE_LENGTH:
            raise ValueError("Invalid target role.")
        return validate_no_disallowed_control_chars(cleaned, "role")

    @field_validator("target_role", mode="before")
    @classmethod
    def _validate_target_role(cls, value: Any) -> Optional[str]:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Invalid target role.")
        cleaned = value.strip()
        if not cleaned:
            return None
        if len(cleaned) > MAX_ROLE_LENGTH:
            raise ValueError("Invalid target role.")
        return validate_no_disallowed_control_chars(cleaned, "target_role")

    @field_validator("skills_summary", "missing_skills_summary", mode="before")
    @classmethod
    def _validate_context_summary(cls, value: Any) -> str:
        if value is None:
            return ""
        if not isinstance(value, str):
            raise ValueError("Context summary must be a string.")
        return value[:4000]


class InterviewQuestionModel(BaseModel):
    """Validated question record preserving the existing generator output shape."""

    model_config = ConfigDict(extra="ignore")

    id: int = Field(..., ge=1)
    category: str = Field(..., min_length=1, max_length=80)
    difficulty: InterviewDifficulty
    question: str = Field(..., min_length=1, max_length=MAX_QUESTION_LENGTH)
    is_fallback: bool = False
    is_partial: bool = False
    evidence_refs: List[str] = Field(default_factory=list, max_length=10)

    @field_validator("id", mode="before")
    @classmethod
    def _validate_id(cls, value: Any) -> Any:
        return _reject_bool_int(value)

    @field_validator("category", "question", mode="before")
    @classmethod
    def _validate_non_empty_str(cls, value: Any, info) -> str:
        if not isinstance(value, str):
            raise ValueError(f"{info.field_name} must be a string.")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError(f"{info.field_name} must not be empty.")
        return validate_no_disallowed_control_chars(cleaned, info.field_name)


class CandidateAnswerInput(BaseModel):
    """
    Validated candidate answer submitted before evaluation.
    Preserves exact content and intentionally imposes NO 5-character minimum.
    """

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=False)

    answer: str = Field(..., max_length=MAX_ANSWER_LENGTH)
    question_index: Optional[int] = Field(default=None, ge=0)
    owner_token: Optional[str] = Field(default=None, max_length=128)

    @field_validator("answer", mode="before")
    @classmethod
    def _validate_answer(cls, value: Any) -> str:
        if not isinstance(value, str):
            raise ValueError("Answer must be a string.")
        if len(value) > MAX_ANSWER_LENGTH:
            raise ValueError(f"Answer exceeds maximum length of {MAX_ANSWER_LENGTH} characters.")
        if not value.strip():
            raise ValueError("Answer cannot be empty or whitespace only.")
        return validate_no_disallowed_control_chars(value, "answer")

    @field_validator("question_index", mode="before")
    @classmethod
    def _validate_question_index(cls, value: Any) -> Any:
        if value is None:
            return None
        return _reject_bool_int(value)


class InterviewRubricDimension(BaseModel):
    """Canonical rubric dimension definition."""

    model_config = ConfigDict(extra="ignore")

    key: str = Field(..., min_length=1, max_length=64)
    label: str = Field(..., min_length=1, max_length=100)
    weight: int = Field(..., ge=1, le=100)
    description: str = Field(default="", max_length=300)


class InterviewDimensionEvaluation(BaseModel):
    """Validated per-dimension evaluation result produced under a rubric."""

    model_config = ConfigDict(extra="ignore")

    key: str = Field(..., min_length=1, max_length=64)
    label: str = Field(..., min_length=1, max_length=100)
    weight: int = Field(..., ge=1, le=100)
    applicable: bool = True
    rating: Optional[int] = Field(default=None, ge=0, le=4)
    rationale: str = Field(..., min_length=1, max_length=400)
    non_applicable_reason: Optional[str] = Field(default=None, max_length=300)
    supporting_excerpt: Optional[str] = Field(default=None, max_length=300)

    @field_validator("rating", mode="before")
    @classmethod
    def _validate_rating(cls, value: Any) -> Optional[int]:
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("Dimension rating must be an integer between 0 and 4 or null.")
        if not (0 <= value <= 4):
            raise ValueError("Dimension rating must be between 0 and 4.")
        return value


class InterviewRubricEvaluation(BaseModel):
    """Complete Python-verified rubric scoring record for a single interview answer."""

    model_config = ConfigDict(extra="ignore")

    rubric_type: InterviewRubricType
    rubric_version: str
    dimensions: List[InterviewDimensionEvaluation] = Field(default_factory=list)
    total_weight: int = Field(default=100, ge=1, le=100)
    applicable_weight_total: int = Field(default=100, ge=0, le=100)
    applicable_coverage_pct: int = Field(default=100, ge=0, le=100)
    exact_score_decimal: Optional[str] = None
    computed_score: Optional[float] = Field(default=None, ge=0.0, le=10.0)


class InterviewStudyTopic(BaseModel):
    """Evidence-grounded per-question study recommendation (Phase 9C-C Workstream C)."""

    model_config = ConfigDict(extra="ignore")

    topic: str = Field(..., min_length=1, max_length=120)
    reason: str = Field(..., min_length=1, max_length=240)
    kind: InterviewStudyKind
    source: InterviewStudySource = "ai_evaluation"


class InterviewEvaluationData(BaseModel):
    """Validated evaluation feedback contract preserving genuine 0.0 scores and rubric breakdown."""

    model_config = ConfigDict(extra="ignore")

    score: float = Field(..., ge=0.0, le=10.0)
    strengths: List[str] = Field(..., min_length=1)
    weaknesses: List[str] = Field(..., min_length=1)
    improved_answer: str = Field(..., min_length=1)
    interview_tip: str = Field(..., min_length=1)
    is_fallback: bool = False
    is_partial: bool = False
    score_is_fallback: bool = False
    quality: InterviewQualityStatus = "valid"
    missing_fields: List[str] = Field(default_factory=list)
    rubric_type: Optional[InterviewRubricType] = None
    rubric_version: Optional[str] = None
    dimensions: List[InterviewDimensionEvaluation] = Field(default_factory=list)
    total_weight: Optional[int] = Field(default=None, ge=1, le=100)
    applicable_weight_total: Optional[int] = Field(default=None, ge=0, le=100)
    exact_score_decimal: Optional[str] = None
    evaluation_status: InterviewEvaluationStatus = "valid"
    not_evaluable_reason: Optional[str] = None
    model_score_ignored: bool = False
    rejected_excerpts_count: int = Field(default=0, ge=0)
    uncertainty_note: Optional[str] = None
    study_next: List[InterviewStudyTopic] = Field(default_factory=list, max_length=3)
    study_next_status: InterviewStudyStatus = "unavailable"

    @field_validator("score", mode="before")
    @classmethod
    def _validate_score(cls, value: Any) -> float:
        if isinstance(value, bool) or value is None:
            raise ValueError("Score must be a finite number between 0 and 10.")
        try:
            num = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("Score must be numeric.") from exc
        if not math.isfinite(num) or num < 0.0 or num > 10.0:
            raise ValueError("Score must be finite and between 0 and 10.")
        return round(num, 2)

    @field_validator("strengths", "weaknesses", mode="before")
    @classmethod
    def _validate_string_list(cls, value: Any) -> List[str]:
        if not isinstance(value, list):
            raise ValueError("Feedback list must be a list of non-empty strings.")
        cleaned = [str(item).strip() for item in value if isinstance(item, str) and item.strip()]
        if not cleaned:
            raise ValueError("Feedback list must contain at least one non-empty string.")
        return cleaned

    @field_validator("improved_answer", "interview_tip", mode="before")
    @classmethod
    def _validate_feedback_str(cls, value: Any) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Feedback text must be a non-empty string.")
        return value.strip()


class InterviewEvaluationEnvelope(BaseModel):
    """Typed envelope matching evaluate_answer() return payloads."""

    model_config = ConfigDict(extra="ignore")

    status: Literal["success", "error"]
    data: InterviewEvaluationData
    message: Optional[str] = None
    is_fallback: bool = False
    is_partial: bool = False
    score_is_fallback: bool = False
    quality: InterviewQualityStatus = "valid"
    missing_fields: List[str] = Field(default_factory=list)


class InterviewResultEntry(BaseModel):
    """Authoritative per-question result stored in session['interview_results']."""

    model_config = ConfigDict(extra="ignore")

    question_index: int = Field(..., ge=0)
    question: str = Field(..., min_length=1, max_length=MAX_QUESTION_LENGTH)
    answer: str = Field(..., max_length=MAX_ANSWER_LENGTH)
    feedback: InterviewEvaluationData
    is_fallback: bool = False
    is_partial: bool = False
    score_is_fallback: bool = False
    evaluation_failed: bool = False
    retry_count: int = Field(default=0, ge=0)

    @field_validator("question_index", "retry_count", mode="before")
    @classmethod
    def _validate_ints(cls, value: Any) -> Any:
        return _reject_bool_int(value)


class InterviewContextSkill(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(..., min_length=1, max_length=80)
    usage: Literal["demonstrated", "listed"]
    source_ref: str = Field(..., min_length=2, max_length=24)
    provenance: InterviewFactProvenance = "resume_extracted"


class InterviewContextProject(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str = Field(..., min_length=1, max_length=140)
    summary: str = Field(default="", max_length=180)
    technologies: List[str] = Field(default_factory=list, max_length=12)
    evidence_refs: List[str] = Field(default_factory=list, max_length=6)
    provenance: InterviewFactProvenance = "resume_extracted"


class InterviewContextExperience(BaseModel):
    model_config = ConfigDict(extra="ignore")

    kind: Literal["internship", "professional_experience"]
    title: str = Field(..., min_length=1, max_length=140)
    organization: str = Field(default="", max_length=140)
    duration_hint: str = Field(default="", max_length=80)
    summary: str = Field(default="", max_length=180)
    technologies: List[str] = Field(default_factory=list, max_length=12)
    evidence_refs: List[str] = Field(default_factory=list, max_length=6)
    provenance: InterviewFactProvenance = "resume_extracted"


class InterviewContextCompetency(BaseModel):
    model_config = ConfigDict(extra="ignore")

    competency: str = Field(..., min_length=1, max_length=80)
    source_ref: str = Field(..., min_length=2, max_length=24)


class InterviewContextRequirement(BaseModel):
    model_config = ConfigDict(extra="ignore")

    label: str = Field(..., min_length=1, max_length=120)
    tier: Literal["core", "preferred", "required"] = "core"
    status: Literal[
        "demonstrated",
        "listed",
        "transferable",
        "inferred",
        "not_demonstrated",
        "negated",
    ] = "not_demonstrated"
    evidence_refs: List[str] = Field(default_factory=list, max_length=6)


class InterviewContextJDAlignment(BaseModel):
    model_config = ConfigDict(extra="ignore")

    jd_provided: bool = False
    core_requirements: List[InterviewContextRequirement] = Field(default_factory=list)
    preferred_requirements: List[InterviewContextRequirement] = Field(default_factory=list)
    demonstrated_requirements: List[InterviewContextRequirement] = Field(default_factory=list)
    partially_demonstrated_requirements: List[InterviewContextRequirement] = Field(default_factory=list)
    listed_not_demonstrated_requirements: List[InterviewContextRequirement] = Field(default_factory=list)
    not_demonstrated_requirements: List[InterviewContextRequirement] = Field(default_factory=list)
    unsupported_jd_dimensions: List[str] = Field(default_factory=list)


class InterviewContextSnapshot(BaseModel):
    """Compact non-PII summary persisted in InterviewSessionMetadata."""

    model_config = ConfigDict(extra="ignore")

    context_version: str = INTERVIEW_CONTEXT_VERSION
    context_mode: InterviewContextMode = "role_only"
    personalization_available: bool = False
    jd_context_present: bool = False
    experience_level: str = "unknown"
    target_seniority: str = "unspecified"
    demonstrated_skill_count: int = Field(default=0, ge=0)
    listed_skill_count: int = Field(default=0, ge=0)
    project_count: int = Field(default=0, ge=0)
    experience_count: int = Field(default=0, ge=0)
    competency_count: int = Field(default=0, ge=0)
    jd_gap_count: int = Field(default=0, ge=0)
    user_corrected_count: int = Field(default=0, ge=0)


class InterviewContext(BaseModel):
    """Compact, verified-only Phase 4C interview generation context."""

    model_config = ConfigDict(extra="ignore")

    context_version: str = INTERVIEW_CONTEXT_VERSION
    context_mode: InterviewContextMode = "role_only"
    personalization_available: bool = False
    target_role: str = Field(..., min_length=1, max_length=MAX_ROLE_LENGTH)
    interview_role: str = Field(..., min_length=1, max_length=MAX_ROLE_LENGTH)
    interview_type: InterviewType = "Technical"
    difficulty: InterviewDifficulty = "Medium"
    experience_level: str = "unknown"
    target_seniority: str = "unspecified"

    programming_languages: List[InterviewContextSkill] = Field(default_factory=list)
    frameworks: List[InterviewContextSkill] = Field(default_factory=list)
    databases: List[InterviewContextSkill] = Field(default_factory=list)
    cloud_devops_tools: List[InterviewContextSkill] = Field(default_factory=list)
    testing_technologies: List[InterviewContextSkill] = Field(default_factory=list)
    other_tools: List[InterviewContextSkill] = Field(default_factory=list)

    projects: List[InterviewContextProject] = Field(default_factory=list)
    experiences: List[InterviewContextExperience] = Field(default_factory=list)
    competencies: List[InterviewContextCompetency] = Field(default_factory=list)
    user_corrected_education: List[str] = Field(default_factory=list, max_length=6)
    user_corrected_achievements: List[str] = Field(default_factory=list, max_length=6)
    resume_facts_edited: bool = False
    jd_alignment: InterviewContextJDAlignment = Field(default_factory=InterviewContextJDAlignment)
    allowed_evidence_refs: List[str] = Field(default_factory=list)
    context_truncated: bool = False


class InterviewFollowupRecord(BaseModel):
    """
    Bounded supplementary follow-up question linked strictly to a parent base
    question index. Stored separately from `interview_results` so it can never
    inflate official base counts, overwrite parent scores, or satisfy missing
    base questions in the completion invariant (Phase 4E).
    """

    model_config = ConfigDict(extra="ignore")

    parent_question_index: int = Field(..., ge=0)
    question: str = Field(..., min_length=1, max_length=MAX_QUESTION_LENGTH)
    target_dimension: str = Field(..., min_length=1, max_length=64)
    category: InterviewQuestionCategory
    difficulty: InterviewDifficulty
    generation_status: Literal["valid", "failed", "skipped"] = "valid"
    status: Literal["offered", "answered", "skipped", "failed"] = "offered"
    answer: Optional[str] = Field(default=None, max_length=MAX_ANSWER_LENGTH)
    feedback: Optional[Dict[str, Any]] = None
    is_supplementary: bool = True
    created_at: float


class InterviewSessionMetadata(BaseModel):
    """Compact lifecycle and configuration metadata persisted in Flask session."""

    model_config = ConfigDict(extra="ignore")

    schema_version: str = INTERVIEW_SCHEMA_VERSION
    interview_type: Optional[InterviewType] = None
    difficulty: Optional[InterviewDifficulty] = None
    interview_role: Optional[str] = Field(default=None, max_length=MAX_ROLE_LENGTH)
    configured_num_questions: int = Field(default=0, ge=0, le=MAX_QUESTIONS)
    requested_num_questions: Optional[int] = Field(default=None, ge=0, le=MAX_QUESTIONS)
    preset: Optional[InterviewPresetKey] = None
    estimated_minutes: Optional[int] = Field(default=None, ge=1, le=180)
    valid_ai_question_count: Optional[int] = Field(default=None, ge=0, le=MAX_QUESTIONS)
    fallback_question_count: Optional[int] = Field(default=None, ge=0, le=MAX_QUESTIONS)
    rejected_question_count: int = Field(default=0, ge=0)
    started_at: Optional[float] = None
    completed_at: Optional[float] = None
    generation_status: InterviewQualityStatus = "valid"
    questions_is_partial: bool = False
    questions_is_fallback: bool = False
    eligible_for_official_score: Optional[bool] = None
    lifecycle_status: InterviewLifecycleStatus = "not_attempted"
    context_version: Optional[str] = None
    context_snapshot: Optional[Dict[str, Any]] = None
    legacy_session: bool = False


def allocate_question_categories(interview_type: str, num_questions: int) -> List[InterviewQuestionCategory]:
    """
    Deterministic category distribution matching canonical categories (`HR`, `Technical`).

    - HR -> all `"HR"`
    - Technical -> all `"Technical"`
    - Mixed -> alternating starting with `"Technical"` (`technical = (n + 1) // 2`, `hr = n // 2`)
    """
    count = max(0, int(num_questions))
    if interview_type == "HR":
        return ["HR"] * count
    if interview_type == "Technical":
        return ["Technical"] * count
    return ["Technical" if idx % 2 == 0 else "HR" for idx in range(count)]


def normalize_question_text(text: str) -> str:
    """Lowercases, strips punctuation, and collapses whitespace deterministically."""
    if not isinstance(text, str):
        return ""
    cleaned = re.sub(r"[^a-z0-9\s]+", " ", text.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def question_content_tokens(text: str) -> frozenset:
    """Extracts meaningful tokens for deterministic near-duplicate comparison."""
    norm = normalize_question_text(text)
    if not norm:
        return frozenset()
    return frozenset(tok for tok in norm.split() if len(tok) > 1 and tok not in _QUESTION_STOPWORDS)


def is_duplicate_or_near_duplicate(candidate_text: str, existing_texts: Sequence[str]) -> bool:
    """
    Deterministic exact and near-duplicate question detection (zero external APIs).

    Thresholds:
    - Exact normalized text match -> duplicate.
    - Both token sets non-empty:
      - If min(|A|, |B|) >= 3 and Jaccard >= 0.70 -> near-duplicate.
      - If min(|A|, |B|) >= 4 and |A & B| >= 4 and containment >= 0.85 -> near-duplicate.
      - If |A & B| >= 2 and Jaccard >= 0.80 -> near-duplicate.
    """
    cand_norm = normalize_question_text(candidate_text)
    if not cand_norm:
        return True
    cand_tokens = question_content_tokens(candidate_text)

    for prev in existing_texts:
        prev_norm = normalize_question_text(prev)
        if not prev_norm:
            continue
        if cand_norm == prev_norm:
            return True
        if not cand_tokens:
            continue
        prev_tokens = question_content_tokens(prev)
        if not prev_tokens:
            continue
        overlap = len(cand_tokens & prev_tokens)
        if overlap == 0:
            continue
        union = len(cand_tokens | prev_tokens)
        min_len = min(len(cand_tokens), len(prev_tokens))
        jaccard = overlap / union
        containment = overlap / min_len
        if min_len >= 3 and jaccard >= NEAR_DUP_JACCARD_THRESHOLD:
            return True
        if min_len >= 4 and overlap >= 4 and containment >= NEAR_DUP_CONTAINMENT_THRESHOLD:
            return True
        if overlap >= 2 and jaccard >= NEAR_DUP_SHORT_JACCARD_THRESHOLD:
            return True
    return False


def extract_entry_question_index(entry: Any, fallback_pos: int) -> Optional[int]:
    """
    Resolves a result entry's authoritative question index.
    Legacy entries without an explicit `question_index` map to their positional index.
    """
    if isinstance(entry, dict) and "question_index" in entry and entry["question_index"] is not None:
        raw_idx = entry["question_index"]
        if isinstance(raw_idx, bool) or not isinstance(raw_idx, int):
            return None
        return raw_idx
    return fallback_pos


def _extract_valid_score(entry: Any) -> Tuple[Optional[float], bool]:
    """Returns (valid_score_or_none, is_partial) for a single interview result entry."""
    if not isinstance(entry, dict):
        return None, False
    feedback = entry.get("feedback")
    if not isinstance(feedback, dict):
        return None, False
    if (
        entry.get("is_fallback")
        or entry.get("score_is_fallback")
        or entry.get("evaluation_failed")
        or feedback.get("is_fallback")
        or feedback.get("score_is_fallback")
        or feedback.get("evaluation_status") == "not_evaluable"
        or "score" not in feedback
        or feedback.get("score") is None
        or isinstance(feedback.get("score"), bool)
    ):
        return None, False
    try:
        val = float(feedback.get("score"))
    except (TypeError, ValueError):
        return None, False
    if not math.isfinite(val) or not (0.0 <= val <= 10.0):
        return None, False
    is_partial = bool(entry.get("is_partial") or feedback.get("is_partial"))
    return val, is_partial


def find_result_position_for_index(results: Sequence[Any], question_index: int) -> Optional[int]:
    """Finds the authoritative list position matching `question_index` (legacy-safe)."""
    for pos, entry in enumerate(results or []):
        resolved = extract_entry_question_index(entry, pos)
        if resolved == question_index:
            return pos
    return None


def check_interview_completion_invariant(
    results: Sequence[Any],
    expected_questions: Optional[Sequence[Any]] = None,
) -> Dict[str, Any]:
    """
    Enforces the Phase 4B interview completion invariant (INT-01):

    An interview may transition to `completed` ONLY when:
    - `expected_count > 0`,
    - every required question index in `0..expected_count-1` is present,
    - no duplicate or out-of-range indexes exist,
    - every authoritative result holds a valid finite score in [0.0, 10.0], and
    - zero unscored/fallback/failed entries remain.

    When `expected_questions` is None (standalone legacy caller without
    `session['interview_questions']`), `expected_count` defaults to `len(results)`.
    """
    res_list = list(results or [])
    if expected_questions is None:
        expected_count = len(res_list)
    elif isinstance(expected_questions, Sequence) and not isinstance(expected_questions, (str, bytes)):
        expected_count = len(expected_questions)
    else:
        expected_count = 0

    seen_counts: Dict[int, int] = {}
    out_of_range_indices: List[int] = []
    unscored_indices: List[int] = []
    valid_scores: List[float] = []
    any_partial = False
    invalid_index_entries = 0

    for pos, entry in enumerate(res_list):
        q_idx = extract_entry_question_index(entry, pos)
        if q_idx is None:
            invalid_index_entries += 1
            continue
        if q_idx < 0 or q_idx >= expected_count:
            out_of_range_indices.append(q_idx)
            continue

        seen_counts[q_idx] = seen_counts.get(q_idx, 0) + 1
        if seen_counts[q_idx] > 1:
            continue

        score_val, is_partial = _extract_valid_score(entry)
        if score_val is None:
            unscored_indices.append(q_idx)
        else:
            valid_scores.append(score_val)
            if is_partial:
                any_partial = True

    duplicate_indices = sorted(idx for idx, count in seen_counts.items() if count > 1)
    missing_indices = [idx for idx in range(expected_count) if idx not in seen_counts]
    unscored_sorted = sorted(set(unscored_indices))
    out_of_range_sorted = sorted(set(out_of_range_indices))

    has_structural_gap = bool(
        expected_count <= 0
        or missing_indices
        or duplicate_indices
        or out_of_range_sorted
        or invalid_index_entries
    )
    is_fully_complete = (
        not has_structural_gap
        and not unscored_sorted
        and len(valid_scores) == expected_count
    )

    return {
        "expected_count": expected_count,
        "scored_count": len(valid_scores),
        "unscored_count": len(unscored_sorted),
        "valid_scores": valid_scores,
        "any_partial": any_partial,
        "missing_indices": missing_indices,
        "duplicate_indices": duplicate_indices,
        "out_of_range_indices": out_of_range_sorted,
        "invalid_index_entries": invalid_index_entries,
        "unscored_indices": unscored_sorted,
        "has_structural_gap": has_structural_gap,
        "is_fully_complete": is_fully_complete,
    }
