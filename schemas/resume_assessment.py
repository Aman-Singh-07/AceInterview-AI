"""
schemas/resume_assessment.py

Structured Pydantic v2 output contract for deterministic Phase 3C resume
evaluation. Every score, subcriterion, match state, and confidence signal is
owned exclusively by backend Python logic.
"""

from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field

AssessmentStatus = Literal["completed", "incomplete", "insufficient_context"]
AssessmentConfidence = Literal["high", "medium", "low", "insufficient_evidence"]
AssessmentMode = Literal["estimated_role_match", "job_description_match"]
RequirementStatus = Literal[
    "demonstrated",
    "listed",
    "transferable",
    "inferred",
    "not_demonstrated",
    "negated",
]


class CategoryScore(BaseModel):
    model_config = ConfigDict(extra="ignore")

    key: str
    label: str
    max_points: int = Field(..., ge=1, le=100)
    applicable: bool = True
    awarded_points: Optional[int] = Field(default=0, ge=0, le=100)
    unawarded_points: Optional[int] = Field(default=0, ge=0, le=100)
    exact_decimal: str
    subcriteria: Dict[str, str] = Field(default_factory=dict)
    evidence_refs: List[str] = Field(default_factory=list)
    explanation: str = ""


class RequirementMatch(BaseModel):
    model_config = ConfigDict(extra="ignore")

    label: str
    tier: Literal["core", "preferred", "required"] = "core"
    status: RequirementStatus = "not_demonstrated"
    credit_ratio: str = "0.00"
    matched_skill: Optional[str] = None
    evidence_refs: List[str] = Field(default_factory=list)
    note: str = ""


class ResumeAssessmentResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    assessment_status: AssessmentStatus
    assessment_mode: AssessmentMode
    overall_score: Optional[int] = Field(default=None, ge=0, le=100)
    overall_score_decimal: Optional[str] = None
    applicable_max_points: int = Field(default=100, ge=0, le=100)
    raw_applicable_score_decimal: Optional[str] = None
    normalized_from_partial_rubric: bool = False
    score_label: str = "Incomplete"

    categories: List[CategoryScore] = Field(default_factory=list)
    matched_requirements: List[RequirementMatch] = Field(default_factory=list)
    unsupported_requirements: List[RequirementMatch] = Field(default_factory=list)
    transferable_competencies: List[str] = Field(default_factory=list)

    role_id: str
    role_display_name: str
    target_role: str
    target_seniority: str = "unspecified"
    jd_provided: bool = False

    extraction_confidence: str = "medium"
    assessment_confidence: AssessmentConfidence = "medium"
    authenticity_status: str = "resume_reported_unauthenticated"
    confidence_summary: str = ""
    confidence_reasons: List[str] = Field(default_factory=list)

    rubric_version: str
    scoring_engine_version: str
    role_catalog_version: str

    withheld_reason: Optional[str] = None
    conflicts: List[str] = Field(default_factory=list)
    rejected_claims_count: int = Field(default=0, ge=0)
    duplicate_entries_removed: int = Field(default=0, ge=0)
    unsupported_jd_dimensions: List[str] = Field(default_factory=list)
    credential_disclaimer: str = "Certifications and achievements are resume-reported and not independently authenticated."
    explanations: List[str] = Field(default_factory=list)
    actionable_improvements: List[str] = Field(default_factory=list)
