"""
Centralized session state management for AceInterview AI.

Every stage of the pipeline (Resume -> Interview -> Coding -> Roadmap -> Report)
reads and writes candidate state through THIS module so statuses, legitimate
zero scores, fallback flags, and downstream invalidation stay consistent across
all pages.
"""

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import logging
import os
import re
import secrets
import struct
import threading
import time
from flask import current_app, has_app_context, session

from schemas.interview import (
    INTERVIEW_SCHEMA_VERSION,
    InterviewSessionMetadata,
    check_interview_completion_invariant,
)

_submission_locks_guard = threading.Lock()
_submission_locks = {}
_MAX_SUBMISSION_LOCKS = 256


@contextmanager
def try_session_submission_lock(stage_name):
    """
    Non-blocking per-session, per-stage submission lock preventing concurrent
    duplicate requests (e.g. double-clicks) from racing and advancing state twice.
    Yields True if acquired, False if another request for this session/stage is active.
    """
    owner = get_or_create_job_owner_token()
    lock_key = (owner, stage_name)
    with _submission_locks_guard:
        lock = _submission_locks.get(lock_key)
        if lock is None:
            lock = threading.Lock()
            _submission_locks[lock_key] = lock
        acquired = lock.acquire(blocking=False)

    try:
        yield acquired
    finally:
        if acquired:
            lock.release()
            with _submission_locks_guard:
                if len(_submission_locks) > _MAX_SUBMISSION_LOCKS and not lock.locked():
                    _submission_locks.pop(lock_key, None)

DEFAULT_ROLE = "Software Engineer"

SESSION_LIFETIME_SECONDS = 86400  # 24 hours
SESSION_STALE_TMP_SECONDS = 900   # 15 minutes for orphaned CacheLib temp files
_SESSION_FILE_HASH_RE = re.compile(r'^[0-9a-f]{64}$')
_SESSION_COUNT_FILE_HASH = hashlib.sha256(b"__wz_cache_count").hexdigest()
_session_sweep_lock = threading.Lock()

OPPORTUNITY_LOCAL_STORAGE_KEYS = (
    "ace_practice_drafts_v1",
    "ace_practice_tests_v1",
    "ace_practice_history_v1",
)
OPPORTUNITY_SESSION_STORAGE_KEYS = (
    "ace_local_practice_last_run_v1",
)


def get_cleared_browser_storage_manifest():
    """Returns exact browser-local keys scoped to one preparation opportunity."""
    return {
        "localStorage": list(OPPORTUNITY_LOCAL_STORAGE_KEYS),
        "sessionStorage": list(OPPORTUNITY_SESSION_STORAGE_KEYS),
    }

STATUS_NOT_ATTEMPTED = "not_attempted"
STATUS_IN_PROGRESS = "in_progress"
STATUS_COMPLETED = "completed"
STATUS_PROVISIONAL = "provisional"
STATUS_FAILED = "failed"
STATUS_FALLBACK = "fallback"


def _safe_int(val, default=None):
    """Safely converts numeric values (preserving 0) while rejecting booleans and None."""
    if val is None or isinstance(val, bool):
        return default
    try:
        parsed = int(float(val))
        return max(0, min(100, parsed))
    except (TypeError, ValueError):
        return default


def invalidate_downstream_roadmap():
    """
    Invalidates cached roadmap data and readiness whenever an upstream
    assessment (Resume, Interview, Coding) starts, updates, or fails.
    """
    had_roadmap = any(
        k in session for k in ('overall_readiness', 'roadmap_data', 'roadmap_cache_key')
    ) or session.get('roadmap_status') in (STATUS_COMPLETED, STATUS_FALLBACK, STATUS_FAILED)

    for key in (
        'overall_readiness', 'roadmap_data', 'roadmap_cache_key',
        'roadmap_is_fallback', 'roadmap_is_partial'
    ):
        session.pop(key, None)

    session['roadmap_status'] = STATUS_NOT_ATTEMPTED
    if had_roadmap:
        session['roadmap_stale'] = True
    session.modified = True


def save_resume_analysis(formatted_data, target_role, filename=None):
    """
    Persists parsed resume analysis to the session.
    Distinguishes valid/partial AI output from full fallback defaults and stores
    the resume-predicted interview baseline separately from actual mock-interview scores.
    Unscored or score-defaulted results are stored as fallback so they do not unlock
    downstream assessment modules.
    """
    quality = formatted_data.get('quality', 'valid')
    is_fallback = bool(formatted_data.get('is_fallback', False) or quality == 'fallback')
    is_partial = bool(formatted_data.get('is_partial', False) or quality == 'partial')
    missing_fields = set(formatted_data.get('missing_fields') or [])
    parsed_ats = None if 'ats_score' in missing_fields else _safe_int(formatted_data.get('ats_score'), None)
    parsed_predicted_interview = (
        None
        if 'interview_score' in missing_fields
        else _safe_int(formatted_data.get('interview_score'), None)
    )
    score_is_fallback = bool(
        formatted_data.get('score_is_fallback', False)
        or is_fallback
        or 'ats_score' in missing_fields
        or parsed_ats is None
    )

    session['target_role'] = target_role
    session['technical_skills'] = formatted_data.get('technical_skills', [])
    session['missing_skills'] = formatted_data.get('missing_skills', [])
    session['strengths'] = formatted_data.get('strengths', [])
    session['candidate_summary'] = formatted_data.get('candidate_summary', '')
    session['improvements'] = formatted_data.get('improvements', [])
    session['recommended_topics'] = formatted_data.get('recommended_topics', [])
    session['suggestions'] = formatted_data.get('suggestions', [])

    session['analyzed_filename'] = filename
    session['analyzed_role'] = target_role
    session['resume_is_fallback'] = is_fallback
    session['resume_is_partial'] = is_partial
    session['resume_score_is_fallback'] = score_is_fallback
    session['resume_missing_fields'] = list(missing_fields)
    session['candidate_profile'] = formatted_data.get('candidate_profile')
    session['extraction_quality'] = formatted_data.get('extraction_quality')
    session['scoring_mode'] = formatted_data.get('scoring_mode')
    session['schema_version'] = formatted_data.get('schema_version')
    session['rubric_version'] = formatted_data.get('rubric_version')
    session['rejected_claims_count'] = int(formatted_data.get('rejected_claims_count') or 0)
    session['profile_warnings'] = list(formatted_data.get('profile_warnings') or [])

    # Fresh resume analysis replaces any prior review overlay for this session.
    session.pop('resume_fact_corrections', None)
    session.pop('resume_facts_reviewed_at', None)
    session.pop('resume_facts_confirmed', None)

    assessment = formatted_data.get('resume_assessment')
    assessment_status = formatted_data.get('assessment_status')
    if isinstance(assessment, dict) and not assessment_status:
        assessment_status = assessment.get('assessment_status')
    session['resume_assessment'] = assessment if isinstance(assessment, dict) else None
    session['assessment_status'] = assessment_status
    session['assessment_confidence'] = formatted_data.get('assessment_confidence') or (
        assessment.get('assessment_confidence') if isinstance(assessment, dict) else None
    )
    session['scoring_engine_version'] = (
        assessment.get('scoring_engine_version') if isinstance(assessment, dict) else None
    )
    session['role_catalog_version'] = (
        assessment.get('role_catalog_version') if isinstance(assessment, dict) else None
    )
    session['withheld_reason'] = formatted_data.get('withheld_reason') or (
        assessment.get('withheld_reason') if isinstance(assessment, dict) else None
    )
    if formatted_data.get('target_seniority'):
        session['target_seniority'] = formatted_data.get('target_seniority')
    if 'jd_provided' in formatted_data:
        session['jd_provided'] = bool(formatted_data.get('jd_provided'))
    elif isinstance(assessment, dict):
        session['jd_provided'] = bool(assessment.get('jd_provided', False))
    if isinstance(assessment, dict) and assessment.get('rubric_version'):
        session['rubric_version'] = assessment.get('rubric_version')

    assessment_incomplete = assessment_status is not None and assessment_status != 'completed'

    if is_fallback or score_is_fallback or assessment_incomplete:
        session['resume_status'] = STATUS_FALLBACK
        session['ats_score'] = None
        session['resume_predicted_interview_score'] = None
    else:
        session['resume_status'] = STATUS_COMPLETED
        session['ats_score'] = parsed_ats
        # Decision 1.B: retired arbitrary LLM interview readiness baseline.
        session['resume_predicted_interview_score'] = None

    # Never retain raw pasted job descriptions once analysis finishes.
    session.pop('uploaded_jd', None)

    invalidate_downstream_roadmap()
    session.modified = True


