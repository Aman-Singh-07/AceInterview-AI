import hashlib
import json
import time
from flask import Blueprint, current_app, make_response, render_template, request, jsonify, session, redirect, flash
from pydantic import ValidationError

from config import CODE_RUNNER_LIMITS, CODE_RUNNER_PROTOCOL_VERSION, validate_code_runner_origin
from agents.clients.granite_client import get_last_ai_error_meta, is_watsonx_configured
from agents.coding.coding_agent import generate_coding_problem
from agents.coding.code_review import review_code
from schemas.coding import (
    CODING_SCHEMA_VERSION,
    CodingGenerateInput,
    CodingSessionMetadata,
    CodingSubmission,
    SUPPORTED_LANGUAGES as _SCHEMA_SUPPORTED_LANGUAGES,
    AXIS_LIMITS,
    generate_problem_id,
    is_valid_active_problem,
    validate_strict_axis_int,
)
from services.problem_bank import (
    build_session_problem_payload,
    get_verified_problem_public,
    list_verified_problems,
)
from utils.session_manager import (
    STATUS_COMPLETED,
    STATUS_FAILED,
    STATUS_FALLBACK,
    STATUS_IN_PROGRESS,
    STATUS_PROVISIONAL,
    get_assessment_summary,
    get_skills_summary,
    get_workflow_state,
    start_coding_session,
    save_coding_result,
    mark_coding_failed,
    try_session_submission_lock,
)

coding_bp = Blueprint('coding', __name__)
from extensions import limiter

SUPPORTED_LANGUAGES = dict(_SCHEMA_SUPPORTED_LANGUAGES)

# Shared per-session lock serializing coding generate and submit mutations in-process.
# Note: in-process threading locks do not coordinate across multiple OS workers/replicas.
_CODING_SESSION_LOCK = 'coding_session'

_PERMITTED_SUBMIT_STATUSES = (STATUS_IN_PROGRESS, STATUS_FAILED, STATUS_FALLBACK)

_RESULT_NEUTRAL_TEXT = {
    "syntax_feedback": "Syntax feedback was unavailable in this AI response.",
    "logic_feedback": "Logic feedback was unavailable in this AI response.",
    "readability_feedback": "Readability feedback was unavailable in this AI response.",
    "time_complexity": "Unknown",
    "space_complexity": "Unknown",
    "explanation": "Static review summary was unavailable because the AI response was incomplete or could not be parsed.",
}


def _has_preservable_coding_session():
    """Returns True when a completed or in-progress coding attempt should survive a failed replacement generate."""
    status = session.get('coding_status')
    has_problem = is_valid_active_problem(session.get('active_problem'))
    if status == STATUS_IN_PROGRESS and has_problem:
        return True
    if status == STATUS_COMPLETED and (
        has_problem or session.get('coding_score') is not None or 'last_review' in session
    ):
        return True
    return False


def _coding_ai_error_response(message, result=None):
    cat = (result or {}).get("error_category") or (result or {}).get("failure_category")
    if not cat:
        cat = get_last_ai_error_meta().get("category")
    payload = {"status": "error", "message": message}
    if cat:
        payload["error_category"] = cat
    return jsonify(payload), 503


def _first_validation_error(exc: ValidationError, fallback: str) -> str:
    errors = exc.errors()
    if errors and isinstance(errors[0].get("msg"), str):
        msg = errors[0]["msg"]
        if msg.startswith("Value error, "):
            return msg[len("Value error, "):]
        return msg
    return fallback


