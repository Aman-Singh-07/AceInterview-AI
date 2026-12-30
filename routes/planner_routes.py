"""
routes/planner_routes.py

Flask blueprint for AceInterview AI Phase 6:
Personalized DSA Roadmap & Career Guidance (/planner).

Security & integrity guarantees:
- Zero AI/LLM calls, zero external network calls, zero paid APIs.
- All state is isolated per server-side Flask session (`session['planner_state']`).
- All mutating endpoints are CSRF-protected (global CSRFProtect), rate-limited,
  and validated with strict Pydantic v2 `extra="forbid"` models.
- Never modifies official resume, interview, coding, AI roadmap, or report keys.
- Browser-local practice results are never accepted to complete milestones or
  alter server-side scores.
"""

from datetime import datetime, timezone
from flask import Blueprint, jsonify, redirect, request, session
from pydantic import ValidationError

from extensions import limiter
from schemas.planner import (
    MAX_ACTION_ENTRIES,
    MAX_CUSTOM_TRACK_SKILLS,
    MAX_PROGRESS_ENTRIES,
    PLANNER_SESSION_KEY,
    PROVENANCE_SELF_REPORTED,
    CustomTrackSkillInput,
    PlanRegenerateInput,
    PlannerResetInput,
    PreparationProfileInput,
    RecommendationActionInput,
    RoadmapProgressUpdate,
)
from services.roadmap_planner import (
    CAREER_TRACKS,
    build_planner_state,
    get_valid_item_ids,
    make_custom_skill_record,
    normalize_stored_state,
)
from utils.session_manager import ensure_session_started_at, get_assessment_summary

planner_bp = Blueprint("planner", __name__)


def _first_validation_error(exc: ValidationError, fallback: str) -> str:
    errors = exc.errors()
    if errors and isinstance(errors[0].get("msg"), str):
        msg = errors[0]["msg"]
        if msg.startswith("Value error, "):
            return msg[len("Value error, "):]
        return msg
    return fallback


def _get_json_object():
    raw_body = request.get_data()
    if not raw_body:
        return {}, None
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return None, "Invalid JSON object."
    return payload, None


def _save_stored_state(state: dict) -> None:
    now_iso = datetime.now(timezone.utc).isoformat()
    if not state.get("created_at"):
        state["created_at"] = now_iso
    state["updated_at"] = now_iso
    session[PLANNER_SESSION_KEY] = state
    ensure_session_started_at()
    session.modified = True


def _current_payload() -> dict:
    stored = normalize_stored_state(session.get(PLANNER_SESSION_KEY))
    summary = get_assessment_summary()
    return build_planner_state(stored, summary)


_VALID_PLANNER_TABS = frozenset({"overview", "ai", "dsa", "track", "weekly", "profile"})


@planner_bp.route("/planner", methods=["GET"])
def planner_page():
    """
    Legacy compatibility redirect into the unified Preparation Workspace (/roadmap).
    Preserves optional ?tab=... query strings without blocking when AI is unavailable.
    """
    raw_tab = str(request.args.get("tab") or "").strip().lower()
    if raw_tab in _VALID_PLANNER_TABS:
        return redirect(f"/roadmap?tab={raw_tab}#study-planner", code=302)
    return redirect("/roadmap#study-planner", code=302)


@planner_bp.route("/api/planner/state", methods=["GET"])
def api_get_planner_state():
    """Returns deterministic planner state for the current session (zero LLM calls)."""
    return jsonify({"status": "success", "data": _current_payload()})


@planner_bp.route("/api/planner/profile", methods=["POST"])
@limiter.limit("30 per minute")
def api_update_planner_profile():
    """Updates user-provided preparation preferences in the caller's session."""
    data, err = _get_json_object()
    if err:
        return jsonify({"status": "error", "message": err}), 400
    try:
        prof = PreparationProfileInput(**data)
    except ValidationError as exc:
        return jsonify({"status": "error", "message": _first_validation_error(exc, "Invalid preparation profile.")}), 400

    stored = normalize_stored_state(session.get(PLANNER_SESSION_KEY))
    updated_prof = dict(stored["profile"])
    for key, val in prof.model_dump(exclude_unset=True).items():
        if val is None or val == "" or (isinstance(val, list) and len(val) == 0):
            updated_prof.pop(key, None)
        else:
            updated_prof[key] = val
    stored["profile"] = updated_prof
    _save_stored_state(stored)
    return jsonify({"status": "success", "data": _current_payload()})


