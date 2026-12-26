"""
schemas/problem_bank.py

Strict Pydantic v2 runtime contracts for AceInterview AI's curated,
version-controlled coding problem bank (Phase 5E).

Design invariants:
- Original AceInterview content only (`content_origin == "aceinterview_original"`).
- Strict unknown-field rejection (`extra="forbid"`).
- Verification gate: ONLY `verification_status == "verified"` problems may be
  surfaced as `curated_verified` in public catalogue APIs.
- Public serialization NEVER includes backend reference solutions.
- Compatible with `static/js/practice_tests.js` schema v1.0 limits (6..10 curated
  public tests per problem, <= 65,536 bytes per stdin/expected_stdout).
"""

import re
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from schemas.coding import (
    CODING_SCHEMA_VERSION,
    CodingDifficulty,
    CodingLanguageKey,
    SUPPORTED_LANGUAGES,
    VALID_DIFFICULTIES,
    validate_no_disallowed_control_chars,
)

PROBLEM_BANK_SCHEMA_VERSION = "1.0"
PROBLEM_BANK_CATALOGUE_VERSION = "2026.12.1"
CONTENT_ORIGIN_ORIGINAL = "aceinterview_original"

MAX_PROBLEM_STATEMENT_CHARS = 4000
MAX_FORMAT_CHARS = 1000
MAX_TEST_IO_BYTES = 65536
MAX_TEST_NAME_CHARS = 100
MAX_TEST_DESC_CHARS = 400
MIN_PUBLIC_TESTS = 6
MAX_PUBLIC_TESTS = 10
MAX_SERIALIZED_PROBLEM_BYTES = 256 * 1024

PROBLEM_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{3,63}$")
TEST_CASE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
SAFE_FILENAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{3,63}\.json$")

VerificationStatus = Literal["draft", "under_review", "verified", "rejected"]
ComparisonMode = Literal["exact", "normalized_lines", "tokens", "floating_point"]
RoleTag = Literal[
    "General Software Engineering",
    "Backend Engineering",
    "Frontend Engineering",
    "AI/ML Engineering",
    "Competitive Programming",
]
TestCategory = Literal[
    "example",
    "normal",
    "boundary",
    "duplicates",
    "empty_or_minimum",
    "negative_zero_large",
    "adversarial",
    "stress",
]

VALID_VERIFICATION_STATUSES = ("draft", "under_review", "verified", "rejected")
VALID_ROLE_TAGS = (
    "General Software Engineering",
    "Backend Engineering",
    "Frontend Engineering",
    "AI/ML Engineering",
    "Competitive Programming",
)
VALID_COMPARISON_MODES = ("exact", "normalized_lines", "tokens", "floating_point")
VALID_LANGUAGE_KEYS = tuple(SUPPORTED_LANGUAGES.keys())

_REF_EXTENSION_BY_LANG = {
    "javascript": "solution.js",
    "python": "solution.py",
    "cpp": "solution.cpp",
    "java": "Main.java",
}


def _check_utf8_no_surrogates(value: str, field_name: str) -> str:
    for ch in value:
        code = ord(ch)
        if 0xD800 <= code <= 0xDFFF:
            raise ValueError(f"{field_name} contains invalid Unicode surrogates.")
    return value


def _check_clean_text(value: Any, field_name: str, *, allow_empty: bool = False, max_len: Optional[int] = None) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string.")
    _check_utf8_no_surrogates(value, field_name)
    validate_no_disallowed_control_chars(value, field_name)
    cleaned = value.strip() if not allow_empty else value
    if not allow_empty and not cleaned:
        raise ValueError(f"{field_name} must not be empty.")
    if max_len is not None and len(cleaned) > max_len:
        raise ValueError(f"{field_name} exceeds {max_len} characters.")
    return cleaned


class ComparatorOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    absTol: float = Field(default=1e-6, ge=0.0, le=0.1)
    relTol: float = Field(default=1e-6, ge=0.0, le=0.1)


