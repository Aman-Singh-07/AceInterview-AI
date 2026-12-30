"""
schemas/coding.py

Strict Pydantic v2 runtime contracts for AceInterview AI coding assessments
(Phase 5B).

Covers:
- CodingProblem: existing 8 problem fields + provenance/lifecycle metadata
  (no fabricated test cases or execution claims).
- CodingSubmission: code length (<= 10,000), non-empty, supported language key,
  control-character rejection, ignores client-forged fields.
- CodeReviewData: strict integer-only validation across all 5 static-review axes
  (no float truncation, no numeric strings, no booleans, no negatives, no
  above-limit values) with server-recomputed `total_score`.
- CodingSessionMetadata: persists problem provenance across generate -> submit
  -> result -> workflow gating.

Zero code execution, compilation, or test-case evaluation lives in this module.
"""

import re
import secrets
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CODING_SCHEMA_VERSION = "1.0"
MAX_CODE_LENGTH = 10000
MAX_ROLE_LENGTH = 100
MAX_TITLE_LENGTH = 200
MAX_PROBLEM_LENGTH = 6000
MAX_FEEDBACK_STR_LENGTH = 2000

SUPPORTED_LANGUAGES: Dict[str, str] = {
    "python": "Python",
    "java": "Java",
    "cpp": "C++",
    "javascript": "JavaScript",
}

VALID_DIFFICULTIES = ("Easy", "Medium", "Hard")

AXIS_LIMITS: Dict[str, int] = {
    "syntax_score": 20,
    "logic_score": 40,
    "readability_score": 15,
    "complexity_score": 15,
    "edge_cases_score": 10,
}

CodingDifficulty = Literal["Easy", "Medium", "Hard"]
CodingLanguageKey = Literal["python", "java", "cpp", "javascript"]
CodingProvenance = Literal["ai_generated", "ai_partial", "fallback", "curated_verified"]
CodingEvaluationStatus = Literal["valid", "partial", "fallback", "not_evaluable"]
CodingQualityStatus = Literal["valid", "partial", "fallback", "failed"]

# Disallow ASCII control characters (NUL, BEL, BS, VT, FF, ESC, etc.) while
# preserving tabs, newlines, carriage returns, Unicode, code, and punctuation.
_DISALLOWED_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def validate_no_disallowed_control_chars(value: str, field_name: str = "input") -> str:
    """Rejects unexpected ASCII control characters without mutating legitimate code/text."""
    if _DISALLOWED_CONTROL_CHAR_RE.search(value):
        raise ValueError(f"{field_name} contains unsupported control characters.")
    return value


def generate_problem_id() -> str:
    """Generates an opaque unique identifier for one coding problem attempt."""
    return f"prob_{secrets.token_hex(8)}"


def validate_strict_axis_int(value: Any, axis_name: str, max_value: int) -> int:
    """
    Accepts ONLY a genuine Python `int` (rejects `bool`, `float`, `str`, `None`,
    negatives, and values exceeding `max_value`). Never truncates or coerces.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{axis_name} must be an integer between 0 and {max_value}.")
    if value < 0 or value > max_value:
        raise ValueError(f"{axis_name} must be between 0 and {max_value}.")
    return value


class CodingGenerateInput(BaseModel):
    """Validated input for POST /api/coding/generate."""

    model_config = ConfigDict(extra="ignore")

    role: Optional[str] = Field(default=None, max_length=MAX_ROLE_LENGTH)
    difficulty: CodingDifficulty = "Medium"

    @field_validator("role", mode="before")
    @classmethod
    def _validate_role(cls, value: Any) -> Optional[str]:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Invalid target role.")
        cleaned = value.strip()
        if len(cleaned) > MAX_ROLE_LENGTH:
            raise ValueError("Invalid target role.")
        if not cleaned:
            return None
        return validate_no_disallowed_control_chars(cleaned, "role")

    @field_validator("difficulty", mode="before")
    @classmethod
    def _validate_difficulty(cls, value: Any) -> str:
        if not isinstance(value, str) or value not in VALID_DIFFICULTIES:
            raise ValueError("Invalid difficulty. Must be Easy, Medium, or Hard.")
        return value


class CodingSubmission(BaseModel):
    """Validated input for POST /api/coding/submit (ignores forged extra fields)."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=False)

    code: str = Field(..., max_length=MAX_CODE_LENGTH)
    language: CodingLanguageKey = "python"

    @field_validator("code", mode="before")
    @classmethod
    def _validate_code(cls, value: Any) -> str:
        if not isinstance(value, str):
            raise ValueError("Code submission must be a non-empty string.")
        if len(value) > MAX_CODE_LENGTH:
            raise ValueError(f"Code submission exceeds {MAX_CODE_LENGTH} characters.")
        if not value.strip():
            raise ValueError("Code submission must be a non-empty string.")
        return validate_no_disallowed_control_chars(value, "code")

    @field_validator("language", mode="before")
    @classmethod
    def _validate_language(cls, value: Any) -> str:
        if value is None:
            return "python"
        if not isinstance(value, str):
            raise ValueError(
                "Unsupported programming language. Must be python, java, cpp, or javascript."
            )
        norm = value.strip().lower()
        if norm not in SUPPORTED_LANGUAGES:
            raise ValueError(
                "Unsupported programming language. Must be python, java, cpp, or javascript."
            )
        return norm


