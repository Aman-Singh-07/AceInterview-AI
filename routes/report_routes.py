from flask import Blueprint, make_response, render_template, session

from extensions import limiter
from schemas.planner import PLANNER_SESSION_KEY
from services.progress_report import build_progress_report
from utils.session_manager import get_assessment_summary, get_resume_fact_corrections

report_bp = Blueprint('report', __name__)


def assemble_consolidated_report() -> dict:
    """
    Single server-side read-only assembly of the consolidated Evaluation &
    Progress Review report (Phase 9D). Never calls external AI, never mutates
    session state, and omits raw transcripts, source code, filenames, PII, and
    internal session identifiers.
    """
    summary = get_assessment_summary()
    has_resume = bool(
        session.get('uploaded_filename')
        or session.get('analyzed_filename')
        or summary['resume_status'] != 'not_attempted'
    )
    return build_progress_report(
        summary,
        session.get(PLANNER_SESSION_KEY),
        interview_results=session.get('interview_results'),
        interview_questions=session.get('interview_questions'),
        active_problem=session.get('active_problem'),
        last_review=session.get('last_review'),
        last_language=session.get('last_language'),
        resume_fact_corrections=get_resume_fact_corrections(),
        resume_facts_confirmed=bool(session.get('resume_facts_confirmed', False)),
        roadmap_data=session.get('roadmap_data') if isinstance(session.get('roadmap_data'), dict) else None,
        has_resume=has_resume,
    )


@report_bp.route('/report', methods=['GET'])
def generate_report():
    """Renders the unified consolidated evaluation & preparation progress report."""
    report = assemble_consolidated_report()
    resp = make_response(
        render_template('report.html', data=report['official_stages'], report=report),
        200,
    )
    resp.headers['Cache-Control'] = 'no-store'
    resp.headers['Pragma'] = 'no-cache'
    return resp


@report_bp.route('/report/download', methods=['GET'])
@limiter.limit("30 per minute")
def download_report():
    """
    Direct downloadable self-contained HTML report (Phase 9D Workstream C).

    - Built strictly from server-side session data in memory (zero temp files,
      zero client-supplied report content, zero path parameters).
    - Self-contained HTML with inline print-ready CSS, zero <script> tags, and
      zero external CDN links so it opens offline and prints cleanly to PDF.
    - Explicit Content-Type, safe fixed filename, nosniff, and no-store caching.
    """
    report = assemble_consolidated_report()
    html_bytes = render_template(
        'report_download.html',
        data=report['official_stages'],
        report=report,
    ).encode('utf-8')
    resp = make_response(html_bytes, 200)
    resp.headers['Content-Type'] = 'text/html; charset=utf-8'
    resp.headers['Content-Disposition'] = 'attachment; filename="aceinterview-report.html"'
    resp.headers['Cache-Control'] = 'no-store'
    resp.headers['Pragma'] = 'no-cache'
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    return resp