def _build_safe_review_for_display(raw_review):
    """
    Normalizes stored `last_review` for rendering WITHOUT injecting placeholder
    numeric scores (such as FALLBACK_REVIEW's total_score=55).
    """
    src = dict(raw_review) if isinstance(raw_review, dict) else {}
    missing_fields = list(src.get('missing_fields')) if isinstance(src.get('missing_fields'), list) else []

    is_fallback = bool(src.get('is_fallback', False))
    score_is_fallback = bool(src.get('score_is_fallback', False) or is_fallback)
    eval_status = src.get('evaluation_status')
    if eval_status in ('fallback', 'not_evaluable'):
        score_is_fallback = True

    safe = dict(src)
    safe['language'] = str(src.get('language') or 'Python')
    safe['review_mode'] = 'static_review'

    axis_invalid = False
    valid_axes = {}
    for axis_key, max_val in AXIS_LIMITS.items():
        if axis_key not in src or src.get(axis_key) is None:
            safe[axis_key] = None
            missing_fields.append(axis_key)
            axis_invalid = True
        else:
            try:
                v = validate_strict_axis_int(src.get(axis_key), axis_key, max_val)
                safe[axis_key] = v
                valid_axes[axis_key] = v
            except ValueError:
                safe[axis_key] = None
                missing_fields.append(axis_key)
                axis_invalid = True

    raw_total = src.get('total_score')
    if score_is_fallback or is_fallback:
        safe['total_score'] = None
        safe['score_is_fallback'] = True
    elif len(valid_axes) == len(AXIS_LIMITS):
        safe['total_score'] = sum(valid_axes.values())
        safe['score_is_fallback'] = False
    elif isinstance(raw_total, int) and not isinstance(raw_total, bool) and 0 <= raw_total <= 100 and not axis_invalid:
        safe['total_score'] = raw_total
        safe['score_is_fallback'] = False
    else:
        safe['total_score'] = None
        safe['score_is_fallback'] = True
        score_is_fallback = True

    for str_key, default_text in _RESULT_NEUTRAL_TEXT.items():
        val = src.get(str_key)
        if not isinstance(val, str) or not val.strip():
            safe[str_key] = default_text
            missing_fields.append(str_key)
        else:
            safe[str_key] = val.strip()

    for list_key in ('bugs', 'improvements'):
        val = src.get(list_key)
        if not isinstance(val, list):
            safe[list_key] = []
            missing_fields.append(list_key)
        else:
            safe[list_key] = [str(x).strip() for x in val if isinstance(x, str) and x.strip()]

    safe['is_fallback'] = is_fallback
    safe['is_partial'] = bool(src.get('is_partial', False))
    safe['score_is_fallback'] = score_is_fallback
    safe['evaluation_status'] = eval_status or (
        'fallback' if is_fallback else ('not_evaluable' if score_is_fallback else ('partial' if safe['is_partial'] else 'valid'))
    )
    safe['missing_fields'] = list(dict.fromkeys(missing_fields))
    return safe


@coding_bp.route('/coding', methods=['GET'])
def coding_setup():
    """
    Renders the coding studio directly (no resume/AI lock). The 12 verified
    curated DSA problems remain usable independently of Watsonx credentials.
    """
    wf = get_workflow_state()
    has_resume_analysis = bool(wf.get('resume_completed'))
    target_role = session.get('target_role', 'Software Engineer') if has_resume_analysis else 'Software Engineer'
    runner_origin = validate_code_runner_origin(
        current_app.config.get('CODE_RUNNER_ORIGIN'),
        is_production=bool(current_app.config.get('IS_PRODUCTION', False)),
        raise_on_invalid=False,
    )
    request_origin = request.host_url.rstrip('/').lower()
    if runner_origin and runner_origin.lower() == request_origin:
        # Never treat the Flask origin as an isolated cross-origin runner.
        runner_origin = ""
    return render_template(
        'coding.html',
        target_role=target_role,
        has_resume_analysis=has_resume_analysis,
        ai_configured=is_watsonx_configured(),
        code_runner_origin=runner_origin,
        code_runner_protocol_version=current_app.config.get(
            'CODE_RUNNER_PROTOCOL_VERSION', CODE_RUNNER_PROTOCOL_VERSION
        ),
        code_runner_limits=current_app.config.get('CODE_RUNNER_LIMITS', CODE_RUNNER_LIMITS),
    )