def is_resume_already_analyzed(filename, target_role):
    """
    True if the current session already holds a completed (non-failed) analysis
    for this exact (filename, target_role) pair.
    """
    return (
        filename is not None
        and session.get('analyzed_filename') == filename
        and session.get('analyzed_role') == target_role
        and session.get('resume_status') in (STATUS_COMPLETED, STATUS_FALLBACK)
    )


def get_full_resume_profile():
    """
    Reconstructs the dict shape templates/dashboard.html expects from session.
    """
    summary = get_assessment_summary()
    return {
        'target_role': summary['target_role'],
        'ats_score': summary['ats_score'],
        'interview_score': summary['resume_predicted_interview_score'],
        'measured_interview_score': summary['interview_score'],
        'technical_skills': summary['technical_skills'],
        'missing_skills': summary['missing_skills'],
        'strengths': summary['strengths'],
        'candidate_summary': summary['candidate_summary'],
        'improvements': summary['improvements'],
        'recommended_topics': summary['recommended_topics'],
        'suggestions': summary['suggestions'],
        'resume_status': summary['resume_status'],
        'is_fallback': summary['resume_is_fallback'],
        'is_partial': summary['resume_is_partial'],
        'score_is_fallback': summary['resume_score_is_fallback'],
        'candidate_profile': summary['candidate_profile'],
        'extraction_quality': summary['extraction_quality'],
        'scoring_mode': summary['scoring_mode'],
        'schema_version': summary['schema_version'],
        'rubric_version': summary['rubric_version'],
        'scoring_engine_version': summary['scoring_engine_version'],
        'role_catalog_version': summary['role_catalog_version'],
        'resume_assessment': summary['resume_assessment'],
        'assessment_status': summary['assessment_status'],
        'assessment_confidence': summary['assessment_confidence'],
        'withheld_reason': summary['withheld_reason'],
        'target_seniority': summary['target_seniority'],
        'jd_provided': summary['jd_provided'],
        'rejected_claims_count': summary['rejected_claims_count'],
        'profile_warnings': summary['profile_warnings'],
    }


def start_interview_session(questions, metadata=None):
    """Initializes an in-progress interview session and invalidates stale downstream state."""
    session['interview_questions'] = questions
    session['current_q_index'] = 0
    session['interview_results'] = []
    session['interview_followups'] = {}
    session['interview_status'] = STATUS_IN_PROGRESS

    if isinstance(metadata, dict):
        meta_obj = InterviewSessionMetadata(**metadata)
    else:
        q_list = questions if isinstance(questions, list) else []
        any_fb = any(isinstance(q, dict) and q.get('is_fallback') for q in q_list)
        all_fb = bool(q_list) and all(isinstance(q, dict) and q.get('is_fallback') for q in q_list)
        meta_obj = InterviewSessionMetadata(
            interview_role=session.get('target_role') or DEFAULT_ROLE,
            configured_num_questions=len(q_list),
            started_at=time.time(),
            generation_status="fallback" if all_fb else ("partial" if any_fb else "valid"),
            questions_is_partial=bool(any_fb and not all_fb),
            questions_is_fallback=all_fb,
            lifecycle_status=STATUS_IN_PROGRESS,
        )
    session['interview_metadata'] = meta_obj.model_dump()

    session.pop('interview_score', None)
    session.pop('interview_is_partial', None)
    session.pop('interview_is_provisional', None)
    session.pop('interview_practice_score', None)
    session.pop('interview_scored_count', None)
    session.pop('interview_unscored_count', None)
    session.pop('interview_partial_average', None)
    invalidate_downstream_roadmap()
    session.modified = True


def get_interview_metadata():
    """Returns compact interview metadata with safe legacy defaults for older sessions."""
    raw = session.get('interview_metadata')
    if isinstance(raw, dict):
        try:
            meta = InterviewSessionMetadata(**raw).model_dump()
            if session.get('interview_status'):
                meta['lifecycle_status'] = session.get('interview_status')
            return meta
        except Exception:
            pass

    questions = session.get('interview_questions')
    q_count = len(questions) if isinstance(questions, list) else 0
    status = session.get('interview_status') or (
        STATUS_COMPLETED if session.get('interview_score') is not None else STATUS_NOT_ATTEMPTED
    )
    return InterviewSessionMetadata(
        schema_version=INTERVIEW_SCHEMA_VERSION,
        interview_role=session.get('target_role') if q_count or status != STATUS_NOT_ATTEMPTED else None,
        configured_num_questions=q_count,
        lifecycle_status=status,
        legacy_session=True,
    ).model_dump()


def _update_interview_metadata_lifecycle(status, completed_at=None):
    raw = session.get('interview_metadata')
    if not isinstance(raw, dict):
        return
    updated = dict(raw)
    updated['lifecycle_status'] = status
    if completed_at is not None:
        updated['completed_at'] = completed_at
    elif status != STATUS_COMPLETED:
        updated.pop('completed_at', None)
    session['interview_metadata'] = updated


def mark_interview_failed():
    """Marks the interview stage as failed and invalidates downstream roadmap/report state."""
    session['interview_status'] = STATUS_FAILED
    _update_interview_metadata_lifecycle(STATUS_FAILED)
    invalidate_downstream_roadmap()
    session.modified = True


def save_interview_score(score):
    """Persists the measured interview score (preserving legitimate 0 scores)."""
    session['interview_score'] = _safe_int(score, 0)
    session['interview_status'] = STATUS_COMPLETED
    _update_interview_metadata_lifecycle(STATUS_COMPLETED, completed_at=time.time())
    session.pop('interview_unscored_count', None)
    session.pop('interview_partial_average', None)
    invalidate_downstream_roadmap()
    session.modified = True


def _is_question_set_eligible_for_official_score():
    """
    Phase 4C (INT-04): separates answering all questions from question-generation
    eligibility. Partial or fallback question sets stay usable as provisional
    practice sessions, never producing official scores or unlocking Roadmap.
    Legacy sessions without metadata or per-question fallback flags remain eligible.
    """
    questions = session.get('interview_questions')
    if isinstance(questions, list):
        for q in questions:
            if isinstance(q, dict) and (q.get('is_fallback') is True or q.get('is_partial') is True):
                return False

    raw_meta = session.get('interview_metadata')
    if isinstance(raw_meta, dict) and not raw_meta.get('legacy_session'):
        if raw_meta.get('eligible_for_official_score') is False:
            return False
        if raw_meta.get('questions_is_fallback') or raw_meta.get('questions_is_partial'):
            return False
        if raw_meta.get('generation_status') in (STATUS_FALLBACK, STATUS_FAILED, 'partial'):
            return False
    return True


