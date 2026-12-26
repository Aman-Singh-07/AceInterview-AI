"""
routes/progress_report_routes.py

Read-only Flask blueprint for AceInterview AI Phase 7:
Evidence-Based Preparation Progress Review (/progress-report).

Guarantees:
- Preserves the existing `/report` route and 6-state official workflow untouched.
- Strictly read-only: NEVER mutates session data, scores, or completion states.
- ZERO LLM / external API calls, zero paid services, zero analytics.
- Omits raw resume files, contact details, source code, hidden tests, reference
  solutions, internal paths, and session tokens.
"""

from flask import Blueprint, jsonify, render_template, session

from schemas.planner import PLANNER_SESSION_KEY
from services.progress_report import build_progress_report
from utils.session_manager import get_assessment_summary

progress_report_bp = Blueprint("progress_report", __name__)


def _assemble_report() -> dict:
    summary = get_assessment_summary()
    return build_progress_report(
        summary,
        session.get(PLANNER_SESSION_KEY),
        interview_results=session.get("interview_results"),
        interview_questions=session.get("interview_questions"),
        active_problem=session.get("active_problem"),
        last_review=session.get("last_review"),
        last_language=session.get("last_language"),
    )


@progress_report_bp.route("/progress-report", methods=["GET"])
def progress_report_page():
    """Renders the print-friendly evidence-based preparation progress review."""
    report = _assemble_report()
    return render_template("progress_report.html", report=report)


@progress_report_bp.route("/api/progress-report", methods=["GET"])
def api_get_progress_report():
    """Returns read-only deterministic progress report JSON (zero AI calls)."""
    return jsonify({"status": "success", "data": _assemble_report()})