def _etag_json_response(payload, max_age=60, no_store=False):
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    etag = '"' + hashlib.sha256(body.encode("utf-8")).hexdigest()[:24] + '"'
    cache_val = "private, no-store" if no_store else f"private, max-age={max_age}"
    if request.headers.get("If-None-Match") == etag:
        resp = make_response("", 304)
        resp.headers["ETag"] = etag
        resp.headers["Cache-Control"] = cache_val
        if no_store:
            resp.headers["Pragma"] = "no-cache"
            resp.headers["Expires"] = "0"
        return resp
    resp = make_response(body, 200)
    resp.headers["Content-Type"] = "application/json; charset=utf-8"
    resp.headers["ETag"] = etag
    resp.headers["Cache-Control"] = cache_val
    if no_store:
        resp.headers["Pragma"] = "no-cache"
        resp.headers["Expires"] = "0"
    return resp


@coding_bp.route('/api/coding/problems', methods=['GET'])
def api_list_coding_problems():
    """Lists verified curated coding problems (metadata only; zero reference solutions)."""
    difficulty = request.args.get('difficulty', '').strip() or None
    topic = request.args.get('topic', '').strip() or None
    role = request.args.get('role', '').strip() or None
    query = request.args.get('q', '').strip()[:120] or None

    profile = get_assessment_summary()
    try:
        listing = list_verified_problems(
            difficulty=difficulty,
            topic=topic,
            role=role,
            query=query,
            target_role=profile.get('target_role'),
            technical_skills=profile.get('technical_skills'),
            missing_skills=profile.get('missing_skills'),
        )
    except ValueError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 400
    except OSError:
        return jsonify({"status": "error", "message": "Problem catalogue is temporarily unavailable."}), 503

    # Problem list ordering incorporates session role/skills/gaps -> never cache
    return _etag_json_response({"status": "success", **listing}, no_store=True)


@coding_bp.route('/api/coding/problems/<problem_id>', methods=['GET'])
def api_get_coding_problem(problem_id):
    """Returns public details and curated public practice tests for one verified problem."""
    try:
        payload = get_verified_problem_public(problem_id)
    except ValueError:
        return jsonify({"status": "error", "message": "Problem payload exceeds response limits."}), 500
    except OSError:
        return jsonify({"status": "error", "message": "Problem catalogue is temporarily unavailable."}), 503

    if payload is None:
        return jsonify({"status": "error", "message": "Verified problem not found."}), 404

    return _etag_json_response({"status": "success", "data": payload}, max_age=300)


@coding_bp.route('/api/coding/problems/<problem_id>/select', methods=['POST'])
@limiter.limit("20 per minute")
def api_select_coding_problem(problem_id):
    """
    Activates a verified curated problem in the server-side coding session,
    clearing stale prior coding state and invalidating downstream roadmap.
    Never exposes reference solutions and never treats browser practice as an
    official server-verified score.
    """
    with try_session_submission_lock(_CODING_SESSION_LOCK) as acquired:
        if not acquired:
            return jsonify({
                "status": "error",
                "message": "A coding session update is already in progress. Please wait.",
            }), 409

        try:
            pair = build_session_problem_payload(problem_id)
        except OSError:
            return jsonify({"status": "error", "message": "Problem catalogue is temporarily unavailable."}), 503

        if pair is None:
            return jsonify({"status": "error", "message": "Verified problem not found."}), 404

        session_prob, public_prob = pair
        role = session.get('target_role') or 'Software Engineer'
        metadata = CodingSessionMetadata(
            schema_version=CODING_SCHEMA_VERSION,
            problem_id=public_prob['problem_id'],
            problem_version=public_prob['problem_version'],
            content_origin=public_prob['content_origin'],
            test_suite_version=public_prob['test_suite_version'],
            verification_status=public_prob['verification_status'],
            public_test_suite_id=public_prob['public_test_suite_id'],
            role=str(role).strip()[:100] or 'Software Engineer',
            difficulty=public_prob['difficulty'],
            provenance='curated_verified',
            is_fallback=False,
            is_partial=False,
            eligible_for_official_score=True,
            review_mode='static_review',
            started_at=time.time(),
        ).model_dump()

        start_coding_session(session_prob, metadata=metadata)
        return jsonify({
            "status": "success",
            "data": public_prob,
            "provenance": "curated_verified",
            "verification_status": "verified",
            "coding_metadata": metadata,
        })