def finalize_interview_score(results, expected_questions=None):
    """
    Averages valid per-answer scores (0-10 scale) into a 0-100 interview_score
    only after verifying the full Phase 4B completion invariant (INT-01) AND
    Phase 4C question-generation eligibility (INT-04):
    - expected question count > 0,
    - every required index in 0..expected_count-1 present exactly once,
    - no missing, duplicate, out-of-range, or invalid indexes,
    - zero unscored/fallback/failed entries remain, and
    - question set was validly AI-generated (not partial or fallback).

    Preserves legitimate 0 scores and all valid answer feedback. When
    `expected_questions` is omitted and `session['interview_questions']` is
    present, the session's configured question list is enforced strictly.
    """
    if expected_questions is None and 'interview_questions' in session:
        effective_expected = session.get('interview_questions')
    else:
        effective_expected = expected_questions

    check = check_interview_completion_invariant(results, expected_questions=effective_expected)
    scores = check['valid_scores']
    unscored_count = check['unscored_count']
    any_partial = check['any_partial']

    session['interview_scored_count'] = len(scores)
    session['interview_unscored_count'] = unscored_count

    if check['is_fully_complete']:
        average_out_of_10 = sum(scores) / len(scores)
        interview_score_percent = round(average_out_of_10 * 10)
        eligible = _is_question_set_eligible_for_official_score()
        if eligible:
            session['interview_is_partial'] = any_partial
            session['interview_is_provisional'] = False
            session.pop('interview_practice_score', None)
            save_interview_score(interview_score_percent)
            session['interview_scored_count'] = len(scores)
            session['interview_unscored_count'] = 0
        else:
            # All answers evaluated, but question set used fallback or partial generation:
            # preserve feedback & practice average honestly; keep official score None & Roadmap locked.
            session['interview_score'] = None
            session['interview_practice_score'] = interview_score_percent
            session['interview_partial_average'] = interview_score_percent
            session['interview_status'] = STATUS_PROVISIONAL
            session['interview_is_provisional'] = True
            session['interview_is_partial'] = True
            _update_interview_metadata_lifecycle(STATUS_PROVISIONAL, completed_at=time.time())
            invalidate_downstream_roadmap()
            session.modified = True
    elif check['expected_count'] <= 0:
        session['interview_score'] = None
        session.pop('interview_partial_average', None)
        session.pop('interview_practice_score', None)
        session['interview_is_provisional'] = False
        session['interview_status'] = STATUS_NOT_ATTEMPTED if not (results or []) else STATUS_FALLBACK
        session['interview_is_partial'] = False
        _update_interview_metadata_lifecycle(session['interview_status'])
        invalidate_downstream_roadmap()
        session.modified = True
    elif check['has_structural_gap']:
        # Missing, duplicate, or out-of-range question indexes: NEVER complete!
        session['interview_score'] = None
        session.pop('interview_practice_score', None)
        session['interview_is_provisional'] = False
        if scores:
            session['interview_partial_average'] = round((sum(scores) / len(scores)) * 10)
        else:
            session.pop('interview_partial_average', None)
        session['interview_status'] = STATUS_IN_PROGRESS
        session['interview_is_partial'] = bool(any_partial or scores)
        _update_interview_metadata_lifecycle(STATUS_IN_PROGRESS)
        invalidate_downstream_roadmap()
        session.modified = True
    elif scores and unscored_count > 0:
        # Mixed interview (all questions answered, at least one fallback/unscored):
        # preserve valid feedback and partial average, keep downstream locked.
        session['interview_score'] = None
        session.pop('interview_practice_score', None)
        session['interview_is_provisional'] = False
        session['interview_partial_average'] = round((sum(scores) / len(scores)) * 10)
        session['interview_status'] = STATUS_FALLBACK
        session['interview_is_partial'] = True
        _update_interview_metadata_lifecycle(STATUS_FALLBACK)
        invalidate_downstream_roadmap()
        session.modified = True
    else:
        session['interview_score'] = None
        session.pop('interview_partial_average', None)
        session.pop('interview_practice_score', None)
        session['interview_is_provisional'] = False
        session['interview_status'] = STATUS_FALLBACK
        session['interview_is_partial'] = False
        _update_interview_metadata_lifecycle(STATUS_FALLBACK)
        invalidate_downstream_roadmap()
        session.modified = True

    return check


def get_unscored_interview_indices():
    """Returns sorted canonical question indices inside session['interview_results'] that lack a valid score."""
    results = session.get('interview_results') or []
    expected = session.get('interview_questions') if 'interview_questions' in session else None
    check = check_interview_completion_invariant(results, expected_questions=expected)
    return check['unscored_indices']


def start_coding_session(problem, metadata=None):
    """
    Records a coding problem as in_progress, persists provenance metadata, clears
    ALL stale state from any prior attempt (including last_code/last_language),
    and invalidates downstream roadmap state.
    """
    session['active_problem'] = problem
    session['coding_status'] = STATUS_IN_PROGRESS
    if isinstance(metadata, dict):
        session['coding_metadata'] = dict(metadata)
    else:
        prob_dict = problem if isinstance(problem, dict) else {}
        is_fb = bool(prob_dict.get('is_fallback', False))
        is_pt = bool(prob_dict.get('is_partial', False))
        session['coding_metadata'] = {
            'problem_id': prob_dict.get('problem_id'),
            'role': session.get('target_role') or DEFAULT_ROLE,
            'difficulty': prob_dict.get('difficulty') or 'Medium',
            'provenance': prob_dict.get('provenance') or ('fallback' if is_fb else ('ai_partial' if is_pt else 'ai_generated')),
            'is_fallback': is_fb,
            'is_partial': is_pt,
            'eligible_for_official_score': not is_fb,
            'review_mode': 'static_review',
            'started_at': time.time(),
        }
    session.pop('coding_score', None)
    session.pop('last_review', None)
    session.pop('last_code', None)
    session.pop('last_language', None)
    session.pop('coding_is_partial', None)
    session.pop('coding_is_provisional', None)
    session.pop('coding_practice_score', None)
    invalidate_downstream_roadmap()
    session.modified = True


def is_coding_problem_eligible_for_official_score():
    """
    Phase 5B (COD-04): prevents fallback-generated generic problems (e.g. 'Two Sum')
    from earning an official coding score or unlocking downstream Roadmap.
    Legacy sessions without coding_metadata or is_fallback flags remain eligible.
    """
    problem = session.get('active_problem')
    if isinstance(problem, dict):
        if problem.get('is_fallback') is True or problem.get('provenance') == 'fallback':
            return False
    meta = session.get('coding_metadata')
    if isinstance(meta, dict):
        if meta.get('eligible_for_official_score') is False or meta.get('is_fallback') is True:
            return False
    return True


def save_coding_score(score):
    """Persists a verified coding assessment score (preserving legitimate 0 scores)."""
    session['coding_score'] = _safe_int(score, 0)
    session['coding_status'] = STATUS_COMPLETED
    invalidate_downstream_roadmap()
    session.modified = True