@planner_bp.route("/api/planner/progress", methods=["POST"])
@limiter.limit("60 per minute")
def api_update_planner_progress():
    """Updates manual self-reported status on a DSA topic or career-track skill."""
    data, err = _get_json_object()
    if err:
        return jsonify({"status": "error", "message": err}), 400
    try:
        upd = RoadmapProgressUpdate(**data)
    except ValidationError as exc:
        return jsonify({"status": "error", "message": _first_validation_error(exc, "Invalid progress update.")}), 400

    stored = normalize_stored_state(session.get(PLANNER_SESSION_KEY))
    payload = build_planner_state(stored, get_assessment_summary())
    active_track_id = payload["profile"]["target_track"]
    valid_ids = get_valid_item_ids(stored, active_track_id)
    if upd.item_id not in valid_ids:
        return jsonify({"status": "error", "message": "Unknown roadmap or track item identifier."}), 404

    progress_map = dict(stored["progress"])
    if upd.status == "not_started" and not upd.note:
        progress_map.pop(upd.item_id, None)
    else:
        if upd.item_id not in progress_map and len(progress_map) >= MAX_PROGRESS_ENTRIES:
            return jsonify({"status": "error", "message": "Maximum stored progress entries reached."}), 400
        # Always enforce self_reported provenance server-side.
        progress_map[upd.item_id] = {
            "status": upd.status,
            "provenance": PROVENANCE_SELF_REPORTED,
            "note": upd.note or "",
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
    stored["progress"] = progress_map
    # If manually completed, remove any stale dismiss/postpone entry.
    if upd.status == "self_reported_complete":
        stored["recommendation_actions"].pop(upd.item_id, None)
    _save_stored_state(stored)
    return jsonify({"status": "success", "data": _current_payload()})


@planner_bp.route("/api/planner/recommendation/action", methods=["POST"])
@limiter.limit("60 per minute")
def api_recommendation_action():
    """Dismisses, postpones, or restores a recommendation item."""
    data, err = _get_json_object()
    if err:
        return jsonify({"status": "error", "message": err}), 400
    try:
        inp = RecommendationActionInput(**data)
    except ValidationError as exc:
        return jsonify({"status": "error", "message": _first_validation_error(exc, "Invalid recommendation action.")}), 400

    stored = normalize_stored_state(session.get(PLANNER_SESSION_KEY))
    payload = build_planner_state(stored, get_assessment_summary())
    if inp.item_id not in get_valid_item_ids(stored, payload["profile"]["target_track"]):
        return jsonify({"status": "error", "message": "Unknown roadmap or track item identifier."}), 404

    actions = dict(stored["recommendation_actions"])
    if inp.action == "restore":
        actions.pop(inp.item_id, None)
    else:
        if inp.item_id not in actions and len(actions) >= MAX_ACTION_ENTRIES:
            return jsonify({"status": "error", "message": "Maximum deferred recommendations reached."}), 400
        actions[inp.item_id] = {
            "action": inp.action,
            "reason": inp.reason or "",
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
    stored["recommendation_actions"] = actions
    _save_stored_state(stored)
    return jsonify({"status": "success", "data": _current_payload()})


@planner_bp.route("/api/planner/track/skill", methods=["POST"])
@limiter.limit("30 per minute")
def api_edit_track_skill():
    """Adds/removes custom track skills or hides/restores default skills."""
    data, err = _get_json_object()
    if err:
        return jsonify({"status": "error", "message": err}), 400
    try:
        inp = CustomTrackSkillInput(**data)
    except ValidationError as exc:
        return jsonify({"status": "error", "message": _first_validation_error(exc, "Invalid track edit.")}), 400

    stored = normalize_stored_state(session.get(PLANNER_SESSION_KEY))
    custom_map = dict(stored["custom_track_skills"])
    hidden_map = dict(stored["hidden_default_skills"])
    track_custom = list(custom_map.get(inp.track_id) or [])
    track_hidden = list(hidden_map.get(inp.track_id) or [])
    default_ids = {s["id"] for s in CAREER_TRACKS[inp.track_id]["skills"]}

    if inp.action == "add":
        if not inp.title:
            return jsonify({"status": "error", "message": "A skill title is required to add a custom skill."}), 400
        if len(track_custom) >= MAX_CUSTOM_TRACK_SKILLS:
            return jsonify({"status": "error", "message": f"At most {MAX_CUSTOM_TRACK_SKILLS} custom skills allowed per track."}), 400
        rec = make_custom_skill_record(inp.track_id, inp.title, inp.why_it_matters, inp.estimated_hours)
        if any(item.get("id") == rec["id"] for item in track_custom):
            return jsonify({"status": "error", "message": "That custom skill already exists in this track."}), 409
        track_custom.append(rec)
        custom_map[inp.track_id] = track_custom
    elif inp.action == "remove":
        if not inp.skill_id:
            return jsonify({"status": "error", "message": "skill_id is required to remove a custom skill."}), 400
        before = len(track_custom)
        track_custom = [item for item in track_custom if item.get("id") != inp.skill_id]
        if len(track_custom) == before:
            return jsonify({"status": "error", "message": "Custom skill not found in this track."}), 404
        custom_map[inp.track_id] = track_custom
        stored["progress"].pop(inp.skill_id, None)
        stored["recommendation_actions"].pop(inp.skill_id, None)
    elif inp.action == "hide_default":
        if not inp.skill_id or inp.skill_id not in default_ids:
            return jsonify({"status": "error", "message": "Default skill not found in this track."}), 404
        if inp.skill_id not in track_hidden:
            track_hidden.append(inp.skill_id)
        hidden_map[inp.track_id] = track_hidden
    elif inp.action == "restore_default":
        if not inp.skill_id or inp.skill_id not in default_ids:
            return jsonify({"status": "error", "message": "Default skill not found in this track."}), 404
        hidden_map[inp.track_id] = [sid for sid in track_hidden if sid != inp.skill_id]
    elif inp.action == "reset_track":
        for item in track_custom:
            cid = item.get("id")
            if isinstance(cid, str):
                stored["progress"].pop(cid, None)
                stored["recommendation_actions"].pop(cid, None)
        custom_map.pop(inp.track_id, None)
        hidden_map.pop(inp.track_id, None)

    stored["custom_track_skills"] = custom_map
    stored["hidden_default_skills"] = hidden_map
    _save_stored_state(stored)
    return jsonify({"status": "success", "data": _current_payload()})


@planner_bp.route("/api/planner/plan/regenerate", methods=["POST"])
@limiter.limit("30 per minute")
def api_regenerate_plan():
    """Regenerates the weekly plan using a calm missed-task recovery strategy."""
    data, err = _get_json_object()
    if err:
        return jsonify({"status": "error", "message": err}), 400
    try:
        inp = PlanRegenerateInput(**data)
    except ValidationError as exc:
        return jsonify({"status": "error", "message": _first_validation_error(exc, "Invalid plan request.")}), 400

    stored = normalize_stored_state(session.get(PLANNER_SESSION_KEY))
    stored["last_recovery_strategy"] = inp.strategy
    prof = dict(stored["profile"])
    if inp.weekly_hours is not None:
        prof["weekly_hours"] = inp.weekly_hours
    if inp.intensity is not None:
        prof["intensity"] = inp.intensity
    if inp.target_date is not None:
        prof["target_date"] = inp.target_date
    stored["profile"] = prof

    if inp.strategy == "restore_postponed":
        stored["recommendation_actions"] = {}
        stored["last_recovery_strategy"] = "redistribute_next_week"

    _save_stored_state(stored)
    return jsonify({"status": "success", "data": _current_payload()})


@planner_bp.route("/api/planner/reset", methods=["POST"])
@limiter.limit("20 per minute")
def api_reset_planner():
    """Resets planner data without affecting official resume/interview/coding/report scores."""
    data, err = _get_json_object()
    if err:
        return jsonify({"status": "error", "message": err}), 400
    try:
        inp = PlannerResetInput(**data)
    except ValidationError as exc:
        return jsonify({"status": "error", "message": _first_validation_error(exc, "Invalid reset request.")}), 400

    if inp.scope == "all":
        session.pop(PLANNER_SESSION_KEY, None)
        session.modified = True
    else:
        stored = normalize_stored_state(session.get(PLANNER_SESSION_KEY))
        if inp.scope == "profile":
            stored["profile"] = {}
        elif inp.scope == "progress":
            stored["progress"] = {}
            stored["recommendation_actions"] = {}
        elif inp.scope == "tracks":
            stored["custom_track_skills"] = {}
            stored["hidden_default_skills"] = {}
        _save_stored_state(stored)

    return jsonify({"status": "success", "data": _current_payload()})
