import time
from flask import Blueprint, render_template, request, jsonify, session, redirect, flash, make_response
from pydantic import ValidationError

from agents.clients.granite_client import (
    classify_availability_state,
    get_ai_provider_status,
    get_last_ai_error_meta,
)
from agents.interview.interview_agent import (
    generate_followup_question,
    generate_interview_questions,
)
from agents.interview.interview_evaluator import evaluate_answer
from schemas.role_catalog import UPLOAD_ROLE_CHOICES
from schemas.interview import (
    DEFAULT_INTERVIEW_PRESET,
    INTERVIEW_CONTEXT_VERSION,
    INTERVIEW_PRESETS,
    MAX_FOLLOWUPS_PER_INTERVIEW,
    MAX_FOLLOWUPS_PER_QUESTION,
    WEAK_DIMENSION_RATING_THRESHOLD,
    CandidateAnswerInput,
    InterviewConfig,
    InterviewFollowupRecord,
    InterviewSessionMetadata,
    check_interview_completion_invariant,
    extract_entry_question_index,
    find_result_position_for_index,
    get_interview_preset_choices,
    resolve_interview_preset,
)
from services.interview_context import (
    build_context_snapshot,
    build_interview_context,
    build_interview_context_from_session,
)
from utils.session_manager import (
    get_interview_metadata,
    get_skills_summary,
    get_workflow_state,
    get_unscored_interview_indices,
    finalize_interview_score,
    start_interview_session,
    mark_interview_failed,
    try_session_submission_lock,
    STATUS_COMPLETED,
    STATUS_IN_PROGRESS,
    STATUS_NOT_ATTEMPTED,
)

interview_bp = Blueprint('interview', __name__)
from extensions import limiter


_INTERVIEW_SESSION_LOCK = 'interview_session'


def _ai_error_response(message, result=None):
    cat = (result or {}).get("error_category") or (result or {}).get("failure_category")
    if not cat:
        cat = get_last_ai_error_meta().get("category")
    payload = {"status": "error", "message": message}
    if cat:
        payload["error_category"] = cat
        payload["availability_state"] = classify_availability_state(cat)
    return jsonify(payload), 503


def _has_preservable_interview_session():
    """Returns True when a completed or in-progress attempt should survive a failed replacement start."""
    status = session.get('interview_status')
    questions = session.get('interview_questions')
    has_questions = isinstance(questions, list) and len(questions) > 0
    if status == STATUS_IN_PROGRESS and has_questions:
        return True
    if status == STATUS_COMPLETED and (has_questions or session.get('interview_score') is not None):
        return True
    return False


def _workflow_payload(wf):
    # Return full authoritative workflow state so frontend reuses window.syncNavbarWorkflow().
    return dict(wf)


def _first_validation_error(exc: ValidationError, fallback: str) -> str:
    errors = exc.errors()
    if errors and isinstance(errors[0].get("msg"), str):
        msg = errors[0]["msg"]
        if msg.startswith("Value error, "):
            return msg[len("Value error, "):]
        return msg
    return fallback


def _evaluation_context_from_session(question_obj):
    """
    Pulls trusted evaluation metadata exclusively from saved session state.
    Never trusts client-supplied role, difficulty, or seniority overrides during
    answer evaluation, retry, or follow-up processing.
    """
    meta = session.get('interview_metadata') if isinstance(session.get('interview_metadata'), dict) else {}
    snap = meta.get('context_snapshot') if isinstance(meta.get('context_snapshot'), dict) else {}
    q_dict = question_obj if isinstance(question_obj, dict) else {}
    interview_type = meta.get('interview_type')
    question_category = q_dict.get('category') or interview_type
    difficulty = q_dict.get('difficulty') or meta.get('difficulty') or 'Medium'
    interview_role = meta.get('interview_role') or session.get('target_role') or 'Software Engineer'
    exp_level = snap.get('experience_level') or 'unknown'
    target_seniority = snap.get('target_seniority') or session.get('target_seniority') or 'unspecified'
    return {
        "question_category": question_category,
        "difficulty": difficulty,
        "interview_type": interview_type,
        "interview_role": interview_role,
        "experience_level": exp_level,
        "target_seniority": target_seniority,
    }


def _pack_feedback(eval_result):
    feedback = dict(eval_result['data'])
    is_fallback = bool(eval_result.get('is_fallback', False))
    is_partial = bool(eval_result.get('is_partial', False))
    score_is_fallback = bool(eval_result.get('score_is_fallback', False))
    missing_fields = list(eval_result.get('missing_fields') or [])
    feedback['is_fallback'] = is_fallback
    feedback['is_partial'] = is_partial
    feedback['score_is_fallback'] = score_is_fallback
    feedback['quality'] = eval_result.get('quality', 'valid')
    feedback['missing_fields'] = missing_fields
    if 'evaluation_status' in eval_result:
        feedback['evaluation_status'] = eval_result['evaluation_status']
    if 'not_evaluable_reason' in eval_result:
        feedback['not_evaluable_reason'] = eval_result['not_evaluable_reason']
    return feedback, is_fallback, is_partial, score_is_fallback