def save_coding_result(review_data, code, is_fallback=False, is_partial=False, score_is_fallback=False):
    """
    Persists code submission review results and synchronizes coding_score.
    - Fallback / score-defaulted / not_evaluable reviews are never stored as official scores.
    - Valid reviews of fallback-generated problems are saved as STATUS_PROVISIONAL
      (preserving practice feedback without unlocking Roadmap).
    """
    session['last_review'] = review_data
    session['last_code'] = code
    session['coding_is_partial'] = bool(is_partial)

    meta = session.get('coding_metadata')
    if isinstance(meta, dict):
        updated_meta = dict(meta)
        updated_meta['submitted_at'] = time.time()
        session['coding_metadata'] = updated_meta

    raw_total = review_data.get('total_score') if isinstance(review_data, dict) else None
    eval_status = review_data.get('evaluation_status') if isinstance(review_data, dict) else None
    invalid_total = (
        raw_total is None
        or isinstance(raw_total, bool)
        or not isinstance(raw_total, int)
        or raw_total < 0
        or raw_total > 100
        or eval_status in ('fallback', 'not_evaluable')
    )

    if is_fallback or score_is_fallback or invalid_total:
        session['coding_status'] = STATUS_FALLBACK
        session['coding_is_provisional'] = False
        session.pop('coding_practice_score', None)
        session.pop('coding_score', None)
        invalidate_downstream_roadmap()
        session.modified = True
    elif not is_coding_problem_eligible_for_official_score():
        session['coding_status'] = STATUS_PROVISIONAL
        session['coding_is_provisional'] = True
        session['coding_practice_score'] = _safe_int(raw_total, 0)
        session.pop('coding_score', None)
        invalidate_downstream_roadmap()
        session.modified = True
    else:
        session['coding_is_provisional'] = False
        session.pop('coding_practice_score', None)
        save_coding_score(raw_total)


def mark_coding_failed():
    """Marks the coding stage as failed and invalidates downstream roadmap/report state."""
    session['coding_status'] = STATUS_FAILED
    invalidate_downstream_roadmap()
    session.modified = True


def get_coding_score():
    """
    Single source of truth for the candidate's coding score.
    Returns None when coding has not been attempted, is in progress, failed,
    provisional (fallback problem), or produced only a fallback review.
    Preserves legitimate 0 scores.
    """
    status = session.get('coding_status')
    if status in (STATUS_NOT_ATTEMPTED, STATUS_IN_PROGRESS, STATUS_FAILED, STATUS_FALLBACK, STATUS_PROVISIONAL):
        return None
    if session.get('coding_is_provisional'):
        return None

    if 'coding_score' in session and session.get('coding_score') is not None:
        return _safe_int(session.get('coding_score'), None)

    last_review = session.get('last_review')
    if (
        isinstance(last_review, dict)
        and not last_review.get('is_fallback')
        and not last_review.get('score_is_fallback')
        and last_review.get('evaluation_status') not in ('fallback', 'not_evaluable')
        and isinstance(last_review.get('total_score'), int)
        and not isinstance(last_review.get('total_score'), bool)
    ):
        return _safe_int(last_review.get('total_score'), None)

    return None


def save_overall_readiness(score):
    """Persists the roadmap's overall_readiness % (preserving legitimate 0)."""
    session['overall_readiness'] = _safe_int(score, 0)
    session['roadmap_status'] = STATUS_COMPLETED
    session['roadmap_stale'] = False
    session.modified = True


def _has_preservable_roadmap():
    """
    True when the session holds a current, non-stale, non-fallback AI roadmap
    that must not be clobbered by a failed, malformed, or fallback regeneration.
    """
    return (
        session.get('roadmap_status') == STATUS_COMPLETED
        and not session.get('roadmap_stale')
        and not session.get('roadmap_is_fallback')
        and isinstance(session.get('roadmap_data'), dict)
        and session.get('overall_readiness') is not None
    )


def save_roadmap_result(roadmap_data, cache_key, is_fallback=False, is_partial=False, score_is_fallback=False):
    """
    Persists roadmap output and quality metadata.
    Preserves a prior valid, non-stale AI roadmap if replacement returns a
    fallback/unscored result, and never clears roadmap_stale on fallback.
    """
    if is_fallback or score_is_fallback:
        if _has_preservable_roadmap():
            return False
        session['roadmap_status'] = STATUS_FALLBACK
        session['roadmap_is_fallback'] = bool(is_fallback or score_is_fallback)
        session['roadmap_is_partial'] = bool(is_partial)
        session.pop('overall_readiness', None)
        session.pop('roadmap_data', None)
        session.pop('roadmap_cache_key', None)
        session.modified = True
        return True
    else:
        session['roadmap_stale'] = False
        session['roadmap_is_fallback'] = False
        session['roadmap_is_partial'] = bool(is_partial)
        session['roadmap_data'] = roadmap_data
        session['roadmap_cache_key'] = cache_key
        save_overall_readiness(roadmap_data.get('overall_readiness', 0))
        return True


def mark_roadmap_failed():
    """
    Marks roadmap generation as failed without fabricating readiness.
    Preserves a prior valid, non-stale AI roadmap on failed regeneration and
    keeps roadmap_stale intact when a stale roadmap fails to refresh.
    """
    if _has_preservable_roadmap():
        return False
    session['roadmap_status'] = STATUS_FAILED
    session.pop('overall_readiness', None)
    session.modified = True
    return True


def get_overall_readiness():
    """
    Single source of truth for roadmap readiness %.
    Returns None when ungenerated, stale, failed, or fallback. Preserves 0.
    """
    if session.get('roadmap_stale'):
        return None
    if session.get('roadmap_status') in (STATUS_NOT_ATTEMPTED, STATUS_IN_PROGRESS, STATUS_FAILED, STATUS_FALLBACK):
        return None
    return _safe_int(session.get('overall_readiness'), None)