@coding_bp.route('/api/coding/generate', methods=['POST'])
@limiter.limit("5 per minute")
def api_generate_coding():
    raw_body = request.get_data()
    data = request.get_json(silent=True)
    if (raw_body and data is None) or (data is not None and not isinstance(data, dict)):
        return jsonify({"status": "error", "message": "Invalid JSON object."}), 400
    data = data or {}

    try:
        gen_input = CodingGenerateInput(
            role=data.get('role'),
            difficulty=data.get('difficulty', 'Medium'),
        )
    except ValidationError as exc:
        return jsonify({
            "status": "error",
            "message": _first_validation_error(exc, "Invalid coding challenge configuration."),
        }), 400

    # Authoritative server-side role policy (COD-08):
    # Prevent overriding the analyzed resume's target_role when present.
    raw_session_role = session.get('target_role')
    has_session_role = isinstance(raw_session_role, str) and bool(raw_session_role.strip())
    session_role = raw_session_role.strip()[:100] if has_session_role else None

    if has_session_role:
        if gen_input.role and gen_input.role.lower() != session_role.lower():
            return jsonify({
                "status": "error",
                "message": "Coding challenge role must match the analyzed target role.",
            }), 400
        role = session_role
    else:
        role = gen_input.role or 'Software Engineer'

    with try_session_submission_lock(_CODING_SESSION_LOCK) as acquired:
        if not acquired:
            return jsonify({
                "status": "error",
                "message": "A coding session update is already in progress. Please wait.",
            }), 409

        skills, missing = get_skills_summary()
        result = generate_coding_problem(role, skills, missing, gen_input.difficulty)

        if result['status'] == 'success' and isinstance(result.get('data'), dict):
            prob = dict(result['data'])
            is_fb = bool(result.get('is_fallback', prob.get('is_fallback', False)))
            is_pt = bool(result.get('is_partial', prob.get('is_partial', False)))
            provenance = result.get('provenance') or prob.get('provenance') or (
                'fallback' if is_fb else ('ai_partial' if is_pt else 'ai_generated')
            )
            eligible = bool(result.get('eligible_for_official_score', not is_fb)) and not is_fb
            problem_id = prob.get('problem_id') or generate_problem_id()
            prob['problem_id'] = problem_id
            prob['schema_version'] = prob.get('schema_version') or CODING_SCHEMA_VERSION
            prob['is_fallback'] = is_fb
            prob['is_partial'] = is_pt and not is_fb
            prob['provenance'] = provenance

            metadata = CodingSessionMetadata(
                schema_version=CODING_SCHEMA_VERSION,
                problem_id=problem_id,
                role=role,
                difficulty=gen_input.difficulty,
                provenance=provenance,
                is_fallback=is_fb,
                is_partial=is_pt and not is_fb,
                eligible_for_official_score=eligible,
                review_mode='static_review',
                started_at=time.time(),
            ).model_dump()

            start_coding_session(prob, metadata=metadata)
            response_payload = dict(result)
            response_payload['data'] = prob
            response_payload['is_fallback'] = is_fb
            response_payload['is_partial'] = is_pt and not is_fb
            response_payload['provenance'] = provenance
            response_payload['ai_verification_label'] = 'AI-Generated — Unverified'
            response_payload['eligible_for_official_score'] = eligible
            response_payload['coding_metadata'] = metadata
            return jsonify(response_payload)

        if not _has_preservable_coding_session():
            mark_coding_failed()
        return _coding_ai_error_response(
            result.get('message') or "Failed to generate coding problem. Please try again.",
            result=result,
        )


