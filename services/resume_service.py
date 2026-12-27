"""
services/resume_service.py

Background resume-analysis pipeline connecting extraction -> PII redaction ->
single-call AI evidence extraction -> deterministic Pydantic verification ->
role/JD matching -> deterministic Decimal ATS scoring (services/ats_scorer.py).
"""

import logging
import os
import time
from flask import current_app

from agents.resume.resume_agent import analyze_resume, evict_resume_cache_for_owner
from agents.resume.resume_formatter import parse_granite_json_with_meta
from schemas.candidate_profile import CandidateProfile, JDRequirement
from services.ats_scorer import score_resume_assessment
from services.role_matcher import (
    detect_role_seniority_jd_conflicts,
    extract_deterministic_jd_requirements,
    extract_unsupported_jd_dimensions,
    merge_jd_requirements,
    resolve_role_spec,
)
from utils.file_validator import (
    RESUME_RETENTION_SECONDS,
    delete_resume_if_inactive,
    resolve_safe_resume_path,
)
from utils.job_manager import JobManager


def _is_cancelled(job_id, owner_token):
    return (
        JobManager.is_owner_revoked(owner_token)
        or JobManager.is_job_cancelled(job_id)
    )


def run_dashboard_analysis(
    app,
    filepath,
    role,
    job_id,
    filename,
    owner_token=None,
    target_seniority="unspecified",
    job_description="",
):
    with app.app_context():
        if owner_token is None:
            job_meta = JobManager.get_job(job_id)
            if isinstance(job_meta, dict):
                owner_token = job_meta.get("owner_token")

        safe_path = resolve_safe_resume_path(current_app.config["UPLOAD_FOLDER"], filename)
        should_delete_file = False
        if _is_cancelled(job_id, owner_token):
            should_delete_file = True
            evict_resume_cache_for_owner(owner_token)
            if safe_path:
                try:
                    delete_resume_if_inactive(current_app.config["UPLOAD_FOLDER"], filename)
                except Exception:
                    pass
            return

        JobManager.update_job(job_id, "running")
        try:
            if not safe_path or os.path.realpath(filepath) != safe_path:
                JobManager.update_job(
                    job_id,
                    "failed",
                    error="Invalid or unauthorized resume path.",
                    retryable=False,
                    failure_category="invalid_path",
                    resume_retained=False,
                )
                return

            analysis_result = analyze_resume(
                safe_path,
                role,
                correlation_id=str(job_id)[:8],
                owner_token=owner_token,
                target_seniority=target_seniority,
                job_description=job_description,
            )
            if _is_cancelled(job_id, owner_token):
                should_delete_file = True
                evict_resume_cache_for_owner(owner_token)
                return
            if analysis_result["status"] == "error":
                is_retryable = bool(analysis_result.get("retryable", False))
                should_delete_file = not is_retryable
                JobManager.update_job(
                    job_id,
                    "failed",
                    error=analysis_result["message"],
                    retryable=is_retryable,
                    failure_category=analysis_result.get("failure_category") or "provider_error",
                    retry_after=analysis_result.get("retry_after"),
                    resume_retained=is_retryable,
                    retain_until=(time.time() + RESUME_RETENTION_SECONDS) if is_retryable else None,
                    filename=filename,
                    role=role,
                )
                return

            should_delete_file = True
            res_data = analysis_result["data"]
            raw_ai_text = res_data["raw_markdown"]
            extraction_meta = res_data.get("extraction_metadata")
            jd_lines = res_data.get("jd_lines") or []
            jd_provided = bool(res_data.get("jd_provided", False))

            formatted_data, quality, missing_fields = parse_granite_json_with_meta(
                raw_ai_text,
                target_role=role,
                target_seniority=res_data.get("target_seniority", target_seniority),
                source_lines=res_data.get("source_lines"),
                jd_lines=jd_lines,
                extraction_metadata=extraction_meta,
                jd_provided=jd_provided,
            )

            # Never compute an official score from unparseable/fallback AI output
            # or when structured, evidence-grounded candidate profile is missing.
            if quality == "fallback":
                formatted_data["ats_score"] = None
                formatted_data["resume_assessment"] = None
                formatted_data["assessment_status"] = "incomplete"
                formatted_data["assessment_confidence"] = "insufficient_evidence"
                formatted_data["scoring_mode"] = "job_description_match" if jd_provided else "estimated_role_match"
                formatted_data["withheld_reason"] = "AI extraction failed to return recoverable structured data."
                score_is_fallback = True
            elif not isinstance(formatted_data.get("candidate_profile"), dict):
                formatted_data["ats_score"] = None
                formatted_data["resume_assessment"] = None
                formatted_data["assessment_status"] = "incomplete"
                formatted_data["assessment_confidence"] = "insufficient_evidence"
                formatted_data["scoring_mode"] = "job_description_match" if jd_provided else "estimated_role_match"
                formatted_data["withheld_reason"] = (
                    "Structured candidate evidence was missing or invalid in the AI response. Please retry analysis."
                )
                score_is_fallback = True
            else:
                profile_obj = CandidateProfile(**formatted_data["candidate_profile"])

                role_spec = resolve_role_spec(role)
                det_jd_reqs = extract_deterministic_jd_requirements(jd_lines)
                ai_jd_reqs = [
                    JDRequirement(**r)
                    for r in (formatted_data.get("ai_jd_requirements") or [])
                    if isinstance(r, dict)
                ]
                combined_jd_reqs = merge_jd_requirements(det_jd_reqs, ai_jd_reqs)
                conflicts = detect_role_seniority_jd_conflicts(role_spec, target_seniority, jd_lines)
                unsupported_dims = extract_unsupported_jd_dimensions(jd_lines)

                assessment = score_resume_assessment(
                    profile_obj,
                    role_spec,
                    target_seniority=target_seniority,
                    jd_requirements=combined_jd_reqs,
                    jd_provided=jd_provided,
                    conflicts=conflicts,
                    unsupported_jd_dimensions=unsupported_dims,
                )

                # Official score is owned 100% by the deterministic Python engine.
                formatted_data["ats_score"] = assessment.overall_score
                formatted_data["resume_assessment"] = assessment.model_dump(mode="json")
                formatted_data["assessment_status"] = assessment.assessment_status
                formatted_data["assessment_confidence"] = assessment.assessment_confidence
                formatted_data["scoring_mode"] = assessment.assessment_mode
                formatted_data["withheld_reason"] = assessment.withheld_reason
                formatted_data["missing_skills"] = [
                    req.label for req in assessment.unsupported_requirements if req.tier in ("core", "required", "preferred")
                ][:15]
                if not formatted_data.get("improvements") and assessment.actionable_improvements:
                    formatted_data["improvements"] = list(assessment.actionable_improvements)

                score_is_fallback = (
                    assessment.assessment_status != "completed"
                    or assessment.overall_score is None
                )

            # Never persist raw JD requirement excerpts or source lines in JobManager JSON.
            formatted_data.pop("ai_jd_requirements", None)
            formatted_data["target_role"] = role
            formatted_data["target_seniority"] = target_seniority
            formatted_data["jd_provided"] = jd_provided
            formatted_data["quality"] = quality
            formatted_data["is_fallback"] = (quality == "fallback")
            formatted_data["is_partial"] = (quality == "partial")
            formatted_data["score_is_fallback"] = score_is_fallback
            formatted_data["missing_fields"] = missing_fields

            if _is_cancelled(job_id, owner_token):
                should_delete_file = True
                evict_resume_cache_for_owner(owner_token)
                return

            JobManager.update_job(
                job_id,
                "completed",
                data=formatted_data,
                quality=quality,
                is_fallback=(quality == "fallback"),
                is_partial=(quality == "partial"),
                score_is_fallback=score_is_fallback,
                missing_fields=missing_fields,
                filename=filename,
                role=role,
                resume_retained=False,
            )
        except Exception as exc:
            should_delete_file = True
            logging.error("resume_analysis_unexpected_error corr=%s type=%s", str(job_id)[:8], type(exc).__name__)
            JobManager.update_job(
                job_id,
                "failed",
                error="An unexpected error occurred during analysis.",
                retryable=False,
                failure_category="internal_error",
                resume_retained=False,
            )
        finally:
            if should_delete_file and safe_path:
                try:
                    delete_resume_if_inactive(current_app.config["UPLOAD_FOLDER"], filename)
                except Exception as exc:
                    logging.warning("resume_cleanup_failed corr=%s type=%s", str(job_id)[:8], type(exc).__name__)
