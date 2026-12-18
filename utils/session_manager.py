"""
Centralized session state management for AceInterview AI.

Flask's session (a signed cookie) is used as the lightweight, database-free
state store described in docs/Architecture/06_DatabaseDesign.md. Every
stage of the pipeline (Resume -> Interview -> Coding -> Roadmap -> Report)
should read and write through THIS module instead of touching
`session[...]` directly, so the keys stay consistent across the whole app.

THE ORIGINAL FIX: routes/upload_routes.py used to compute the resume
analysis (ats_score, technical_skills, missing_skills, etc.) and then
discard it after rendering the dashboard. Every downstream stage
(interview_routes.py, coding_routes.py, roadmap_routes.py) then fell
back to hardcoded placeholder values regardless of what the candidate's
actual resume said. This module is the single place that saves and
retrieves that shared candidate profile.

THE PHASE-3 FIXES:
1. save_resume_analysis() previously discarded `improvements`,
   `recommended_topics`, and `suggestions` -- they were rendered once on
   the Dashboard page and then dropped, never round-tripped through the
   session. They're now persisted like every other resume field.
2. Added get_full_resume_profile() + mark/is_resume_already_analyzed(),
   so routes/upload_routes.py can serve a cached Dashboard render on a
   repeat visit instead of re-invoking Granite every single page load
   (the terminal logs showed the SAME uploaded resume being re-analyzed
   twice, producing two different, both-broken results -- Granite calls
   are neither free nor deterministic, so silently repeating them on
   every refresh is a real bug, not just wasteful).
3. get_coding_score() / get_overall_readiness() are now the single
   source of truth for those two fallback values. Previously,
   roadmap_routes.py computed its own inline fallback for the coding
   score (85) in one function and /report computed a DIFFERENT inline
   fallback (0) for the same value in another -- meaning a candidate who
   skipped the coding module could see two different coding scores
   depending on which page they viewed first. Same issue existed for
   overall_readiness (80, duplicated inline in two functions). Both are
   now computed exactly once, here, and every route reads through these
   accessors instead of touching session[...] with its own guess.
"""

from flask import session

DEFAULT_ROLE = "Software Engineer"
DEFAULT_ATS_SCORE = 75
DEFAULT_INTERVIEW_SCORE = 80
DEFAULT_CODING_SCORE = 85
DEFAULT_READINESS = 80


def _safe_int(val, default):
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return default


def save_resume_analysis(formatted_data, target_role, filename=None):
    """
    Persists the parsed IBM Granite resume analysis to the session.

    Call this immediately after parse_granite_json() in upload_routes.py.
    Without this call, the Interview/Coding/Roadmap stages have no idea
    who the candidate is or what their resume actually said.

    `filename`, if provided, is recorded alongside the analysis so
    is_resume_already_analyzed() can detect a repeat visit for the same
    (filename, role) pair and let the caller skip a redundant AI call.
    """
    session['target_role'] = target_role
    session['ats_score'] = _safe_int(formatted_data.get('ats_score'), DEFAULT_ATS_SCORE)

    # Granite's resume analysis includes a *predicted* interview_score.
    # This acts as a baseline/placeholder and gets overwritten with the
    # REAL, measured score once the candidate completes the Interview
    # module (see save_interview_score below).
    session['interview_score'] = _safe_int(formatted_data.get('interview_score'), DEFAULT_INTERVIEW_SCORE)

    session['technical_skills'] = formatted_data.get('technical_skills', [])
    session['missing_skills'] = formatted_data.get('missing_skills', [])
    session['strengths'] = formatted_data.get('strengths', [])
    session['candidate_summary'] = formatted_data.get('candidate_summary', '')

    # THE FIX: these three used to be computed and shown once on the
    # Dashboard page, then silently dropped -- never saved for reuse.
    session['improvements'] = formatted_data.get('improvements', [])
    session['recommended_topics'] = formatted_data.get('recommended_topics', [])
    session['suggestions'] = formatted_data.get('suggestions', [])

    # Cache key for is_resume_already_analyzed() / get_full_resume_profile().
    session['analyzed_filename'] = filename
    session['analyzed_role'] = target_role
    
    # Explicitly mark session as modified to guarantee Flask persists these changes,
    # especially for nested structures like lists and dicts.
    session.modified = True


def is_resume_already_analyzed(filename, target_role):
    """
    True if the current session already holds a completed analysis for
    this exact (filename, target_role) pair. Lets upload_routes.py skip
    re-calling Granite on a repeat /dashboard visit or page refresh.
    """
    return (
        filename is not None
        and session.get('analyzed_filename') == filename
        and session.get('analyzed_role') == target_role
    )


def get_full_resume_profile():
    """
    Reconstructs the exact dict shape templates/dashboard.html expects
    (data.candidate_summary, data.ats_score, ... data.suggestions),
    pulled entirely from session. Used by upload_routes.py to re-render
    the Dashboard from cache instead of re-calling Granite when the
    candidate revisits /dashboard for a resume+role already analyzed
    this session.
    """
    profile = get_candidate_profile()
    return {
        'target_role': profile['target_role'],
        'ats_score': profile['ats_score'],
        'interview_score': profile['interview_score'],
        'technical_skills': profile['technical_skills'],
        'missing_skills': profile['missing_skills'],
        'strengths': profile['strengths'],
        'candidate_summary': profile['candidate_summary'],
        'improvements': profile['improvements'],
        'recommended_topics': profile['recommended_topics'],
        'suggestions': profile['suggestions'],
    }