@coding_bp.route('/api/coding/submit', methods=['POST'])
@limiter.limit("5 per minute")
def api_submit_code():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "Invalid or missing JSON object"}), 400

    try:
        submission = CodingSubmission(
            code=data.get('code'),
            language=data.get('language', 'python'),
        )
    except ValidationError as exc:
        return jsonify({
            "status": "error",
            "message": _first_validation_error(exc, "Invalid code submission."),
        }), 400

    code = submission.code
    language_label = SUPPORTED_LANGUAGES[submission.language]

    with try_session_submission_lock(_CODING_SESSION_LOCK) as acquired:
        if not acquired:
            return jsonify({
                "status": "error",
                "message": "A coding session update is already in progress. Please wait.",
            }), 409

        # COD-03: require a structurally valid active problem in server-side session.
        problem = session.get('active_problem')
        if not is_valid_active_problem(problem):
            return jsonify({
                "status": "error",
                "message": "No active coding problem. Please generate a challenge before submitting code.",
            }), 409

        coding_status = session.get('coding_status')
        if coding_status in (STATUS_COMPLETED, STATUS_PROVISIONAL):
            return jsonify({
                "status": "error",
                "message": "This coding challenge has already been submitted. Generate a new challenge to try again.",
            }), 409
        if coding_status not in _PERMITTED_SUBMIT_STATUSES:
            return jsonify({
                "status": "error",
                "message": "No active in-progress coding challenge. Please generate a challenge first.",
            }), 409

        title = problem['title']
        desc = problem['problem']
        examples = problem.get('examples') if isinstance(problem.get('examples'), list) else []
        constraints = problem.get('constraints') if isinstance(problem.get('constraints'), list) else []
        desc_parts = [desc]
        if examples:
            desc_parts.append("Examples:\n" + "\n".join(f"- {e}" for e in examples))
        if constraints:
            desc_parts.append("Constraints:\n" + "\n".join(f"- {c}" for c in constraints))
        full_problem_desc = "\n\n".join(desc_parts)

        review_result = review_code(
            title,
            full_problem_desc,
            code,
            language=language_label,
            problem_id=problem.get('problem_id'),
        )

        if review_result['status'] == 'success':
            is_fallback = bool(review_result.get('is_fallback', False))
            is_partial = bool(review_result.get('is_partial', False))
            score_is_fallback = bool(review_result.get('score_is_fallback', False))
            session['last_language'] = language_label
            save_coding_result(
                review_result['data'],
                code,
                is_fallback=is_fallback,
                is_partial=is_partial,
                score_is_fallback=score_is_fallback,
            )
            return jsonify({
                "status": "success",
                "redirect": "/coding/result",
                "coding_status": session.get('coding_status'),
                "coding_is_provisional": bool(session.get('coding_is_provisional', False)),
                "is_fallback": is_fallback,
                "is_partial": is_partial,
                "score_is_fallback": score_is_fallback,
                "evaluation_status": review_result.get('evaluation_status', 'valid'),
            })

        mark_coding_failed()
        return _coding_ai_error_response(
            review_result.get('message') or "Failed to evaluate code. Please try again.",
            result=review_result,
        )


@coding_bp.route('/coding/result', methods=['GET'])
def coding_result():
    if 'last_review' not in session:
        flash("Please complete a coding challenge before viewing results.", "warning")
        return redirect('/coding')

    raw_review = session.get('last_review')
    safe_review = _build_safe_review_for_display(raw_review)
    problem = session.get('active_problem', {})
    coding_metadata = session.get('coding_metadata')
    coding_is_provisional = bool(session.get('coding_is_provisional', False))
    return render_template(
        'coding_result.html',
        review=safe_review,
        problem=problem,
        coding_metadata=coding_metadata,
        coding_is_provisional=coding_is_provisional,
    )