def get_assessment_summary():
    """
    Centralized assessment state contract consumed uniformly across
    Dashboard, Interview, Coding, Roadmap, Career Coach, and Report.
    """
    target_role = session.get('target_role') or DEFAULT_ROLE

    # Resume status & scores
    raw_ats = _safe_int(session.get('ats_score'), None)
    resume_status = session.get('resume_status')
    if not resume_status:
        resume_status = STATUS_COMPLETED if raw_ats is not None else STATUS_NOT_ATTEMPTED

    ats_score = raw_ats if resume_status == STATUS_COMPLETED else None
    predicted_interview = (
        _safe_int(session.get('resume_predicted_interview_score'), None)
        if resume_status == STATUS_COMPLETED
        else None
    )

    # Actual mock interview status & score
    raw_interview = _safe_int(session.get('interview_score'), None)
    interview_status = session.get('interview_status')
    if not interview_status:
        interview_status = STATUS_COMPLETED if raw_interview is not None else STATUS_NOT_ATTEMPTED
    interview_score = raw_interview if interview_status == STATUS_COMPLETED else None

    # Coding status & score
    coding_score = get_coding_score()
    coding_status = session.get('coding_status')
    if not coding_status:
        coding_status = STATUS_COMPLETED if coding_score is not None else STATUS_NOT_ATTEMPTED

    # Roadmap status & readiness
    readiness = get_overall_readiness()
    roadmap_status = session.get('roadmap_status')
    if not roadmap_status:
        roadmap_status = STATUS_COMPLETED if readiness is not None else STATUS_NOT_ATTEMPTED

    # Deterministic aggregate score over completed official stages only
    completed_scores = [s for s in (ats_score, interview_score, coding_score) if s is not None]
    deterministic_aggregate_score = (
        round(sum(completed_scores) / len(completed_scores))
        if completed_scores
        else None
    )

    return {
        'target_role': target_role,
        'resume_status': resume_status,
        'resume_is_fallback': bool(session.get('resume_is_fallback', False)),
        'resume_is_partial': bool(session.get('resume_is_partial', False)),
        'resume_score_is_fallback': bool(session.get('resume_score_is_fallback', False)),
        'ats_score': ats_score,
        'resume_predicted_interview_score': predicted_interview,
        'interview_status': interview_status,
        'interview_is_partial': bool(session.get('interview_is_partial', False)),
        'interview_score': interview_score,
        'interview_scored_count': session.get('interview_scored_count'),
        'interview_unscored_count': session.get('interview_unscored_count', 0),
        'interview_partial_average': session.get('interview_partial_average'),
        'interview_is_provisional': bool(session.get('interview_is_provisional', False)),
        'interview_practice_score': session.get('interview_practice_score'),
        'interview_metadata': get_interview_metadata(),
        'coding_status': coding_status,
        'coding_is_partial': bool(session.get('coding_is_partial', False)),
        'coding_is_provisional': bool(session.get('coding_is_provisional', False)),
        'coding_practice_score': session.get('coding_practice_score'),
        'coding_metadata': session.get('coding_metadata'),
        'coding_score': coding_score,
        'deterministic_aggregate_score': deterministic_aggregate_score,
        'roadmap_status': roadmap_status,
        'roadmap_stale': bool(session.get('roadmap_stale', False)),
        'roadmap_is_fallback': bool(session.get('roadmap_is_fallback', False)),
        'roadmap_is_partial': bool(session.get('roadmap_is_partial', False)),
        'overall_readiness': readiness,
        'technical_skills': session.get('technical_skills', []),
        'missing_skills': session.get('missing_skills', []),
        'strengths': session.get('strengths', []),
        'candidate_summary': session.get('candidate_summary', ''),
        'improvements': session.get('improvements', []),
        'recommended_topics': session.get('recommended_topics', []),
        'suggestions': session.get('suggestions', []),
        'candidate_profile': session.get('candidate_profile'),
        'extraction_quality': session.get('extraction_quality'),
        'scoring_mode': session.get('scoring_mode'),
        'schema_version': session.get('schema_version'),
        'rubric_version': session.get('rubric_version'),
        'scoring_engine_version': session.get('scoring_engine_version'),
        'role_catalog_version': session.get('role_catalog_version'),
        'resume_assessment': session.get('resume_assessment'),
        'assessment_status': session.get('assessment_status'),
        'assessment_confidence': session.get('assessment_confidence'),
        'withheld_reason': session.get('withheld_reason'),
        'target_seniority': session.get('target_seniority') or session.get('uploaded_seniority') or 'unspecified',
        'jd_provided': bool(session.get('jd_provided', False)),
        'rejected_claims_count': int(session.get('rejected_claims_count') or 0),
        'profile_warnings': list(session.get('profile_warnings') or []),
        'resume_fact_corrections': session.get('resume_fact_corrections'),
        'resume_facts_reviewed_at': session.get('resume_facts_reviewed_at'),
        'resume_facts_confirmed': bool(session.get('resume_facts_confirmed', False)),
    }


def get_candidate_profile():
    """Returns candidate profile fields aligned with get_assessment_summary()."""
    return get_assessment_summary()


def _clean_skill_items(items):
    """Returns non-empty, non-placeholder candidate skill strings."""
    cleaned = []
    for item in (items or []):
        text = str(item).strip()
        if text and text.lower() != "not found":
            cleaned.append(text)
    return cleaned


def save_resume_fact_corrections(corrections_dict, confirmed=False):
    """
    Persists validated user review/correction overlay inside the current
    temporary session only. Never mutates `candidate_profile`, deterministic
    `ats_score`, or `resume_assessment`, and invalidates stale cached roadmaps.
    """
    session['resume_fact_corrections'] = dict(corrections_dict) if isinstance(corrections_dict, dict) else None
    updated_at = (corrections_dict or {}).get('updated_at') if isinstance(corrections_dict, dict) else None
    session['resume_facts_reviewed_at'] = updated_at
    session['resume_facts_confirmed'] = bool(confirmed)
    invalidate_downstream_roadmap()
    session.modified = True


def get_resume_fact_corrections():
    """Returns current session's resume fact correction overlay (or empty dict)."""
    raw = session.get('resume_fact_corrections')
    return dict(raw) if isinstance(raw, dict) else {}


def get_skills_summary():
    """
    Returns (skills, missing_skills) as comma-separated strings derived solely
    from the candidate's analyzed resume (and any active session-scoped user
    skill edits labeled separately by downstream context builders) without
    fabricating placeholder skills.
    """
    from schemas.resume_review import get_effective_skill_names

    profile = get_assessment_summary()
    corrections = profile.get('resume_fact_corrections')
    if isinstance(corrections, dict) and corrections.get('edits'):
        ext_skills, cor_skills = get_effective_skill_names(
            profile.get('candidate_profile'),
            corrections,
            fallback_skills=profile.get('technical_skills'),
        )
        detected = ext_skills + [s for s in cor_skills if s.lower() not in {e.lower() for e in ext_skills}]
    else:
        detected = _clean_skill_items(profile['technical_skills'])
    gaps = _clean_skill_items(profile['missing_skills'])

    skills = ", ".join(detected) if detected else "Not identified from resume analysis"
    missing = ", ".join(gaps) if gaps else "Not yet identified"

    return skills, missing


