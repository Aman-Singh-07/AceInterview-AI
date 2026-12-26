"""
Centralized session state management for AceInterview AI.

Every stage of the pipeline (Resume -> Interview -> Coding -> Roadmap -> Report)
reads and writes candidate state through THIS module so statuses, legitimate
zero scores, fallback flags, and downstream invalidation stay consistent across
all pages.
"""

from contextlib import contextmanager
import secrets
import threading
import time
from flask import session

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

STATUS_NOT_ATTEMPTED = "not_attempted"
STATUS_IN_PROGRESS = "in_progress"
STATUS_COMPLETED = "completed"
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


def start_interview_session(questions):
    """Initializes an in-progress interview session and invalidates stale downstream state."""
    session['interview_questions'] = questions
    session['current_q_index'] = 0
    session['interview_results'] = []
    session['interview_status'] = STATUS_IN_PROGRESS
    session.pop('interview_score', None)
    session.pop('interview_is_partial', None)
    session.pop('interview_scored_count', None)
    session.pop('interview_unscored_count', None)
    session.pop('interview_partial_average', None)
    invalidate_downstream_roadmap()
    session.modified = True


def mark_interview_failed():
    """Marks the interview stage as failed and invalidates downstream roadmap/report state."""
    session['interview_status'] = STATUS_FAILED
    invalidate_downstream_roadmap()
    session.modified = True


def save_interview_score(score):
    """Persists the measured interview score (preserving legitimate 0 scores)."""
    session['interview_score'] = _safe_int(score, 0)
    session['interview_status'] = STATUS_COMPLETED
    session.pop('interview_unscored_count', None)
    session.pop('interview_partial_average', None)
    invalidate_downstream_roadmap()
    session.modified = True


def finalize_interview_score(results):
    """
    Averages valid per-answer scores (0-10 scale) into a 0-100 interview_score.
    Preserves legitimate 0 scores and preserves all valid answer feedback.

    When EVERY entry has a valid score, computes round(sum/len * 10) and marks
    the interview completed. When ANY entry failed, fell back, or lacked a valid
    score, the interview is NOT marked completed (official interview_score stays
    None), while scored-only stats are preserved transparently for recovery/retry.
    """
    scores = []
    any_partial = False
    unscored_count = 0
    for entry in (results or []):
        feedback = entry.get('feedback') if isinstance(entry, dict) else {}
        if not isinstance(feedback, dict):
            feedback = {}
        if (
            not isinstance(entry, dict)
            or entry.get('is_fallback')
            or entry.get('score_is_fallback')
            or entry.get('evaluation_failed')
            or feedback.get('is_fallback')
            or feedback.get('score_is_fallback')
            or 'score' not in feedback
            or feedback.get('score') is None
            or isinstance(feedback.get('score'), bool)
        ):
            unscored_count += 1
            continue
        try:
            val = float(feedback.get('score'))
        except (TypeError, ValueError):
            unscored_count += 1
            continue
        if not (0.0 <= val <= 10.0):
            unscored_count += 1
            continue
        if entry.get('is_partial') or feedback.get('is_partial'):
            any_partial = True
        scores.append(val)

    session['interview_scored_count'] = len(scores)
    session['interview_unscored_count'] = unscored_count

    if scores and unscored_count == 0:
        average_out_of_10 = sum(scores) / len(scores)
        interview_score_percent = round(average_out_of_10 * 10)
        session['interview_is_partial'] = any_partial
        save_interview_score(interview_score_percent)
        session['interview_scored_count'] = len(scores)
        session['interview_unscored_count'] = 0
    elif scores and unscored_count > 0:
        # Mixed interview: preserve valid feedback and partial average for transparency,
        # but do NOT mark completed or unlock downstream Roadmap/Report.
        session['interview_score'] = None
        session['interview_partial_average'] = round((sum(scores) / len(scores)) * 10)
        session['interview_status'] = STATUS_FALLBACK
        session['interview_is_partial'] = True
        invalidate_downstream_roadmap()
        session.modified = True
    else:
        session['interview_score'] = None
        session.pop('interview_partial_average', None)
        session['interview_status'] = STATUS_FALLBACK
        session['interview_is_partial'] = False
        invalidate_downstream_roadmap()
        session.modified = True


def get_unscored_interview_indices():
    """Returns indices inside session['interview_results'] that fell back or lack a valid score."""
    indices = []
    for idx, entry in enumerate(session.get('interview_results') or []):
        feedback = entry.get('feedback') if isinstance(entry, dict) else {}
        if not isinstance(feedback, dict):
            feedback = {}
        is_bad = (
            not isinstance(entry, dict)
            or entry.get('is_fallback')
            or entry.get('score_is_fallback')
            or entry.get('evaluation_failed')
            or feedback.get('is_fallback')
            or feedback.get('score_is_fallback')
            or 'score' not in feedback
            or feedback.get('score') is None
            or isinstance(feedback.get('score'), bool)
        )
        if not is_bad:
            try:
                val = float(feedback.get('score'))
                is_bad = not (0.0 <= val <= 10.0)
            except (TypeError, ValueError):
                is_bad = True
        if is_bad:
            indices.append(idx)
    return indices


def start_coding_session(problem):
    """Records a newly generated coding problem as in_progress and clears stale review state."""
    session['active_problem'] = problem
    session['coding_status'] = STATUS_IN_PROGRESS
    session.pop('coding_score', None)
    session.pop('last_review', None)
    session.pop('coding_is_partial', None)
    invalidate_downstream_roadmap()
    session.modified = True