def _weak_dimensions_from_feedback(feedback):
    """Returns applicable rubric dimensions rated <= WEAK_DIMENSION_RATING_THRESHOLD."""
    if not isinstance(feedback, dict):
        return []
    dims = feedback.get('dimensions')
    if not isinstance(dims, list) or not dims:
        return []
    weak = []
    for d in dims:
        if not isinstance(d, dict):
            continue
        if d.get('applicable') is not True:
            continue
        rating = d.get('rating')
        if isinstance(rating, bool) or not isinstance(rating, int):
            continue
        if rating <= WEAK_DIMENSION_RATING_THRESHOLD:
            weak.append(d)
    weak.sort(key=lambda item: (item.get('rating', 99), -int(item.get('weight') or 0)))
    return weak


def _get_followups_map():
    raw = session.get('interview_followups')
    return dict(raw) if isinstance(raw, dict) else {}


def _count_used_followups(followups_map):
    return sum(
        1 for rec in (followups_map or {}).values()
        if isinstance(rec, dict) and rec.get('status') in ('offered', 'answered', 'skipped')
    )


def _is_followup_eligible(q_idx, entry, followups_map, interview_status, total_questions):
    if interview_status != STATUS_IN_PROGRESS:
        return False
    if not isinstance(q_idx, int) or isinstance(q_idx, bool) or not (0 <= q_idx < total_questions):
        return False
    if not isinstance(entry, dict):
        return False
    if str(q_idx) in (followups_map or {}):
        existing = followups_map[str(q_idx)]
        if isinstance(existing, dict) and existing.get('status') in ('offered', 'answered', 'skipped'):
            return False
    if _count_used_followups(followups_map) >= MAX_FOLLOWUPS_PER_INTERVIEW:
        return False
    feedback = entry.get('feedback')
    if not isinstance(feedback, dict):
        return False
    if entry.get('is_fallback') or entry.get('score_is_fallback') or entry.get('evaluation_failed'):
        return False
    if feedback.get('is_fallback') or feedback.get('score_is_fallback'):
        return False
    if feedback.get('evaluation_status') not in ('valid', 'partial'):
        return False
    return bool(_weak_dimensions_from_feedback(feedback))


def _safe_public_metadata(meta):
    """Strips internal context snapshots while exposing safe configuration/provenance."""
    snap = meta.get('context_snapshot') if isinstance(meta.get('context_snapshot'), dict) else {}
    return {
        "interview_type": meta.get('interview_type'),
        "difficulty": meta.get('difficulty'),
        "interview_role": meta.get('interview_role'),
        "configured_num_questions": meta.get('configured_num_questions', 0),
        "requested_num_questions": meta.get('requested_num_questions'),
        "preset": meta.get('preset'),
        "estimated_minutes": meta.get('estimated_minutes'),
        "valid_ai_question_count": meta.get('valid_ai_question_count'),
        "fallback_question_count": meta.get('fallback_question_count'),
        "generation_status": meta.get('generation_status', 'valid'),
        "questions_is_partial": bool(meta.get('questions_is_partial', False)),
        "questions_is_fallback": bool(meta.get('questions_is_fallback', False)),
        "eligible_for_official_score": meta.get('eligible_for_official_score'),
        "lifecycle_status": meta.get('lifecycle_status', STATUS_NOT_ATTEMPTED),
        "personalization_available": bool(snap.get('personalization_available', False)),
        "context_mode": snap.get('context_mode', 'role_only'),
        "legacy_session": bool(meta.get('legacy_session', False)),
    }


def _parse_question_index(data):
    raw_idx = data.get('question_index')
    if isinstance(raw_idx, bool) or raw_idx is None:
        return None
    try:
        q_idx = int(raw_idx)
    except (TypeError, ValueError):
        return None
    return q_idx if q_idx >= 0 else None


@interview_bp.route('/interview', methods=['GET'])
def render_interview_page():
    """
    Renders the interview setup and chat UI without blocking on resume upload.
    When no resume analysis is completed, the UI presents explicit Role-Only
    mode requiring the user to pick a target role.
    """
    wf = get_workflow_state()
    has_resume_analysis = bool(wf.get('resume_completed'))
    target_role = session.get('target_role', '') if has_resume_analysis else ''
    ai_status = get_ai_provider_status()
    return render_template(
        'interview.html',
        target_role=target_role,
        has_resume_analysis=has_resume_analysis,
        role_choices=UPLOAD_ROLE_CHOICES,
        interview_presets=get_interview_preset_choices(),
        default_preset=DEFAULT_INTERVIEW_PRESET,
        ai_configured=ai_status['configured'],
        ai_status=ai_status,
    )