def save_interview_score(score):
    """
    Overwrites the resume-predicted interview_score with the REAL score
    computed from the candidate's actual answers in the Interview module.
    """
    session['interview_score'] = score
    session.modified = True


def finalize_interview_score(results):
    """
    Averages the per-answer scores (each on a 0-10 scale from Granite's
    evaluation) into a single 0-100 interview_score and saves it via the
    session_manager, so it overwrites the resume-predicted baseline.
    """
    scores = []
    for entry in results:
        raw_score = entry.get('feedback', {}).get('score', 0)
        try:
            scores.append(float(raw_score))
        except (TypeError, ValueError):
            continue

    if scores:
        average_out_of_10 = sum(scores) / len(scores)
        interview_score_percent = round(average_out_of_10 * 10)
    else:
        interview_score_percent = 0

    save_interview_score(interview_score_percent)


def save_coding_score(score):
    """Persists the IBM BOB coding score for the Roadmap/Report stages."""
    session['coding_score'] = score
    session.modified = True


def get_coding_score():
    """
    Single source of truth for "what coding score should the
    Roadmap/Report stages show". Precedence:
      1. An explicit score saved via save_coding_score() (the real IBM
         BOB result, set right after the candidate submits code).
      2. The total_score from the last raw BOB review, if one exists
         in session but save_coding_score() wasn't explicitly called yet.
      3. DEFAULT_CODING_SCORE, if the candidate hasn't attempted the
         coding module at all this session.
    """
    if 'coding_score' in session:
        return session['coding_score']
    last_review = session.get('last_review', {})
    return last_review.get('total_score', DEFAULT_CODING_SCORE)


def save_overall_readiness(score):
    """Persists the roadmap's overall_readiness % for the Career Coach chat."""
    session['overall_readiness'] = score
    session.modified = True


def get_overall_readiness():
    """
    Single source of truth for the roadmap readiness %, read by both
    the Roadmap dashboard and the Career Coach chat endpoint so they
    never disagree.
    """
    return session.get('overall_readiness', DEFAULT_READINESS)


def get_candidate_profile():
    """
    Returns the full candidate profile with safe defaults. Used by the
    Interview, Coding, Roadmap, and Report modules so they never crash
    even if the candidate somehow reaches those pages without first
    completing the Resume Upload stage.
    """
    return {
        'target_role': session.get('target_role', DEFAULT_ROLE),
        'ats_score': _safe_int(session.get('ats_score'), DEFAULT_ATS_SCORE),
        'interview_score': _safe_int(session.get('interview_score'), DEFAULT_INTERVIEW_SCORE),
        'technical_skills': session.get('technical_skills', []),
        'missing_skills': session.get('missing_skills', []),
        'strengths': session.get('strengths', []),
        'candidate_summary': session.get('candidate_summary', ''),
        'improvements': session.get('improvements', []),
        'recommended_topics': session.get('recommended_topics', []),
        'suggestions': session.get('suggestions', []),
    }


def get_skills_summary():
    """
    Returns (skills, missing_skills) as comma-separated strings, ready to
    drop directly into an AI prompt. Falls back to sensible generic text
    if the candidate hasn't uploaded a resume yet in this session.
    """
    profile = get_candidate_profile()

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


import secrets
import time

def check_session_expiration():
    """
    Basic session expiration strategy. If the pipeline state is older than
    a certain threshold (e.g., 24 hours), it treats the session as stale 
    and clears it so abandoned sessions don't linger indefinitely.
    """
    start_time = session.get('pipeline_start_time')
    if start_time:
        # If older than 24 hours (86400 seconds)
        if time.time() - start_time > 86400:
            clear_pipeline_state()


def clear_pipeline_state():
    """
    Clears every pipeline-related session key to start a fresh upload cleanly,
    preventing stale data (like old interview scores or coding code) from
    contaminating the new run.
    """
    keys_to_clear = [
        'target_role', 'ats_score', 'interview_score', 'technical_skills',
        'missing_skills', 'strengths', 'candidate_summary', 'improvements',
        'recommended_topics', 'suggestions', 'analyzed_filename', 'analyzed_role',
        'uploaded_filename', 'uploaded_role', 'active_job_id', 'job_owner_token',
        'interview_questions', 'current_q_index', 'interview_results',
        'active_problem', 'last_review', 'last_code', 'coding_score',
        'overall_readiness', 'pipeline_start_time'
    ]
    for key in keys_to_clear:
        session.pop(key, None)
    
    # Initialize a new pipeline start time
    session['pipeline_start_time'] = time.time()
    session.modified = True


def register_uploaded_resume(filename, target_role):
    """Binds a validated uploaded resume filename and job owner token to the active session."""
    session['uploaded_filename'] = filename
    session['uploaded_role'] = target_role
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
    session.modified = True


def owns_job(job_id):
    """True when the given job_id is the active job initiated by the current session."""
    return bool(job_id and session.get('active_job_id') == job_id)