class CodingProblem(BaseModel):
    """
    Runtime-validated coding problem contract matching the existing 8 fields
    plus provenance metadata. Intentionally contains NO fabricated test cases
    or execution metadata.
    """

    model_config = ConfigDict(extra="ignore")

    problem_id: str = Field(default_factory=generate_problem_id, min_length=4, max_length=64)
    schema_version: str = CODING_SCHEMA_VERSION
    title: str = Field(..., min_length=1, max_length=MAX_TITLE_LENGTH)
    difficulty: CodingDifficulty
    problem: str = Field(..., min_length=1, max_length=MAX_PROBLEM_LENGTH)
    examples: List[str] = Field(default_factory=list, max_length=15)
    constraints: List[str] = Field(default_factory=list, max_length=20)
    topics: List[str] = Field(default_factory=list, max_length=15)
    expected_time: str = Field(..., min_length=1, max_length=40)
    hints: List[str] = Field(default_factory=list, max_length=10)
    is_fallback: bool = False
    is_partial: bool = False
    provenance: CodingProvenance = "ai_generated"
    problem_version: Optional[str] = None
    content_origin: Optional[str] = None
    test_suite_version: Optional[str] = None
    verification_status: Optional[str] = None
    public_test_suite_id: Optional[str] = None

    @field_validator("title", "problem", "expected_time", mode="before")
    @classmethod
    def _validate_non_empty_str(cls, value: Any, info) -> str:
        if not isinstance(value, str):
            raise ValueError(f"{info.field_name} must be a non-empty string.")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError(f"{info.field_name} must be a non-empty string.")
        return validate_no_disallowed_control_chars(cleaned, info.field_name)

    @field_validator("examples", "constraints", "topics", "hints", mode="before")
    @classmethod
    def _validate_str_list(cls, value: Any, info) -> List[str]:
        if not isinstance(value, list):
            raise ValueError(f"{info.field_name} must be a list of strings.")
        out: List[str] = []
        for item in value:
            if not isinstance(item, str):
                raise ValueError(f"{info.field_name} items must be strings.")
            cleaned = item.strip()
            if cleaned:
                out.append(validate_no_disallowed_control_chars(cleaned, info.field_name))
        return out


class CodingSessionMetadata(BaseModel):
    """Persisted coding-problem provenance and lifecycle metadata stored in session."""

    model_config = ConfigDict(extra="ignore")

    schema_version: str = CODING_SCHEMA_VERSION
    problem_id: str = Field(..., min_length=4, max_length=64)
    role: str = Field(..., min_length=1, max_length=MAX_ROLE_LENGTH)
    difficulty: CodingDifficulty = "Medium"
    provenance: CodingProvenance = "ai_generated"
    is_fallback: bool = False
    is_partial: bool = False
    eligible_for_official_score: bool = True
    review_mode: Literal["static_review"] = "static_review"
    started_at: Optional[float] = None
    submitted_at: Optional[float] = None
    problem_version: Optional[str] = None
    content_origin: Optional[str] = None
    test_suite_version: Optional[str] = None
    verification_status: Optional[str] = None
    public_test_suite_id: Optional[str] = None