@interview_bp.route('/api/interview/state', methods=['GET'])
@limiter.exempt
def get_interview_state():
    """
    Read-only server-side interview recovery endpoint (INT-08).
    Makes ZERO AI calls, exposes no prompts/secrets/internal snapshots,
    sets Cache-Control: no-store, and never mutates lifecycle status.
    """
    raw_questions = session.get('interview_questions')
    questions = raw_questions if isinstance(raw_questions, list) else []
    raw_results = session.get('interview_results')
    results = raw_results if isinstance(raw_results, list) else []
    followups_map = _get_followups_map()
    meta = get_interview_metadata()
    public_meta = _safe_public_metadata(meta)
    wf = get_workflow_state()

    interview_status = session.get('interview_status')
    if not interview_status:
        if questions and len(results) >= len(questions):
            interview_status = 'completed' if session.get('interview_score') is not None else 'fallback'
        elif questions:
            interview_status = STATUS_IN_PROGRESS
        else:
            interview_status = STATUS_NOT_ATTEMPTED

    if not questions:
        payload = {
            "status": "success",
            "has_active_interview": False,
            "interview_status": STATUS_NOT_ATTEMPTED,
            "interview_metadata": public_meta,
            "questions": [],
            "results": [],
            "followups": {},
            "followup_count": 0,
            "max_followups_per_interview": MAX_FOLLOWUPS_PER_INTERVIEW,
            "max_followups_per_question": MAX_FOLLOWUPS_PER_QUESTION,
            "current_q_index": 0,
            "total_questions": 0,
            "next_question": None,
            "unscored_indices": [],
            "missing_indices": [],
            "duplicate_indices": [],
            "overall_interview_score": None,
            "interview_is_provisional": False,
            "interview_practice_score": None,
            "interview_scored_count": None,
            "interview_unscored_count": 0,
            "interview_partial_average": None,
            "workflow": _workflow_payload(wf),
        }
        resp = make_response(jsonify(payload), 200)
        resp.headers['Cache-Control'] = 'no-store'
        resp.headers['Pragma'] = 'no-cache'
        return resp

    check = check_interview_completion_invariant(results, expected_questions=questions)
    safe_questions = [
        {
            "index": idx,
            "id": q.get('id', idx + 1) if isinstance(q, dict) else idx + 1,
            "category": q.get('category', public_meta.get('interview_type') or 'Technical') if isinstance(q, dict) else 'Technical',
            "difficulty": q.get('difficulty', public_meta.get('difficulty') or 'Medium') if isinstance(q, dict) else 'Medium',
            "question": q.get('question', '') if isinstance(q, dict) else '',
            "is_fallback": bool(q.get('is_fallback', False)) if isinstance(q, dict) else False,
        }
        for idx, q in enumerate(questions)
    ]

    # Order authoritative results cleanly by canonical question index (no duplicates).
    results_by_idx = {}
    for pos, entry in enumerate(results):
        if not isinstance(entry, dict):
            continue
        q_idx = extract_entry_question_index(entry, pos)
        if q_idx is None or not (0 <= q_idx < len(questions)) or q_idx in results_by_idx:
            continue
        results_by_idx[q_idx] = {
            "question_index": q_idx,
            "question": entry.get('question') or safe_questions[q_idx]['question'],
            "answer": str(entry.get('answer', '')),
            "feedback": dict(entry.get('feedback')) if isinstance(entry.get('feedback'), dict) else {},
            "retry_count": int(entry.get('retry_count', 0)) if isinstance(entry.get('retry_count'), int) and not isinstance(entry.get('retry_count'), bool) else 0,
            "is_fallback": bool(entry.get('is_fallback', False)),
            "is_partial": bool(entry.get('is_partial', False)),
            "score_is_fallback": bool(entry.get('score_is_fallback', False)),
            "followup_eligible": _is_followup_eligible(q_idx, entry, followups_map, interview_status, len(questions)),
        }

    ordered_results = [results_by_idx[idx] for idx in sorted(results_by_idx)]

    safe_followups = {}
    for key, rec in followups_map.items():
        if not isinstance(rec, dict):
            continue
        safe_followups[key] = {
            "parent_question_index": rec.get('parent_question_index'),
            "question": rec.get('question'),
            "target_dimension": rec.get('target_dimension'),
            "category": rec.get('category'),
            "difficulty": rec.get('difficulty'),
            "status": rec.get('status'),
            "answer": rec.get('answer'),
            "feedback": rec.get('feedback'),
            "is_supplementary": True,
        }

    raw_cur = session.get('current_q_index', len(ordered_results))
    cur_idx = raw_cur if isinstance(raw_cur, int) and not isinstance(raw_cur, bool) and raw_cur >= 0 else len(ordered_results)
    if interview_status == STATUS_IN_PROGRESS and check['missing_indices']:
        next_q_idx = check['missing_indices'][0]
        next_q_text = safe_questions[next_q_idx]['question']
    else:
        next_q_text = None

    payload = {
        "status": "success",
        "has_active_interview": True,
        "interview_status": interview_status,
        "interview_metadata": public_meta,
        "questions": safe_questions,
        "results": ordered_results,
        "followups": safe_followups,
        "followup_count": _count_used_followups(followups_map),
        "max_followups_per_interview": MAX_FOLLOWUPS_PER_INTERVIEW,
        "max_followups_per_question": MAX_FOLLOWUPS_PER_QUESTION,
        "current_q_index": min(cur_idx, len(safe_questions)),
        "total_questions": len(safe_questions),
        "next_question": next_q_text,
        "unscored_indices": check['unscored_indices'],
        "missing_indices": check['missing_indices'],
        "duplicate_indices": check['duplicate_indices'],
        "overall_interview_score": session.get('interview_score'),
        "interview_is_provisional": bool(session.get('interview_is_provisional', False)),
        "interview_practice_score": session.get('interview_practice_score'),
        "interview_scored_count": session.get('interview_scored_count', check['scored_count']),
        "interview_unscored_count": session.get('interview_unscored_count', check['unscored_count']),
        "interview_partial_average": session.get('interview_partial_average'),
        "workflow": _workflow_payload(wf),
    }
    resp = make_response(jsonify(payload), 200)
    resp.headers['Cache-Control'] = 'no-store'
    resp.headers['Pragma'] = 'no-cache'
    return resp