class CuratedTestCase(BaseModel):
    """Public curated practice test case compatible with `static/js/practice_tests.js` v1.0."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = "1.0"
    test_case_id: str = Field(..., min_length=4, max_length=64)
    name: str = Field(..., min_length=1, max_length=MAX_TEST_NAME_CHARS)
    stdin: str
    expected_stdout: str
    comparison_mode: ComparisonMode
    comparator_options: Optional[ComparatorOptions] = None
    category: TestCategory
    provenance: Literal["curated_verified"] = "curated_verified"
    test_suite_version: str
    description: Optional[str] = Field(default=None, max_length=MAX_TEST_DESC_CHARS)

    @field_validator("test_case_id", mode="before")
    @classmethod
    def _val_tid(cls, v: Any) -> str:
        if not isinstance(v, str) or not TEST_CASE_ID_RE.fullmatch(v):
            raise ValueError("Invalid test_case_id format.")
        return v

    @field_validator("name", mode="before")
    @classmethod
    def _val_name(cls, v: Any) -> str:
        return _check_clean_text(v, "name", max_len=MAX_TEST_NAME_CHARS)

    @field_validator("stdin", "expected_stdout", mode="before")
    @classmethod
    def _val_io(cls, v: Any, info) -> str:
        val = _check_clean_text(v, info.field_name, allow_empty=True)
        if len(val.encode("utf-8")) > MAX_TEST_IO_BYTES:
            raise ValueError(f"{info.field_name} exceeds {MAX_TEST_IO_BYTES} UTF-8 bytes.")
        return val

    @field_validator("test_suite_version", mode="before")
    @classmethod
    def _val_ver(cls, v: Any) -> str:
        if not isinstance(v, str) or not SEMVER_RE.fullmatch(v):
            raise ValueError("test_suite_version must follow MAJOR.MINOR.PATCH.")
        return v

    @field_validator("description", mode="before")
    @classmethod
    def _val_desc(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        cleaned = _check_clean_text(v, "description", allow_empty=True, max_len=MAX_TEST_DESC_CHARS).strip()
        return cleaned or None

    @model_validator(mode="after")
    def _val_comparator_opts(self) -> "CuratedTestCase":
        if self.comparison_mode == "floating_point" and self.comparator_options is None:
            self.comparator_options = ComparatorOptions()
        if self.comparison_mode != "floating_point" and self.comparator_options is not None:
            raise ValueError("comparator_options is only valid for floating_point comparison mode.")
        return self

    def to_practice_js_dict(self) -> Dict[str, Any]:
        """Serializes into exact `static/js/practice_tests.js` v1.0 contract."""
        out: Dict[str, Any] = {
            "schemaVersion": "1.0",
            "testCaseId": self.test_case_id,
            "name": self.name,
            "stdin": self.stdin,
            "expectedStdout": self.expected_stdout,
            "comparisonMode": self.comparison_mode,
            "provenance": "curated_verified",
        }
        if self.comparison_mode == "floating_point" and self.comparator_options is not None:
            out["comparatorOptions"] = {
                "absTol": self.comparator_options.absTol,
                "relTol": self.comparator_options.relTol,
            }
        if self.description:
            out["description"] = self.description
        return out


class ProblemExample(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input: str = Field(..., max_length=2000)
    output: str = Field(..., max_length=2000)
    explanation: str = Field(..., min_length=1, max_length=1000)

    @field_validator("input", "output", mode="before")
    @classmethod
    def _val_io(cls, v: Any, info) -> str:
        return _check_clean_text(v, info.field_name, allow_empty=True, max_len=2000)

    @field_validator("explanation", mode="before")
    @classmethod
    def _val_expl(cls, v: Any) -> str:
        return _check_clean_text(v, "explanation", max_len=1000)


class ProblemProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content_origin: Literal["aceinterview_original"]
    author: str = Field(..., min_length=1, max_length=120)
    created_version: str
    license_note: str = Field(..., min_length=1, max_length=300)
    review_note: str = Field(..., min_length=1, max_length=500)
    reference_outputs_independently_derived: bool = True

    @field_validator("created_version", mode="before")
    @classmethod
    def _val_ver(cls, v: Any) -> str:
        if not isinstance(v, str) or not SEMVER_RE.fullmatch(v):
            raise ValueError("created_version must follow MAJOR.MINOR.PATCH.")
        return v

    @field_validator("author", "license_note", "review_note", mode="before")
    @classmethod
    def _val_text(cls, v: Any, info) -> str:
        return _check_clean_text(v, info.field_name)


class CodingProblemSpec(BaseModel):
    """Complete strict specification for one curated coding problem."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = "1.0"
    problem_id: str
    problem_version: str
    title: str = Field(..., min_length=3, max_length=120)
    difficulty: CodingDifficulty
    topics: List[str] = Field(..., min_length=1, max_length=8)
    role_tags: List[RoleTag] = Field(..., min_length=1, max_length=5)
    skills: List[str] = Field(..., min_length=1, max_length=12)
    statement: str = Field(..., min_length=20, max_length=MAX_PROBLEM_STATEMENT_CHARS)
    input_format: str = Field(..., min_length=5, max_length=MAX_FORMAT_CHARS)
    output_format: str = Field(..., min_length=5, max_length=MAX_FORMAT_CHARS)
    constraints: List[str] = Field(..., min_length=1, max_length=20)
    examples: List[ProblemExample] = Field(..., min_length=1, max_length=6)
    hints: List[str] = Field(default_factory=list, max_length=6)
    expected_time: str = Field(..., min_length=3, max_length=40)
    expected_time_complexity: str = Field(..., min_length=3, max_length=80)
    expected_space_complexity: str = Field(..., min_length=3, max_length=80)
    complexity_explanation: Optional[str] = Field(default=None, max_length=500)
    starter_code: Dict[CodingLanguageKey, str]
    supported_languages: List[CodingLanguageKey] = Field(..., min_length=1, max_length=4)
    public_test_suite_id: str
    test_suite_version: str
    public_tests: List[CuratedTestCase] = Field(..., min_length=MIN_PUBLIC_TESTS, max_length=MAX_PUBLIC_TESTS)
    provenance: ProblemProvenance
    content_origin: Literal["aceinterview_original"]
    verification_status: VerificationStatus

    @field_validator("problem_id", "public_test_suite_id", mode="before")
    @classmethod
    def _val_id(cls, v: Any, info) -> str:
        if not isinstance(v, str) or not PROBLEM_ID_RE.fullmatch(v):
            raise ValueError(f"Invalid {info.field_name} format.")
        return v

    @field_validator("problem_version", "test_suite_version", mode="before")
    @classmethod
    def _val_ver(cls, v: Any, info) -> str:
        if not isinstance(v, str) or not SEMVER_RE.fullmatch(v):
            raise ValueError(f"{info.field_name} must follow MAJOR.MINOR.PATCH.")
        return v

    @field_validator("difficulty", mode="before")
    @classmethod
    def _val_diff(cls, v: Any) -> str:
        if not isinstance(v, str) or v not in VALID_DIFFICULTIES:
            raise ValueError(f"Invalid difficulty: must be one of {VALID_DIFFICULTIES}.")
        return v

    @field_validator(
        "title",
        "statement",
        "input_format",
        "output_format",
        "expected_time",
        "expected_time_complexity",
        "expected_space_complexity",
        mode="before",
    )
    @classmethod
    def _val_strs(cls, v: Any, info) -> str:
        max_len = MAX_PROBLEM_STATEMENT_CHARS if info.field_name == "statement" else None
        return _check_clean_text(v, info.field_name, max_len=max_len)

    @field_validator("complexity_explanation", mode="before")
    @classmethod
    def _val_complexity_expl(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        cleaned = _check_clean_text(v, "complexity_explanation", allow_empty=True, max_len=500).strip()
        return cleaned or None

    @field_validator("topics", "skills", "constraints", "hints", mode="before")
    @classmethod
    def _val_lists(cls, v: Any, info) -> List[str]:
        if not isinstance(v, list):
            raise ValueError(f"{info.field_name} must be a list of strings.")
        out: List[str] = []
        for item in v:
            out.append(_check_clean_text(item, info.field_name, max_len=500))
        return out

    @field_validator("starter_code", mode="before")
    @classmethod
    def _val_starter(cls, v: Any) -> Dict[str, str]:
        if not isinstance(v, dict):
            raise ValueError("starter_code must be a dict keyed by language.")
        out: Dict[str, str] = {}
        for lang, code in v.items():
            if lang not in SUPPORTED_LANGUAGES:
                raise ValueError(f"Unsupported starter_code language: {lang!r}.")
            out[lang] = _check_clean_text(code, f"starter_code.{lang}", max_len=4000)
        return out

    @model_validator(mode="after")
    def _val_cross_fields(self) -> "CodingProblemSpec":
        # Unique languages & starter_code coverage
        if len(set(self.supported_languages)) != len(self.supported_languages):
            raise ValueError("supported_languages contains duplicate entries.")
        for lang in self.supported_languages:
            if lang not in self.starter_code:
                raise ValueError(f"starter_code missing entry for supported language '{lang}'.")

        # Unique test_case_id values and matching suite version
        seen_tids = set()
        for tc in self.public_tests:
            if tc.test_case_id in seen_tids:
                raise ValueError(f"Duplicate test_case_id '{tc.test_case_id}' in problem '{self.problem_id}'.")
            seen_tids.add(tc.test_case_id)
            if tc.test_suite_version != self.test_suite_version:
                raise ValueError(
                    f"Test '{tc.test_case_id}' version '{tc.test_suite_version}' "
                    f"does not match problem test_suite_version '{self.test_suite_version}'."
                )

        # Provenance alignment
        if self.provenance.content_origin != self.content_origin:
            raise ValueError("provenance.content_origin must match top-level content_origin.")

        # Ensure non-empty unique topics & role tags
        if len(set(self.role_tags)) != len(self.role_tags):
            raise ValueError("role_tags contains duplicates.")
        if len(set(t.lower() for t in self.topics)) != len(self.topics):
            raise ValueError("topics contains duplicate entries.")

        return self


class ProblemManifestEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    problem_id: str
    problem_version: str
    filename: str
    difficulty: CodingDifficulty
    verification_status: VerificationStatus

    @field_validator("problem_id", mode="before")
    @classmethod
    def _val_pid(cls, v: Any) -> str:
        if not isinstance(v, str) or not PROBLEM_ID_RE.fullmatch(v):
            raise ValueError("Invalid problem_id in manifest.")
        return v

    @field_validator("problem_version", mode="before")
    @classmethod
    def _val_ver(cls, v: Any) -> str:
        if not isinstance(v, str) or not SEMVER_RE.fullmatch(v):
            raise ValueError("Invalid problem_version in manifest.")
        return v

    @field_validator("filename", mode="before")
    @classmethod
    def _val_fn(cls, v: Any) -> str:
        if not isinstance(v, str) or not SAFE_FILENAME_RE.fullmatch(v):
            raise ValueError("Manifest filename must be a safe flat '<id>.json' name.")
        return v


class ProblemBankManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = "1.0"
    catalogue_version: str
    content_origin: Literal["aceinterview_original"] = CONTENT_ORIGIN_ORIGINAL
    problems: List[ProblemManifestEntry]

    @model_validator(mode="after")
    def _val_unique(self) -> "ProblemBankManifest":
        seen_ids = set()
        seen_pairs = set()
        seen_files = set()
        for entry in self.problems:
            if entry.problem_id in seen_ids:
                raise ValueError(f"Duplicate problem_id in manifest: '{entry.problem_id}'.")
            pair = (entry.problem_id, entry.problem_version)
            if pair in seen_pairs:
                raise ValueError(f"Duplicate (problem_id, problem_version) in manifest: {pair}.")
            if entry.filename in seen_files:
                raise ValueError(f"Duplicate filename in manifest: '{entry.filename}'.")
            seen_ids.add(entry.problem_id)
            seen_pairs.add(pair)
            seen_files.add(entry.filename)
        return self


def reference_solution_filename(language: str) -> str:
    if language not in _REF_EXTENSION_BY_LANG:
        raise ValueError(f"Unsupported language: {language!r}.")
    return _REF_EXTENSION_BY_LANG[language]


def format_examples_for_legacy_display(examples: List[ProblemExample]) -> List[str]:
    out: List[str] = []
    for idx, ex in enumerate(examples, start=1):
        inp_label = "<empty>" if ex.input == "" else ex.input
        out_label = "<empty>" if ex.output == "" else ex.output
        out.append(f"Example {idx}:\nInput:\n{inp_label}\nOutput:\n{out_label}\nExplanation: {ex.explanation}")
    return out


def to_public_problem_dict(spec: CodingProblemSpec) -> Dict[str, Any]:
    """
    Serializes a VERIFIED problem spec for public browser/API delivery.
    Intentionally excludes backend reference solutions.
    """
    if spec.verification_status != "verified":
        raise ValueError(f"Refusing to expose unverified problem '{spec.problem_id}' publicly.")
    return {
        "schema_version": spec.schema_version,
        "problem_id": spec.problem_id,
        "problem_version": spec.problem_version,
        "title": spec.title,
        "difficulty": spec.difficulty,
        "topics": list(spec.topics),
        "role_tags": list(spec.role_tags),
        "skills": list(spec.skills),
        "statement": spec.statement,
        "input_format": spec.input_format,
        "output_format": spec.output_format,
        "constraints": list(spec.constraints),
        "examples": [ex.model_dump() for ex in spec.examples],
        "hints": list(spec.hints),
        "expected_time": spec.expected_time,
        "expected_time_complexity": spec.expected_time_complexity,
        "expected_space_complexity": spec.expected_space_complexity,
        "complexity_explanation": spec.complexity_explanation,
        "starter_code": dict(spec.starter_code),
        "supported_languages": list(spec.supported_languages),
        "public_test_suite_id": spec.public_test_suite_id,
        "test_suite_version": spec.test_suite_version,
        "curated_public_tests": [tc.to_practice_js_dict() for tc in spec.public_tests],
        "curated_test_categories": {tc.test_case_id: tc.category for tc in spec.public_tests},
        "provenance": "curated_verified",
        "provenance_details": spec.provenance.model_dump(),
        "content_origin": spec.content_origin,
        "verification_status": spec.verification_status,
        "is_fallback": False,
        "is_partial": False,
    }


def to_session_active_problem(spec: CodingProblemSpec) -> Dict[str, Any]:
    """
    Maps a verified problem spec into `session['active_problem']` compatible
    with `schemas/coding.py` (`is_valid_active_problem` and AI static review).
    Never contains reference solutions.
    """
    if spec.verification_status != "verified":
        raise ValueError(f"Cannot activate unverified problem '{spec.problem_id}'.")
    combined_desc = (
        f"{spec.statement}\n\n"
        f"Input Format:\n{spec.input_format}\n\n"
        f"Output Format:\n{spec.output_format}"
    )
    return {
        "problem_id": spec.problem_id,
        "schema_version": CODING_SCHEMA_VERSION,
        "problem_version": spec.problem_version,
        "title": spec.title,
        "difficulty": spec.difficulty,
        "problem": combined_desc,
        "examples": format_examples_for_legacy_display(spec.examples),
        "constraints": list(spec.constraints),
        "topics": list(spec.topics),
        "expected_time": spec.expected_time,
        "hints": list(spec.hints),
        "is_fallback": False,
        "is_partial": False,
        "provenance": "curated_verified",
        "content_origin": spec.content_origin,
        "verification_status": spec.verification_status,
        "public_test_suite_id": spec.public_test_suite_id,
        "test_suite_version": spec.test_suite_version,
    }