def get_workflow_state():
    """
    Authoritative server-side 6-state progressive workflow contract.

    State 1: Fresh session -> Upload only.
    State 2: Valid resume uploaded (pending/failed/fallback analysis) -> Upload + Dashboard.
    State 3: Resume analysis completed -> Dashboard + Interview + Coding unlocked.
    State 4: Exactly one of Interview or Coding completed -> completed preserved, Roadmap/Report locked.
    State 5: Both Interview and Coding completed -> Roadmap unlocked, Report locked.
    State 6: Roadmap generated (non-stale, non-fallback) -> Final Report unlocked.

    Genuine 0 scores count as completed; pending, failed, and unscored fallback results do not.
    """
    summary = get_assessment_summary()
    resume_uploaded = bool(session.get('uploaded_filename') or session.get('analyzed_filename'))

    assessment_status = summary.get('assessment_status')
    resume_completed = (
        summary['resume_status'] == STATUS_COMPLETED
        and not summary['resume_is_fallback']
        and not summary['resume_score_is_fallback']
        and summary['ats_score'] is not None
        and (assessment_status is None or assessment_status == 'completed')
    )
    interview_unscored_count = int(session.get('interview_unscored_count') or 0)
    interview_invariant_ok = True
    if 'interview_questions' in session:
        inv = check_interview_completion_invariant(
            session.get('interview_results') or [],
            expected_questions=session.get('interview_questions'),
        )
        interview_invariant_ok = inv['is_fully_complete']
    interview_completed = (
        summary['interview_status'] == STATUS_COMPLETED
        and not summary.get('interview_is_provisional', False)
        and summary['interview_score'] is not None
        and interview_unscored_count == 0
        and interview_invariant_ok
        and _is_question_set_eligible_for_official_score()
    )
    coding_completed = (
        summary['coding_status'] == STATUS_COMPLETED
        and not summary.get('coding_is_provisional', False)
        and summary['coding_score'] is not None
        and is_coding_problem_eligible_for_official_score()
    )

    dashboard_unlocked = resume_uploaded or summary['resume_status'] in (
        STATUS_IN_PROGRESS, STATUS_COMPLETED, STATUS_FAILED, STATUS_FALLBACK
    )
    interview_unlocked = resume_completed
    coding_unlocked = resume_completed
    roadmap_unlocked = resume_completed and interview_completed and coding_completed
    roadmap_completed = (
        roadmap_unlocked
        and summary['roadmap_status'] == STATUS_COMPLETED
        and not summary['roadmap_stale']
        and not summary['roadmap_is_fallback']
        and summary['overall_readiness'] is not None
    )
    report_unlocked = roadmap_unlocked and roadmap_completed
    coach_unlocked = report_unlocked

    if not dashboard_unlocked:
        state_number = 1
        next_action = {
            'stage': 'upload',
            'url': '/upload',
            'label': 'Upload Resume',
            'message': 'Upload a valid PDF resume to begin your personalized preparation.',
        }
    elif not resume_completed:
        state_number = 2
        if assessment_status == 'insufficient_context':
            msg = 'Add a job description for this custom role on the Upload page to calculate a complete match score.'
            next_action = {'stage': 'upload', 'url': '/upload', 'label': 'Add Job Description', 'message': msg}
        elif assessment_status == 'incomplete':
            msg = 'Resume analysis could not produce a complete verified score. Re-upload your PDF to retry.'
            next_action = {'stage': 'upload', 'url': '/upload', 'label': 'Re-upload Resume', 'message': msg}
        elif summary['resume_status'] == STATUS_FALLBACK:
            msg = 'Resume analysis used fallback defaults without an official score. Re-upload your PDF to retry.'
            next_action = {'stage': 'upload', 'url': '/upload', 'label': 'Re-upload Resume', 'message': msg}
        elif summary['resume_status'] == STATUS_FAILED:
            msg = 'Resume analysis failed. Re-upload your PDF to retry and unlock assessments.'
            next_action = {'stage': 'upload', 'url': '/upload', 'label': 'Re-upload Resume', 'message': msg}
        else:
            msg = 'Complete your resume analysis on the dashboard to unlock Interview and Coding.'
            next_action = {'stage': 'dashboard', 'url': '/dashboard', 'label': 'View Analysis Dashboard', 'message': msg}
    elif not interview_completed and not coding_completed:
        state_number = 3
        next_action = {
            'stage': 'interview',
            'url': '/interview',
            'label': 'Start Mock Interview',
            'message': 'Resume analysis complete! Complete the Mock Interview and Coding Challenge in either order.',
        }
    elif interview_completed and not coding_completed:
        state_number = 4
        next_action = {
            'stage': 'coding',
            'url': '/coding',
            'label': 'Complete Coding Challenge',
            'message': 'Mock Interview complete! Finish the Coding Challenge to unlock your personalized Roadmap.',
        }
    elif coding_completed and not interview_completed:
        state_number = 4
        next_action = {
            'stage': 'interview',
            'url': '/interview',
            'label': 'Complete Mock Interview',
            'message': 'Coding Challenge complete! Finish the Mock Interview to unlock your personalized Roadmap.',
        }
    elif not roadmap_completed:
        state_number = 5
        if summary['roadmap_stale']:
            msg = 'Your assessment results changed. Re-generate your roadmap to unlock the updated Final Report.'
        elif summary['roadmap_status'] == STATUS_FAILED:
            msg = 'Roadmap generation failed. Retry generating your roadmap to unlock the Final Report.'
        elif summary['roadmap_status'] == STATUS_FALLBACK:
            msg = 'Roadmap generation used fallback defaults. Retry generating your roadmap to unlock the Final Report.'
        else:
            msg = 'Both assessments complete! Generate your personalized 90-day roadmap to unlock the Final Report.'
        next_action = {'stage': 'roadmap', 'url': '/roadmap', 'label': 'Generate Career Roadmap', 'message': msg}
    else:
        state_number = 6
        next_action = {
            'stage': 'report',
            'url': '/report',
            'label': 'View & Print Final Report',
            'message': 'All assessments and your roadmap are complete. Your Final Report is ready.',
        }

    # Clear prerequisite explanations for every locked module
    dashboard_reason = "" if dashboard_unlocked else "Please upload and analyze your resume first."
    if interview_unlocked:
        interview_reason = ""
    elif dashboard_unlocked:
        interview_reason = "Complete your resume analysis on the dashboard before starting the mock interview."
    else:
        interview_reason = "Upload and analyze your resume first to unlock the mock interview."

    if coding_unlocked:
        coding_reason = ""
    elif dashboard_unlocked:
        coding_reason = "Complete your resume analysis on the dashboard before starting the coding challenge."
    else:
        coding_reason = "Upload and analyze your resume first to unlock the coding challenge."

    if roadmap_unlocked:
        roadmap_reason = ""
    elif not dashboard_unlocked:
        roadmap_reason = "Upload and analyze your resume, then complete both the mock interview and coding challenge to unlock your roadmap."
    elif not resume_completed:
        roadmap_reason = "Complete your resume analysis, mock interview, and coding challenge to unlock your roadmap."
    elif not interview_completed and not coding_completed:
        roadmap_reason = "Complete both assessments to unlock your roadmap."
    elif not interview_completed:
        roadmap_reason = "Complete the mock interview to unlock your roadmap."
    else:
        roadmap_reason = "Complete the coding challenge to unlock your roadmap."

    if report_unlocked:
        report_reason = ""
    elif not roadmap_unlocked:
        report_reason = f"{roadmap_reason} Then generate your roadmap to unlock your report."
    elif summary['roadmap_stale']:
        report_reason = "Your assessments changed. Re-generate your roadmap to unlock your updated report."
    elif summary['roadmap_status'] == STATUS_FAILED:
        report_reason = "Roadmap generation failed. Retry generating your roadmap to unlock your report."
    elif summary['roadmap_status'] == STATUS_FALLBACK:
        report_reason = "The roadmap used fallback defaults without an official readiness score. Retry generating your roadmap to unlock your report."
    else:
        report_reason = "Generate your roadmap to unlock your report."

    if coach_unlocked:
        coach_reason = ""
    elif not roadmap_unlocked:
        coach_reason = f"{roadmap_reason} Then generate your roadmap to unlock the AI Career Coach."
    elif summary['roadmap_stale']:
        coach_reason = "Your assessments changed. Re-generate your roadmap to unlock the AI Career Coach."
    elif summary['roadmap_status'] == STATUS_FAILED:
        coach_reason = "Roadmap generation failed. Retry generating your roadmap to unlock the AI Career Coach."
    elif summary['roadmap_status'] == STATUS_FALLBACK:
        coach_reason = "The roadmap used fallback defaults without an official readiness score. Retry generating your roadmap to unlock the AI Career Coach."
    else:
        coach_reason = "Generate your roadmap to unlock the AI Career Coach."

    return {
        'state_number': state_number,
        'resume_uploaded': resume_uploaded,
        'resume_completed': resume_completed,
        'interview_completed': interview_completed,
        'coding_completed': coding_completed,
        'roadmap_completed': roadmap_completed,
        'dashboard_unlocked': dashboard_unlocked,
        'interview_unlocked': interview_unlocked,
        'coding_unlocked': coding_unlocked,
        'roadmap_unlocked': roadmap_unlocked,
        'report_unlocked': report_unlocked,
        'coach_unlocked': coach_unlocked,
        'next_action': next_action,
        'lock_reasons': {
            'dashboard': dashboard_reason,
            'interview': interview_reason,
            'coding': coding_reason,
            'roadmap': roadmap_reason,
            'report': report_reason,
            'coach': coach_reason,
        },
    }