@interview_bp.route('/api/interview/start', methods=['POST'])
@limiter.limit("5 per minute")
def start_interview():
    """
    Initializes either:
    - Resume-grounded interview (when a verified resume analysis exists), or
    - Role-only interview (when resume analysis is skipped; requires explicit
      user-selected target role and never fabricates resume/project context).
    """
    raw_body = request.get_data()
    data = request.get_json(silent=True)
    if (raw_body and data is None) or (data is not None and not isinstance(data, dict)):
        return jsonify({"status": "error", "message": "Invalid JSON object."}), 400
    data = data or {}

    wf = get_workflow_state()
    has_resume_analysis = bool(wf.get('resume_completed'))
    raw_session_role = session.get('target_role')
    has_session_role = has_resume_analysis and isinstance(raw_session_role, str) and bool(raw_session_role.strip())
    session_role = raw_session_role.strip()[:100] if has_session_role else None

    raw_role = data.get('role')
    raw_custom_role = data.get('custom_role')
    if has_session_role:
        if raw_role is not None:
            if not isinstance(raw_role, str) or len(raw_role.strip()) > 100:
                return jsonify({"status": "error", "message": "Invalid target role."}), 400
            cleaned_role = raw_role.strip()
            if cleaned_role and cleaned_role.lower() != session_role.lower():
                return jsonify({
                    "status": "error",
                    "message": "Interview role must match the analyzed target role.",
                }), 400
        job_role = session_role
    elif has_resume_analysis:
        # Completed resume session lacking session['target_role'] (legacy compatibility)
        if raw_role is not None:
            if not isinstance(raw_role, str) or len(raw_role.strip()) > 100:
                return jsonify({"status": "error", "message": "Invalid target role."}), 400
            cleaned_role = raw_role.strip()
            job_role = cleaned_role or 'Software Engineer'
        else:
            job_role = 'Software Engineer'
    else:
        if not isinstance(raw_role, str) or not raw_role.strip():
            return jsonify({
                "status": "error",
                "code": "role_required",
                "message": "Please select a target role before starting a role-only interview.",
            }), 400
        cleaned_role = raw_role.strip()
        if cleaned_role.lower() in ('custom', 'other / custom'):
            if not isinstance(raw_custom_role, str) or not raw_custom_role.strip():
                return jsonify({
                    "status": "error",
                    "code": "role_required",
                    "message": "Please enter a custom target role before starting a role-only interview.",
                }), 400
            cleaned_role = raw_custom_role.strip()
        if len(cleaned_role) > 100:
            return jsonify({"status": "error", "message": "Target role must be 100 characters or fewer."}), 400
        job_role = cleaned_role

    raw_seniority = data.get('seniority')
    role_only_seniority = 'unspecified'
    if not has_session_role and isinstance(raw_seniority, str) and raw_seniority.strip():
        cand_sen = raw_seniority.strip().lower()
        if cand_sen in ('intern', 'entry_level', 'junior', 'mid', 'mid_level', 'senior', 'lead', 'unspecified'):
            role_only_seniority = cand_sen

    interview_type = data.get('type', 'Technical')
    difficulty = data.get('difficulty', 'Medium')
    raw_preset = data.get('preset')
    has_manual_count = 'num_questions' in data and data.get('num_questions') is not None and str(data.get('num_questions')).strip() != ''
    selected_preset = None
    estimated_minutes = None

    if raw_preset is not None and str(raw_preset).strip() != '':
        preset_str = str(raw_preset).strip().lower()
        if preset_str == 'custom':
            if not has_manual_count:
                return jsonify({
                    "status": "error",
                    "message": "Custom preset requires a question count between 1 and 10.",
                }), 400
            raw_count = data.get('num_questions')
        else:
            try:
                preset_spec = resolve_interview_preset(preset_str)
            except ValueError as exc:
                return jsonify({"status": "error", "message": str(exc)}), 400
            selected_preset = preset_spec['key']
            estimated_minutes = preset_spec['estimated_minutes']
            if has_manual_count:
                # Reject conflicting preset + manual question counts rather than silently overriding.
                try:
                    parsed_manual = int(data.get('num_questions')) if not isinstance(data.get('num_questions'), bool) else -1
                except (TypeError, ValueError):
                    return jsonify({"status": "error", "message": "Invalid num_questions value."}), 400
                if parsed_manual != preset_spec['num_questions']:
                    return jsonify({
                        "status": "error",
                        "message": f"Selected preset '{preset_spec['label']}' uses {preset_spec['num_questions']} questions. Use preset 'custom' to specify another count.",
                    }), 400
            raw_count = preset_spec['num_questions']
    elif has_manual_count:
        raw_count = data.get('num_questions')
        # Match preset metadata if manual count matches none -> leave preset None cleanly.
        try:
            parsed_manual = int(raw_count) if not isinstance(raw_count, bool) else -1
        except (TypeError, ValueError):
            parsed_manual = -1
        for p_key, p_spec in INTERVIEW_PRESETS.items():
            if parsed_manual == p_spec['num_questions']:
                selected_preset = p_key
                estimated_minutes = p_spec['estimated_minutes']
                break
    else:
        default_spec = INTERVIEW_PRESETS[DEFAULT_INTERVIEW_PRESET]
        selected_preset = default_spec['key']
        estimated_minutes = default_spec['estimated_minutes']
        raw_count = default_spec['num_questions']

    try:
        config = InterviewConfig(
            interview_type=interview_type,
            difficulty=difficulty,
            num_questions=raw_count,
            interview_role=job_role,
            target_role=session_role,
        )
    except ValidationError as exc:
        return jsonify({
            "status": "error",
            "message": _first_validation_error(exc, "Invalid interview configuration."),
        }), 400

    with try_session_submission_lock(_INTERVIEW_SESSION_LOCK) as acquired:
        if not acquired:
            return jsonify({
                "status": "error",
                "message": "Interview initialization is already in progress. Please wait.",
            }), 409

        if has_session_role:
            skills, missing_skills = get_skills_summary()
            interview_context = build_interview_context_from_session(
                session,
                interview_role=config.interview_role,
                interview_type=config.interview_type,
                difficulty=config.difficulty,
            )
        else:
            skills = "Not provided (role-only interview)"
            missing_skills = "Not provided (role-only interview)"
            interview_context = build_interview_context(
                target_role=config.interview_role,
                interview_role=config.interview_role,
                interview_type=config.interview_type,
                difficulty=config.difficulty,
                candidate_profile=None,
                resume_assessment=None,
                target_seniority=role_only_seniority,
            )

        result = generate_interview_questions(
            config.interview_role,
            config.interview_type,
            config.difficulty,
            config.num_questions,
            skills=skills,
            missing_skills=missing_skills,
            interview_context=interview_context,
        )

        if result['status'] == 'error' or not result.get('data') or not isinstance(result['data'], list):
            if not _has_preservable_interview_session():
                mark_interview_failed()
            return _ai_error_response(
                result.get('message') or "Unable to generate interview questions right now. Please try again.",
                result=result,
            )

        is_fallback = bool(result.get('is_fallback', False))
        is_partial = bool(result.get('is_partial', False))
        gen_status = "fallback" if is_fallback else ("partial" if is_partial else "valid")
        valid_ai_count = int(result.get('valid_ai_count', len(result['data']) if gen_status == 'valid' else 0))
        fallback_count = int(result.get('fallback_count', 0))
        rejected_count = int(result.get('rejected_count', 0))
        eligible_for_official = (
            gen_status == "valid"
            and not is_fallback
            and not is_partial
            and fallback_count == 0
        )
        ctx_snapshot = result.get('context_snapshot') or build_context_snapshot(interview_context)
        metadata = InterviewSessionMetadata(
            interview_type=config.interview_type,
            difficulty=config.difficulty,
            interview_role=config.interview_role,
            configured_num_questions=len(result['data']),
            requested_num_questions=int(result.get('requested_count', config.num_questions)),
            preset=selected_preset,
            estimated_minutes=estimated_minutes,
            valid_ai_question_count=valid_ai_count,
            fallback_question_count=fallback_count,
            rejected_question_count=rejected_count,
            started_at=time.time(),
            generation_status=gen_status,
            questions_is_partial=is_partial,
            questions_is_fallback=is_fallback,
            eligible_for_official_score=eligible_for_official,
            lifecycle_status=STATUS_IN_PROGRESS,
            context_version=INTERVIEW_CONTEXT_VERSION,
            context_snapshot=ctx_snapshot,
        ).model_dump()

        # Store questions, metadata, and progress in Flask Session and reset prior score
        start_interview_session(result['data'], metadata=metadata)
        wf = get_workflow_state()

        return jsonify({
            "status": "success",
            "first_question": result['data'][0]['question'],
            "first_question_index": 0,
            "total_questions": len(result['data']),
            "is_fallback": is_fallback,
            "is_partial": is_partial,
            "generation_status": gen_status,
            "valid_ai_question_count": valid_ai_count,
            "fallback_question_count": fallback_count,
            "eligible_for_official_score": eligible_for_official,
            "personalization_available": bool(ctx_snapshot.get("personalization_available", False)),
            "context_mode": ctx_snapshot.get("context_mode", "role_only"),
            "interview_metadata": metadata,
            "max_followups_per_interview": MAX_FOLLOWUPS_PER_INTERVIEW,
            "workflow": _workflow_payload(wf),
        })