def save_coding_score(score):
    """Persists a verified coding assessment score (preserving legitimate 0 scores)."""
    session['coding_score'] = _safe_int(score, 0)
    session['coding_status'] = STATUS_COMPLETED
    invalidate_downstream_roadmap()
    session.modified = True


def save_coding_result(review_data, code, is_fallback=False, is_partial=False, score_is_fallback=False):
    """
    Persists code submission review results and synchronizes coding_score.
    Full fallback or score-defaulted results are flagged and never stored as official coding scores.
    """
    session['last_review'] = review_data
    session['last_code'] = code
    session['coding_is_partial'] = bool(is_partial)

    if is_fallback or score_is_fallback:
        session['coding_status'] = STATUS_FALLBACK
        session.pop('coding_score', None)
        invalidate_downstream_roadmap()
        session.modified = True
    else:
        save_coding_score(review_data.get('total_score', 0))


def mark_coding_failed():
    """Marks the coding stage as failed and invalidates downstream roadmap/report state."""
    session['coding_status'] = STATUS_FAILED
    invalidate_downstream_roadmap()
    session.modified = True


def get_coding_score():
    """
    Single source of truth for the candidate's coding score.
    Returns None when coding has not been attempted, is in progress, failed,
    or produced only a fallback result. Preserves legitimate 0 scores.
    """
    status = session.get('coding_status')
    if status in (STATUS_NOT_ATTEMPTED, STATUS_IN_PROGRESS, STATUS_FAILED, STATUS_FALLBACK):
        return None

    if 'coding_score' in session and session.get('coding_score') is not None:
        return _safe_int(session.get('coding_score'), None)

    last_review = session.get('last_review')
    if isinstance(last_review, dict) and not last_review.get('is_fallback'):
        return _safe_int(last_review.get('total_score'), None)

    return None


def save_overall_readiness(score):
    """Persists the roadmap's overall_readiness % (preserving legitimate 0)."""
    session['overall_readiness'] = _safe_int(score, 0)
    session['roadmap_status'] = STATUS_COMPLETED
    session['roadmap_stale'] = False
    session.modified = True


def save_roadmap_result(roadmap_data, cache_key, is_fallback=False, is_partial=False, score_is_fallback=False):
    """Persists roadmap output and quality metadata."""
    session['roadmap_stale'] = False
    if is_fallback or score_is_fallback:
        session['roadmap_status'] = STATUS_FALLBACK
        session['roadmap_is_fallback'] = bool(is_fallback or score_is_fallback)
        session['roadmap_is_partial'] = bool(is_partial)
        session.pop('overall_readiness', None)
        session.pop('roadmap_data', None)
        session.pop('roadmap_cache_key', None)
        session.modified = True
    else:
        session['roadmap_is_fallback'] = False
        session['roadmap_is_partial'] = bool(is_partial)
        session['roadmap_data'] = roadmap_data
        session['roadmap_cache_key'] = cache_key
        save_overall_readiness(roadmap_data.get('overall_readiness', 0))


def mark_roadmap_failed():
    """Marks roadmap generation as failed without fabricating readiness."""
    session['roadmap_status'] = STATUS_FAILED
    session.pop('overall_readiness', None)
    session.modified = True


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
        'coding_status': coding_status,
        'coding_is_partial': bool(session.get('coding_is_partial', False)),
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


def get_skills_summary():
    """
    Returns (skills, missing_skills) as comma-separated strings derived solely
    from the candidate's analyzed resume without fabricating placeholder skills.
    """
    profile = get_assessment_summary()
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
    interview_completed = (
        summary['interview_status'] == STATUS_COMPLETED
        and summary['interview_score'] is not None
        and interview_unscored_count == 0
    )
    coding_completed = (
        summary['coding_status'] == STATUS_COMPLETED
        and summary['coding_score'] is not None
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


def check_session_expiration():
    """
    Basic session expiration strategy. If the pipeline state is older than
    24 hours, clears it (and removes any inactive retained temporary PDF).
    """
    start_time = session.get('pipeline_start_time')
    if start_time:
        if time.time() - start_time > 86400:
            old_filename = session.get('uploaded_filename')
            clear_pipeline_state()
            if old_filename:
                try:
                    from flask import has_app_context, current_app
                    if has_app_context():
                        from utils.file_validator import delete_resume_if_inactive
                        delete_resume_if_inactive(current_app.config.get('UPLOAD_FOLDER'), old_filename)
                except Exception:
                    pass


def clear_pipeline_state():
    """
    Clears every pipeline-related session key to start a fresh upload cleanly,
    preventing stale data from contaminating the new run.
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
        'uploaded_seniority',
        'interview_score', 'interview_status', 'interview_is_partial',
        'interview_scored_count', 'interview_unscored_count', 'interview_partial_average',
        'technical_skills', 'missing_skills', 'strengths', 'candidate_summary',
        'improvements', 'recommended_topics', 'suggestions',
        'analyzed_filename', 'analyzed_role',
        'uploaded_filename', 'uploaded_role', 'active_job_id', 'active_job_role',
        'job_owner_token', 'last_language',
        'interview_questions', 'current_q_index', 'interview_results',
        'active_problem', 'last_review', 'last_code',
        'coding_score', 'coding_status', 'coding_is_partial',
        'overall_readiness', 'roadmap_status', 'roadmap_stale',
        'roadmap_data', 'roadmap_cache_key', 'roadmap_is_fallback', 'roadmap_is_partial',
        'pipeline_start_time',
    ]
    for key in keys_to_clear:
        session.pop(key, None)

    session['pipeline_start_time'] = time.time()
    session.modified = True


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