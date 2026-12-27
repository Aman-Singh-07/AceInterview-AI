"""
routes/progress_report_routes.py

Legacy compatibility redirect for /progress-report -> consolidated /report
(Phase 9D Workstream B) and read-only JSON endpoint /api/progress-report.
"""

from flask import Blueprint, jsonify, make_response, redirect

from routes.report_routes import assemble_consolidated_report

progress_report_bp = Blueprint("progress_report", __name__)


@progress_report_bp.route("/progress-report", methods=["GET"])
def progress_report_page():
    """Redirects legacy /progress-report links cleanly to the unified /report view."""
    return redirect("/report", code=302)


@progress_report_bp.route("/api/progress-report", methods=["GET"])
def api_get_progress_report():
    """Returns read-only deterministic consolidated report JSON (zero AI calls)."""
    resp = make_response(
        jsonify({"status": "success", "data": assemble_consolidated_report()}),
        200,
    )
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["Pragma"] = "no-cache"
    return resp