@interview_bp.route('/api/interview/answer', methods=['POST'])
@limiter.limit("30 per minute; 180 per hour", override_defaults=True)
def submit_answer():
    """Evaluates the user's answer and returns the next question."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "Invalid or missing JSON object"}), 400

    try:
        answer_input = CandidateAnswerInput(
            answer=data.get('answer'),
            question_index=data.get('question_index') if 'question_index' in data else None,
        )
    except ValidationError as exc:
        return jsonify({
            "status": "error",
            "message": _first_validation_error(exc, "Invalid answer payload."),
        }), 400

    user_answer = answer_input.answer

    with try_session_submission_lock(_INTERVIEW_SESSION_LOCK) as acquired:
        if not acquired:
            return jsonify({
                "status": "error",
                "message": "An answer evaluation is already in progress. Please wait.",
            }), 409

        questions = session.get('interview_questions')
        if not isinstance(questions, list) or not questions:
            return jsonify({
                "status": "error",
                "message": "No active interview session. Please start an interview first.",
            }), 400

        current_index = session.get('current_q_index', 0)
        if not isinstance(current_index, int) or isinstance(current_index, bool) or current_index < 0:
            return jsonify({
                "status": "error",
                "message": "Invalid interview session state. Please restart the interview.",
            }), 400

        if current_index >= len(questions):
            return jsonify({"status": "error", "message": "Interview already completed."}), 400

        # Prevent accidental duplicate submissions when question_index is supplied by UI
        if answer_input.question_index is not None and answer_input.question_index != current_index:
            return jsonify({
                "status": "error",
                "message": "Duplicate or out-of-order submission for this question.",
            }), 409

        results = list(session.get('interview_results') or [])
        if find_result_position_for_index(results, current_index) is not None:
            return jsonify({
                "status": "error",
                "message": "An answer for this question has already been recorded.",
            }), 409

        current_question_obj = questions[current_index]
        current_question = current_question_obj['question']
        eval_ctx = _evaluation_context_from_session(current_question_obj)

        # Evaluate Answer — preserve in_progress session state if evaluation fails transiently
        eval_result = evaluate_answer(
            current_question,
            user_answer,
            operation="interview_evaluate",
            **eval_ctx,
        )

        if eval_result['status'] == 'error':
            return _ai_error_response(
                eval_result.get('message') or "AI evaluation service is temporarily unavailable. Please retry submitting your answer.",
                result=eval_result,
            )

        feedback, is_fallback, is_partial, score_is_fallback = _pack_feedback(eval_result)

        # Preserve original unredacted answer in the server-side transcript
        new_entry = {
            "question_index": current_index,
            "question": current_question,
            "answer": user_answer,
            "feedback": feedback,
            "is_fallback": is_fallback,
            "is_partial": is_partial,
            "score_is_fallback": score_is_fallback,
            "retry_count": 0,
        }
        results.append(new_entry)
        session['interview_results'] = results

        # Advance to next question
        next_index = current_index + 1
        session['current_q_index'] = next_index

        is_complete = next_index >= len(questions)
        next_question = questions[next_index]['question'] if not is_complete else None
        followups_map = _get_followups_map()

        if is_complete:
            finalize_interview_score(results, expected_questions=questions)
            unscored_indices = get_unscored_interview_indices()
            followup_eligible = False
        else:
            unscored_indices = []
            followup_eligible = _is_followup_eligible(
                current_index, new_entry, followups_map, STATUS_IN_PROGRESS, len(questions),
            )
        wf = get_workflow_state()

        return jsonify({
            "status": "success",
            "answered_question_index": current_index,
            "answered_question": current_question,
            "feedback": feedback,
            "next_question": next_question,
            "is_complete": is_complete,
            "current_progress": next_index + 1,
            "question_index": next_index,
            "is_fallback": is_fallback,
            "is_partial": is_partial,
            "followup_eligible": followup_eligible,
            "followup_count": _count_used_followups(followups_map),
            "max_followups_per_interview": MAX_FOLLOWUPS_PER_INTERVIEW,
            "overall_interview_score": session.get('interview_score') if is_complete else None,
            "interview_status": session.get('interview_status') if is_complete else STATUS_IN_PROGRESS,
            "interview_is_provisional": bool(session.get('interview_is_provisional', False)) if is_complete else False,
            "interview_practice_score": session.get('interview_practice_score') if is_complete else None,
            "interview_scored_count": session.get('interview_scored_count') if is_complete else None,
            "interview_unscored_count": session.get('interview_unscored_count', 0) if is_complete else 0,
            "interview_partial_average": session.get('interview_partial_average') if is_complete else None,
            "unscored_indices": unscored_indices,
            "workflow": _workflow_payload(wf),
        })


@interview_bp.route('/api/interview/retry-question', methods=['POST'])
@limiter.limit("10 per minute")
def retry_unscored_question():
    """
    Re-evaluates a single failed/fallback interview entry in place using the
    original stored answer, while enforcing the full completion invariant (INT-01).
    """
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "Invalid or missing JSON object."}), 400

    q_idx = _parse_question_index(data)
    if q_idx is None:
        return jsonify({"status": "error", "message": "Missing or invalid question_index."}), 400

    with try_session_submission_lock(_INTERVIEW_SESSION_LOCK) as acquired:
        if not acquired:
            return jsonify({
                "status": "error",
                "message": "An answer evaluation is already in progress. Please wait.",
            }), 409

        questions = session.get('interview_questions')
        if not isinstance(questions, list) or not questions:
            return jsonify({
                "status": "error",
                "message": "No active interview session. Please start an interview first.",
            }), 400

        if q_idx >= len(questions):
            return jsonify({"status": "error", "message": "Question index out of range."}), 400

        results = list(session.get('interview_results') or [])
        pos = find_result_position_for_index(results, q_idx)
        if pos is None:
            return jsonify({
                "status": "error",
                "message": "This question has not been submitted yet.",
            }), 400

        unscored_indices = get_unscored_interview_indices()
        if q_idx not in unscored_indices:
            return jsonify({
                "status": "error",
                "message": "This question already has a valid official evaluation and cannot be overwritten.",
            }), 409

        entry = dict(results[pos])
        stored_answer = str(entry.get('answer', ''))

        # Phase 4B (INT-01): retry must re-evaluate the original stored answer.
        if 'answer' in data and data.get('answer') is not None:
            raw_answer = data.get('answer')
            if not isinstance(raw_answer, str) or len(raw_answer) > 10000:
                return jsonify({"status": "error", "message": "Invalid answer payload."}), 400
            if raw_answer != stored_answer:
                return jsonify({
                    "status": "error",
                    "message": "Retry must re-evaluate the original submitted answer and cannot substitute a different answer.",
                }), 400

        current_question_obj = questions[q_idx]
        question_text = str(entry.get('question') or current_question_obj.get('question', ''))
        eval_ctx = _evaluation_context_from_session(current_question_obj)
        eval_result = evaluate_answer(
            question_text,
            stored_answer,
            operation="interview_retry",
            **eval_ctx,
        )
        if eval_result['status'] == 'error':
            return _ai_error_response(
                eval_result.get('message') or "AI evaluation service is temporarily unavailable. Please try again.",
                result=eval_result,
            )

        feedback, is_fallback, is_partial, score_is_fallback = _pack_feedback(eval_result)

        prior_retries = entry.get('retry_count', 0)
        if isinstance(prior_retries, bool) or not isinstance(prior_retries, int) or prior_retries < 0:
            prior_retries = 0
        new_retry_count = prior_retries + 1

        updated_entry = {
            "question_index": q_idx,
            "question": question_text,
            "answer": stored_answer,
            "feedback": feedback,
            "is_fallback": is_fallback,
            "is_partial": is_partial,
            "score_is_fallback": score_is_fallback,
            "retry_count": new_retry_count,
        }
        results[pos] = updated_entry
        session['interview_results'] = results

        check = check_interview_completion_invariant(results, expected_questions=questions)
        followups_map = _get_followups_map()
        if check['has_structural_gap']:
            # Other questions remain unanswered (or duplicate/out-of-range gaps exist):
            # NEVER finalize or mark interview completed.
            finalize_interview_score(results, expected_questions=questions)
            wf = get_workflow_state()
            return jsonify({
                "status": "success",
                "question_index": q_idx,
                "answer": stored_answer,
                "feedback": feedback,
                "retry_count": new_retry_count,
                "is_fallback": is_fallback,
                "is_partial": is_partial,
                "is_complete": False,
                "followup_eligible": _is_followup_eligible(
                    q_idx, updated_entry, followups_map, session.get('interview_status'), len(questions),
                ),
                "message": "Question re-evaluated. Complete the remaining interview questions to finish.",
                "overall_interview_score": None,
                "interview_status": session.get('interview_status'),
                "interview_is_provisional": False,
                "interview_practice_score": None,
                "interview_scored_count": session.get('interview_scored_count'),
                "interview_unscored_count": session.get('interview_unscored_count', 0),
                "interview_partial_average": session.get('interview_partial_average'),
                "unscored_indices": get_unscored_interview_indices(),
                "missing_indices": check['missing_indices'],
                "duplicate_indices": check['duplicate_indices'],
                "workflow": _workflow_payload(wf),
            })

        finalize_interview_score(results, expected_questions=questions)
        wf = get_workflow_state()
        return jsonify({
            "status": "success",
            "question_index": q_idx,
            "answer": stored_answer,
            "feedback": feedback,
            "retry_count": new_retry_count,
            "is_fallback": is_fallback,
            "is_partial": is_partial,
            "is_complete": True,
            "followup_eligible": False,
            "overall_interview_score": session.get('interview_score'),
            "interview_status": session.get('interview_status'),
            "interview_is_provisional": bool(session.get('interview_is_provisional', False)),
            "interview_practice_score": session.get('interview_practice_score'),
            "interview_scored_count": session.get('interview_scored_count'),
            "interview_unscored_count": session.get('interview_unscored_count', 0),
            "interview_partial_average": session.get('interview_partial_average'),
            "unscored_indices": get_unscored_interview_indices(),
            "missing_indices": [],
            "duplicate_indices": [],
            "workflow": _workflow_payload(wf),
        })


@interview_bp.route('/api/interview/followup/generate', methods=['POST'])
@limiter.limit("10 per minute")
def api_generate_followup():
    """Generates ONE bounded supplementary follow-up for a weak answered parent question."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "Invalid or missing JSON object."}), 400

    q_idx = _parse_question_index(data)
    if q_idx is None:
        return jsonify({"status": "error", "message": "Missing or invalid question_index."}), 400

    with try_session_submission_lock(_INTERVIEW_SESSION_LOCK) as acquired:
        if not acquired:
            return jsonify({"status": "error", "message": "A follow-up request is already in progress. Please wait."}), 409

        questions = session.get('interview_questions')
        if not isinstance(questions, list) or not questions or q_idx >= len(questions):
            return jsonify({"status": "error", "message": "No valid parent question found."}), 400

        interview_status = session.get('interview_status')
        if interview_status != STATUS_IN_PROGRESS:
            return jsonify({"status": "error", "message": "Follow-ups are available only while the interview is in progress."}), 409

        followups_map = _get_followups_map()
        if str(q_idx) in followups_map and followups_map[str(q_idx)].get('status') in ('offered', 'answered', 'skipped'):
            return jsonify({"status": "error", "message": "A follow-up already exists for this question."}), 409

        if _count_used_followups(followups_map) >= MAX_FOLLOWUPS_PER_INTERVIEW:
            return jsonify({"status": "error", "message": "Maximum follow-up limit reached for this interview."}), 409

        results = list(session.get('interview_results') or [])
        pos = find_result_position_for_index(results, q_idx)
        if pos is None:
            return jsonify({"status": "error", "message": "Parent question has not been answered yet."}), 400

        entry = results[pos]
        if not _is_followup_eligible(q_idx, entry, followups_map, interview_status, len(questions)):
            return jsonify({"status": "error", "message": "This answer is not eligible for a follow-up question."}), 400

        weak_dims = _weak_dimensions_from_feedback(entry.get('feedback'))
        q_obj = questions[q_idx]
        eval_ctx = _evaluation_context_from_session(q_obj)
        gen_res = generate_followup_question(
            original_question=entry.get('question') or q_obj.get('question', ''),
            candidate_answer=str(entry.get('answer', '')),
            weak_dimensions=weak_dims,
            category=eval_ctx['question_category'] if eval_ctx['question_category'] in ('HR', 'Technical') else 'Technical',
            difficulty=eval_ctx['difficulty'],
            interview_role=eval_ctx['interview_role'],
            experience_level=eval_ctx['experience_level'],
        )
        if gen_res.get('status') != 'success':
            return _ai_error_response(
                gen_res.get('message') or "Unable to generate a follow-up question right now.",
                result=gen_res,
            )

        record = InterviewFollowupRecord(
            parent_question_index=q_idx,
            question=gen_res['data']['question'],
            target_dimension=gen_res['data']['target_dimension'],
            category=eval_ctx['question_category'] if eval_ctx['question_category'] in ('HR', 'Technical') else 'Technical',
            difficulty=eval_ctx['difficulty'] if eval_ctx['difficulty'] in ('Easy', 'Medium', 'Hard') else 'Medium',
            generation_status='valid',
            status='offered',
            is_supplementary=True,
            created_at=time.time(),
        ).model_dump()

        followups_map[str(q_idx)] = record
        session['interview_followups'] = followups_map
        session.modified = True

        return jsonify({
            "status": "success",
            "followup": record,
            "followup_count": _count_used_followups(followups_map),
            "max_followups_per_interview": MAX_FOLLOWUPS_PER_INTERVIEW,
            "workflow": _workflow_payload(get_workflow_state()),
        })