class CodeReviewData(BaseModel):
    """
    Validated static AI code-review record.

    All five axis scores MUST be strict Python integers within their axis
    limits. `total_score` is ALWAYS recomputed from the five validated axes
    when `evaluation_status` is `valid` or `partial` with valid scores; when
    `score_is_fallback` is True (`fallback` / `not_evaluable`), `total_score`
    is `None` so placeholder defaults like 55 are never treated as real scores.
    """

    model_config = ConfigDict(extra="ignore")

    syntax_score: Optional[int] = Field(default=None, ge=0, le=AXIS_LIMITS["syntax_score"])
    logic_score: Optional[int] = Field(default=None, ge=0, le=AXIS_LIMITS["logic_score"])
    readability_score: Optional[int] = Field(default=None, ge=0, le=AXIS_LIMITS["readability_score"])
    complexity_score: Optional[int] = Field(default=None, ge=0, le=AXIS_LIMITS["complexity_score"])
    edge_cases_score: Optional[int] = Field(default=None, ge=0, le=AXIS_LIMITS["edge_cases_score"])
    total_score: Optional[int] = Field(default=None, ge=0, le=100)

    syntax_feedback: str = Field(..., min_length=1, max_length=MAX_FEEDBACK_STR_LENGTH)
    logic_feedback: str = Field(..., min_length=1, max_length=MAX_FEEDBACK_STR_LENGTH)
    readability_feedback: str = Field(..., min_length=1, max_length=MAX_FEEDBACK_STR_LENGTH)
    time_complexity: str = Field(..., min_length=1, max_length=120)
    space_complexity: str = Field(..., min_length=1, max_length=120)
    bugs: List[str] = Field(default_factory=list, max_length=30)
    improvements: List[str] = Field(default_factory=list, max_length=30)
    explanation: str = Field(..., min_length=1, max_length=MAX_FEEDBACK_STR_LENGTH)

    language: str = "Python"
    review_mode: Literal["static_review"] = "static_review"
    problem_id: Optional[str] = None
    is_fallback: bool = False
    is_partial: bool = False
    score_is_fallback: bool = False
    evaluation_status: CodingEvaluationStatus = "valid"
    not_evaluable_reason: Optional[str] = None
    quality: CodingQualityStatus = "valid"
    missing_fields: List[str] = Field(default_factory=list)
    model_score_ignored: bool = False
    schema_version: str = CODING_SCHEMA_VERSION

    @field_validator(
        "syntax_score",
        "logic_score",
        "readability_score",
        "complexity_score",
        "edge_cases_score",
        mode="before",
    )
    @classmethod
    def _validate_axis(cls, value: Any, info) -> Optional[int]:
        if value is None:
            return None
        return validate_strict_axis_int(value, info.field_name, AXIS_LIMITS[info.field_name])

    @field_validator("total_score", mode="before")
    @classmethod
    def _validate_total_field(cls, value: Any) -> Optional[int]:
        if value is None:
            return None
        return validate_strict_axis_int(value, "total_score", 100)

    @model_validator(mode="after")
    def _enforce_server_total(self) -> "CodeReviewData":
        axes = (
            self.syntax_score,
            self.logic_score,
            self.readability_score,
            self.complexity_score,
            self.edge_cases_score,
        )
        if self.score_is_fallback or self.is_fallback or self.evaluation_status in ("fallback", "not_evaluable"):
            self.total_score = None
            self.score_is_fallback = True
            return self
        if any(a is None for a in axes):
            raise ValueError("All five integer axis scores are required for a scored review.")
        self.total_score = sum(a for a in axes if a is not None)
        return self


def is_valid_active_problem(problem: Any) -> bool:
    """True when session `active_problem` satisfies core structural validity."""
    if not isinstance(problem, dict) or not problem:
        return False
    title = problem.get("title")
    desc = problem.get("problem")
    if not isinstance(title, str) or not title.strip() or title.strip().lower() == "unknown problem":
        return False
    if not isinstance(desc, str) or not desc.strip() or desc.strip().lower() == "no description available.":
        return False
    diff = problem.get("difficulty")
    if diff is not None and diff not in VALID_DIFFICULTIES:
        return False
    try:
        validate_no_disallowed_control_chars(title, "title")
        validate_no_disallowed_control_chars(desc, "problem")
    except ValueError:
        return False
    return True