def get_stage_access(stage):
    """
    Returns (allowed, redirect_url, reason) for a pipeline stage using the
    authoritative server-side workflow state.
    """
    wf = get_workflow_state()
    reasons = wf['lock_reasons']

    if stage == 'dashboard':
        return wf['dashboard_unlocked'], '/upload', reasons['dashboard']

    if stage in ('interview', 'coding'):
        allowed = wf[f'{stage}_unlocked']
        target = '/dashboard' if wf['dashboard_unlocked'] else '/upload'
        return allowed, target, reasons[stage]

    if stage == 'roadmap':
        if wf['roadmap_unlocked']:
            return True, '', ''
        if not wf['dashboard_unlocked']:
            return False, '/upload', reasons['roadmap']
        if not wf['resume_completed']:
            return False, '/dashboard', reasons['roadmap']
        if not wf['interview_completed'] and not wf['coding_completed']:
            return False, '/dashboard', reasons['roadmap']
        if not wf['interview_completed']:
            return False, '/interview', reasons['roadmap']
        return False, '/coding', reasons['roadmap']

    if stage in ('report', 'coach'):
        allowed = wf['report_unlocked'] if stage == 'report' else wf['coach_unlocked']
        if allowed:
            return True, '', ''
        if wf['roadmap_unlocked']:
            return False, '/roadmap', reasons[stage]
        _, target, _ = get_stage_access('roadmap')
        return False, target, reasons[stage]

    return False, '/upload', 'Please upload and analyze your resume first.'


def _parse_iso_timestamp(raw_value):
    """Parses an ISO-8601 UTC/offset timestamp into epoch seconds, or None."""
    if not isinstance(raw_value, str) or not raw_value.strip():
        return None
    try:
        cleaned = raw_value.strip()
        if cleaned.endswith("Z"):
            cleaned = cleaned[:-1] + "+00:00"
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except (TypeError, ValueError):
        return None


def _extract_session_start_ts(data):
    """Returns the earliest authoritative session lifecycle timestamp from a session mapping."""
    if not isinstance(data, dict):
        return None
    candidates = []
    for key in ('session_started_at', 'pipeline_start_time'):
        val = data.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool) and val > 0:
            candidates.append(float(val))
    planner_state = data.get('planner_state')
    if isinstance(planner_state, dict):
        created_ts = _parse_iso_timestamp(planner_state.get('created_at'))
        if created_ts is not None and created_ts > 0:
            candidates.append(created_ts)
    return min(candidates) if candidates else None


def ensure_session_started_at():
    """
    Stamps a 24-hour lifecycle timestamp on any non-empty session lacking one
    (resume-based, planner-only, coding/interview-only, or CSRF-initialized).
    Never populates empty anonymous sessions so cookie-less GET / hits do not
    create disk session files.
    """
    if len(session) == 0:
        return None
    existing = _extract_session_start_ts(dict(session))
    if existing is not None:
        if 'session_started_at' not in session:
            session['session_started_at'] = existing
            session.modified = True
        return existing
    now = time.time()
    session['session_started_at'] = now
    session.modified = True
    return now


def has_active_opportunity_session():
    """
    Read-only indicator of whether the current session holds active opportunity
    state (uploaded resume, assessments, AI roadmap, or planner state).
    Never mutates session data.
    """
    if session.get('uploaded_filename') or session.get('analyzed_filename'):
        return True
    if session.get('planner_state'):
        return True
    for key in (
        'interview_questions', 'interview_status', 'active_problem',
        'coding_status', 'roadmap_data', 'roadmap_status', 'ats_score',
    ):
        val = session.get(key)
        if val and val != STATUS_NOT_ATTEMPTED:
            return True
    return False


def _delete_current_server_session_file(sid):
    """Deletes the active server-side session file via Flask-Session's supported API."""
    if not sid or not has_app_context():
        return False
    iface = getattr(current_app, 'session_interface', None)
    if iface is None or not hasattr(iface, '_delete_session') or not hasattr(iface, '_get_store_id'):
        return False
    try:
        store_id = iface._get_store_id(sid)
        iface._delete_session(store_id)
        return True
    except Exception:
        return False


def delete_current_session_data():
    """
    Explicitly deletes the current anonymous session's application-controlled
    server data without affecting any other user or performing global clears:
    1. Revokes job_owner_token & cancels pending/running jobs for this owner.
    2. Evicts ONLY this owner's entries from resume_cache.
    3. Deletes this session's inactive temporary resume PDF safely.
    4. Clears all Flask session keys (including planner_state).
    5. Deletes the server-side flask_session/ file and marks session modified
       so Flask-Session removes the old session cookie.
    """
    old_sid = getattr(session, 'sid', None)
    old_owner = session.get('job_owner_token')
    old_filename = session.get('uploaded_filename') or session.get('analyzed_filename')
    had_resume = bool(old_filename)
    had_owner = bool(old_owner)

    cancelled_jobs = 0
    evicted_cache = 0
    pdf_deleted = False

    if old_owner:
        try:
            from utils.job_manager import JobManager
            cancel_summary = JobManager.cancel_jobs_for_owner(old_owner)
            cancelled_jobs = len(cancel_summary.get('cancelled_ids') or []) + int(
                cancel_summary.get('deleted_job_files') or 0
            )
        except Exception:
            pass
        try:
            from agents.resume.resume_agent import evict_resume_cache_for_owner
            evicted_cache = evict_resume_cache_for_owner(old_owner)
        except Exception:
            pass

    if old_filename and has_app_context():
        try:
            from utils.file_validator import delete_resume_if_inactive
            pdf_deleted = bool(delete_resume_if_inactive(current_app.config.get('UPLOAD_FOLDER'), old_filename))
        except Exception:
            pass

    session.clear()
    session_file_deleted = _delete_current_server_session_file(old_sid)
    session.modified = True

    logging.info(
        "session_cleared had_resume=%s had_owner=%s cancelled_jobs=%d evicted_cache=%d pdf_deleted=%s",
        had_resume,
        had_owner,
        cancelled_jobs,
        evicted_cache,
        pdf_deleted,
    )
    return {
        'cancelled_jobs': cancelled_jobs,
        'evicted_cache': evicted_cache,
        'pdf_deleted': pdf_deleted,
        'session_file_deleted': session_file_deleted,
    }


def check_session_expiration(max_age_seconds=SESSION_LIFETIME_SECONDS):
    """
    Consistent 24-hour session expiration across resume-based, planner-only,
    and anonymous sessions. Clears expired state, deletes server-side session
    file, revokes background jobs, evicts owner cache, and deletes inactive PDF.
    """
    if len(session) == 0:
        return False
    start_ts = _extract_session_start_ts(dict(session))
    if start_ts is not None and (time.time() - start_ts) > max_age_seconds:
        delete_current_session_data()
        return True
    ensure_session_started_at()
    return False