@interview_bp.route('/api/interview/followup/answer', methods=['POST'])
@limiter.limit("15 per minute")
def api_answer_followup():
    """
    Evaluates a supplementary follow-up answer separately using Phase 4D rubric.
    Never modifies parent score, base question count, or official completion.
    """
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "Invalid or missing JSON object."}), 400

    try:
        ans_input = CandidateAnswerInput(
            answer=data.get('answer'),
            question_index=data.get('question_index') if 'question_index' in data else None,
        )
    except ValidationError as exc:
        return jsonify({"status": "error", "message": _first_validation_error(exc, "Invalid follow-up answer.")}), 400

    if ans_input.question_index is None:
        return jsonify({"status": "error", "message": "Missing or invalid question_index."}), 400
    q_idx = ans_input.question_index

    with try_session_submission_lock(_INTERVIEW_SESSION_LOCK) as acquired:
        if not acquired:
            return jsonify({"status": "error", "message": "A follow-up request is already in progress. Please wait."}), 409

        if session.get('interview_status') != STATUS_IN_PROGRESS:
            return jsonify({"status": "error", "message": "Follow-ups can only be answered while the interview is in progress."}), 409

        followups_map = _get_followups_map()
        rec = followups_map.get(str(q_idx))
        if not isinstance(rec, dict):
            return jsonify({"status": "error", "message": "No follow-up question found for this item."}), 400
        if rec.get('status') != 'offered':
            return jsonify({"status": "error", "message": "This follow-up has already been answered or skipped."}), 409

        questions = session.get('interview_questions') or []
        q_obj = questions[q_idx] if 0 <= q_idx < len(questions) else {}
        eval_ctx = _evaluation_context_from_session(q_obj)
        eval_result = evaluate_answer(
            rec['question'],
            ans_input.answer,
            operation="interview_followup_evaluate",
            **eval_ctx,
        )
        if eval_result.get('status') == 'error':
            return _ai_error_response(
                eval_result.get('message') or "Unable to evaluate follow-up answer right now.",
                result=eval_result,
            )

        feedback, _, _, _ = _pack_feedback(eval_result)
        feedback['is_supplementary_followup'] = True

        updated = dict(rec)
        updated['answer'] = ans_input.answer
        updated['feedback'] = feedback
        updated['status'] = 'answered'
        followups_map[str(q_idx)] = updated
        session['interview_followups'] = followups_map
        session.modified = True

        return jsonify({
            "status": "success",
            "followup": updated,
            "followup_count": _count_used_followups(followups_map),
            "overall_interview_score": session.get('interview_score'),
            "interview_status": session.get('interview_status'),
            "workflow": _workflow_payload(get_workflow_state()),
        })


