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
    """
    quality = formatted_data.get('quality', 'valid')
    is_fallback = bool(formatted_data.get('is_fallback', False) or quality == 'fallback')
    is_partial = bool(formatted_data.get('is_partial', False) or quality == 'partial')
    score_is_fallback = bool(formatted_data.get('score_is_fallback', False) or is_fallback)
    missing_fields = set(formatted_data.get('missing_fields') or [])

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

    if is_fallback:
        session['resume_status'] = STATUS_FALLBACK
        session['ats_score'] = None
        session['resume_predicted_interview_score'] = None
    else:
        session['resume_status'] = STATUS_COMPLETED
        session['ats_score'] = (
            None
            if 'ats_score' in missing_fields or score_is_fallback
            else _safe_int(formatted_data.get('ats_score'), None)
        )
        session['resume_predicted_interview_score'] = (
            None
            if 'interview_score' in missing_fields or score_is_fallback
            else _safe_int(formatted_data.get('interview_score'), None)
        )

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
    }


def start_interview_session(questions):
    """Initializes an in-progress interview session and invalidates stale downstream state."""
    session['interview_questions'] = questions
    session['current_q_index'] = 0
    session['interview_results'] = []
    session['interview_status'] = STATUS_IN_PROGRESS
    session.pop('interview_score', None)
    session.pop('interview_is_partial', None)
    invalidate_downstream_roadmap()
    session.modified = True


def mark_interview_failed():
    """Marks the interview stage as failed without overwriting valid prior scores unless active."""
    session['interview_status'] = STATUS_FAILED
    session.modified = True


def save_interview_score(score):
    """Persists the measured interview score (preserving legitimate 0 scores)."""
    session['interview_score'] = _safe_int(score, 0)
    session['interview_status'] = STATUS_COMPLETED
    invalidate_downstream_roadmap()
    session.modified = True


def finalize_interview_score(results):
    """
    Averages non-fallback per-answer scores (0-10 scale) into a 0-100 interview_score.
    Preserves legitimate 0 scores; if all evaluations were fallback defaults,
    marks the interview as 'fallback' without persisting a fabricated score.
    """
    scores = []
    any_partial = False
    for entry in results:
        feedback = entry.get('feedback', {})
        if (
            entry.get('is_fallback')
            or entry.get('score_is_fallback')
            or feedback.get('is_fallback')
            or feedback.get('score_is_fallback')
        ):
            continue
        if entry.get('is_partial') or feedback.get('is_partial'):
            any_partial = True
        raw_score = feedback.get('score', 0)
        if isinstance(raw_score, bool):
            continue
        try:
            val = float(raw_score)
            scores.append(max(0.0, min(10.0, val)))
        except (TypeError, ValueError):
            continue

    if scores:
        average_out_of_10 = sum(scores) / len(scores)
        interview_score_percent = round(average_out_of_10 * 10)
        session['interview_is_partial'] = any_partial
        save_interview_score(interview_score_percent)
    else:
        session['interview_score'] = None
        session['interview_status'] = STATUS_FALLBACK
        session['interview_is_partial'] = False
        invalidate_downstream_roadmap()
        session.modified = True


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
    """Persists a verified IBM BOB coding score (preserving legitimate 0 scores)."""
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
    """Marks the coding stage as failed."""
    session['coding_status'] = STATUS_FAILED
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
    }


def get_candidate_profile():
    """Returns candidate profile fields aligned with get_assessment_summary()."""
    return get_assessment_summary()


def get_skills_summary():
    """
    Returns (skills, missing_skills) as comma-separated strings, ready to
    drop directly into an AI prompt. Falls back to sensible generic text
    if the candidate hasn't uploaded a resume yet in this session.
    """
    profile = get_assessment_summary()

    skills = (
        ", ".join(profile['technical_skills'])
        if profile['technical_skills']
        else "General programming and problem-solving skills"
    )
    missing = (
        ", ".join(profile['missing_skills'])
        if profile['missing_skills']
        else "Not yet identified"
    )

    return skills, missing


def check_session_expiration():
    """
    Basic session expiration strategy. If the pipeline state is older than
    24 hours, clears it so abandoned sessions don't linger indefinitely.
    """
    start_time = session.get('pipeline_start_time')
    if start_time:
        if time.time() - start_time > 86400:
            clear_pipeline_state()


def clear_pipeline_state():
    """
    Clears every pipeline-related session key to start a fresh upload cleanly,
    preventing stale data from contaminating the new run.
    """
    keys_to_clear = [
        'target_role', 'ats_score', 'resume_predicted_interview_score',
        'resume_status', 'resume_is_fallback', 'resume_is_partial',
        'resume_score_is_fallback', 'resume_missing_fields',
        'interview_score', 'interview_status', 'interview_is_partial',
        'technical_skills', 'missing_skills', 'strengths', 'candidate_summary',
        'improvements', 'recommended_topics', 'suggestions',
        'analyzed_filename', 'analyzed_role',
        'uploaded_filename', 'uploaded_role', 'active_job_id', 'job_owner_token',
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


def register_active_job(job_id):
    """Binds the active background dashboard analysis job ID to the current session."""
    session['active_job_id'] = job_id
    session['resume_status'] = STATUS_IN_PROGRESS
    session.modified = True


def owns_job(job_id):
    """True when the given job_id is the active job initiated by the current session."""
    return bool(job_id and session.get('active_job_id') == job_id)