def clear_pipeline_state(include_planner=True):
    """
    Clears every opportunity-specific session key (including planner_state by
    default) to start a fresh preparation opportunity cleanly with a fresh
    24-hour lifecycle timestamp.
    """
    keys_to_clear = [
        'target_role', 'ats_score', 'resume_predicted_interview_score',
        'resume_status', 'resume_is_fallback', 'resume_is_partial',
        'resume_score_is_fallback', 'resume_missing_fields',
        'candidate_profile', 'extraction_quality', 'scoring_mode',
        'schema_version', 'rubric_version', 'scoring_engine_version', 'role_catalog_version',
        'resume_assessment', 'assessment_status', 'assessment_confidence', 'withheld_reason',
        'target_seniority', 'jd_provided', 'uploaded_jd',
        'rejected_claims_count', 'profile_warnings',
        'resume_fact_corrections', 'resume_facts_reviewed_at', 'resume_facts_confirmed',
        'uploaded_seniority',
        'interview_score', 'interview_status', 'interview_is_partial',
        'interview_is_provisional', 'interview_practice_score',
        'interview_scored_count', 'interview_unscored_count', 'interview_partial_average',
        'technical_skills', 'missing_skills', 'strengths', 'candidate_summary',
        'improvements', 'recommended_topics', 'suggestions',
        'analyzed_filename', 'analyzed_role',
        'uploaded_filename', 'uploaded_role', 'active_job_id', 'active_job_role',
        'job_owner_token', 'last_language',
        'interview_questions', 'current_q_index', 'interview_results', 'interview_followups', 'interview_metadata',
        'active_problem', 'last_review', 'last_code',
        'coding_score', 'coding_status', 'coding_is_partial',
        'coding_is_provisional', 'coding_practice_score', 'coding_metadata',
        'overall_readiness', 'roadmap_status', 'roadmap_stale',
        'roadmap_data', 'roadmap_cache_key', 'roadmap_is_fallback', 'roadmap_is_partial',
        'pipeline_start_time', 'session_started_at',
    ]
    if include_planner:
        keys_to_clear.append('planner_state')

    for key in keys_to_clear:
        session.pop(key, None)

    now = time.time()
    session['pipeline_start_time'] = now
    session['session_started_at'] = now
    session.modified = True


def _inspect_session_file_expired(filepath, serializer, now, max_age_seconds):
    """
    Returns (should_delete, reason) for a recognized 64-hex CacheLib session file.
    Handles expired CacheLib header timestamp, expired app lifecycle timestamp
    (session_started_at / pipeline_start_time / planner_state.created_at),
    missing-timestamp mtime expiry, and corrupted files safely.
    """
    try:
        st = os.lstat(filepath)
    except OSError:
        return False, None
    file_mtime = st.st_mtime

    try:
        with open(filepath, 'rb') as fh:
            header = fh.read(4)
            if len(header) < 4:
                return True, 'corrupt_header'
            pickle_time = struct.unpack('I', header)[0]
            if pickle_time != 0 and pickle_time < now:
                return True, 'ttl_expired'
            if serializer is not None:
                data = serializer.load(fh)
            else:
                return (now - file_mtime) > max_age_seconds, 'mtime_fallback'
    except Exception:
        return True, 'corrupt_payload'

    if not isinstance(data, dict):
        return True, 'corrupt_type'

    start_ts = _extract_session_start_ts(data)
    if start_ts is not None:
        if (now - start_ts) > max_age_seconds:
            return True, 'session_expired'
        return False, None

    if (now - file_mtime) > max_age_seconds:
        return True, 'missing_timestamp_expired'
    return False, None


def cleanup_expired_session_files(
    app_or_dir,
    max_age_seconds=SESSION_LIFETIME_SECONDS,
    max_entries=2000,
    stale_tmp_seconds=SESSION_STALE_TMP_SECONDS,
):
    """
    Non-blocking, symlink-proof periodic cleanup for recognized Flask-Session
    FileSystemCache files.

    - Recognizes ONLY exact 64-char lowercase hex session files (skipping
      CacheLib's `__wz_cache_count` management hash) and stale `*.__wz_cache`
      temp transaction files.
    - Rejects symlinks and enforces canonical directory containment.
    - Skips unrelated files and active valid sessions.
    - Bounded per sweep (`max_entries`) and safe under concurrent invocations.
    """
    result = {
        'scanned': 0,
        'removed': 0,
        'removed_tmp': 0,
        'skipped_symlinks': 0,
        'skipped_unrelated': 0,
        'skipped_busy': False,
    }
    if not _session_sweep_lock.acquire(blocking=False):
        result['skipped_busy'] = True
        return result

    try:
        cache = None
        if isinstance(app_or_dir, (str, os.PathLike)):
            session_dir = os.fspath(app_or_dir)
        else:
            session_dir = app_or_dir.config.get('SESSION_FILE_DIR')
            iface = getattr(app_or_dir, 'session_interface', None)
            cache = getattr(iface, 'cache', None)

        if not session_dir or os.path.islink(session_dir) or not os.path.isdir(session_dir):
            return result

        session_dir_real = os.path.realpath(session_dir)
        mgmt_hash = _SESSION_COUNT_FILE_HASH
        serializer = None
        if cache is not None:
            serializer = getattr(cache, 'serializer', None)
            try:
                mgmt_hash = os.path.basename(cache._get_filename(cache._fs_count_file))
            except Exception:
                mgmt_hash = _SESSION_COUNT_FILE_HASH

        now = time.time()
        removed_sessions = 0

        with os.scandir(session_dir_real) as entries:
            for entry in entries:
                if result['scanned'] >= max_entries:
                    break
                name = entry.name
                result['scanned'] += 1

                if name == mgmt_hash:
                    continue

                is_session_hash = bool(_SESSION_FILE_HASH_RE.match(name))
                is_tmp_file = name.endswith('.__wz_cache')
                if not is_session_hash and not is_tmp_file:
                    result['skipped_unrelated'] += 1
                    continue

                candidate = os.path.join(session_dir_real, name)
                if os.path.islink(candidate):
                    result['skipped_symlinks'] += 1
                    continue
                candidate_real = os.path.realpath(candidate)
                try:
                    if (
                        os.path.commonpath([session_dir_real, candidate_real]) != session_dir_real
                        or os.path.dirname(candidate_real) != session_dir_real
                    ):
                        result['skipped_symlinks'] += 1
                        continue
                except ValueError:
                    result['skipped_symlinks'] += 1
                    continue

                try:
                    if not os.path.isfile(candidate_real):
                        continue
                except OSError:
                    continue

                if is_tmp_file:
                    try:
                        if (now - os.path.getmtime(candidate_real)) > stale_tmp_seconds:
                            os.remove(candidate_real)
                            result['removed_tmp'] += 1
                    except OSError:
                        pass
                    continue

                should_delete, _ = _inspect_session_file_expired(
                    candidate_real, serializer, now, max_age_seconds
                )
                if should_delete:
                    try:
                        os.remove(candidate_real)
                        removed_sessions += 1
                        result['removed'] += 1
                    except OSError:
                        pass

        if removed_sessions > 0 and cache is not None:
            try:
                remaining = max(0, (cache._file_count or 0) - removed_sessions)
                cache._update_count(value=remaining)
            except Exception:
                pass

        return result
    finally:
        _session_sweep_lock.release()


def register_uploaded_resume(filename, target_role):
    """Binds a validated uploaded resume filename and job owner token to the active session."""
    session['uploaded_filename'] = filename
    session['uploaded_role'] = target_role
    session['resume_status'] = STATUS_IN_PROGRESS
    session.pop('active_job_id', None)
    session.pop('active_job_role', None)
    if not session.get('job_owner_token'):
        session['job_owner_token'] = secrets.token_hex(16)
    session.modified = True


def owns_resume_file(filename):
    """True when the current session uploaded the given resume filename."""
    return bool(filename and session.get('uploaded_filename') == filename)


def get_or_create_job_owner_token():
    """Returns a per-session secret token used to bind background jobs to this session."""
    token = session.get('job_owner_token')
    if not token:
        token = secrets.token_hex(16)
        session['job_owner_token'] = token
        session.modified = True
    return token


def register_active_job(job_id, role=None):
    """Binds the active background dashboard analysis job ID (and role) to the current session."""
    session['active_job_id'] = job_id
    if role is not None:
        session['active_job_role'] = role
    session['resume_status'] = STATUS_IN_PROGRESS
    session.modified = True


def owns_job(job_id):
    """True when the given job_id is the active job initiated by the current session."""
    return bool(job_id and session.get('active_job_id') == job_id)