@interview_bp.route('/api/interview/followup/skip', methods=['POST'])
@limiter.limit("20 per minute")
def api_skip_followup():
    """Marks an offered follow-up question as skipped without affecting completion."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "Invalid or missing JSON object."}), 400

    q_idx = _parse_question_index(data)
    if q_idx is None:
        return jsonify({"status": "error", "message": "Missing or invalid question_index."}), 400

    with try_session_submission_lock(_INTERVIEW_SESSION_LOCK) as acquired:
        if not acquired:
            return jsonify({"status": "error", "message": "A follow-up request is already in progress. Please wait."}), 409

        if session.get('interview_status') != STATUS_IN_PROGRESS:
            return jsonify({"status": "error", "message": "Follow-ups can only be skipped while the interview is in progress."}), 409

        followups_map = _get_followups_map()
        rec = followups_map.get(str(q_idx))
        if not isinstance(rec, dict):
            return jsonify({"status": "error", "message": "No follow-up question found for this item."}), 400
        if rec.get('status') == 'answered':
            return jsonify({"status": "error", "message": "An answered follow-up cannot be skipped."}), 409

        updated = dict(rec)
        updated['status'] = 'skipped'
        updated['generation_status'] = 'skipped'
        followups_map[str(q_idx)] = updated
        session['interview_followups'] = followups_map
        session.modified = True

        return jsonify({
            "status": "success",
            "followup": updated,
            "followup_count": _count_used_followups(followups_map),
            "workflow": _workflow_payload(get_workflow_state()),
        })
