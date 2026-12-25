from flask import Blueprint, render_template, redirect, flash
from utils.session_manager import get_assessment_summary, get_stage_access

report_bp = Blueprint('report', __name__)


@report_bp.route('/report', methods=['GET'])
def generate_report():
    """Renders a printable report summarizing real candidate assessment states and scores."""
    allowed, redirect_url, reason = get_stage_access('report')
    if not allowed:
        flash(reason, "prereq_report")
        return redirect(redirect_url)

    summary = get_assessment_summary()

    report_data = {
        "role": summary['target_role'],
        "ats_score": summary['ats_score'],
        "resume_status": summary['resume_status'],
        "resume_is_partial": summary['resume_is_partial'],
        "resume_predicted_interview_score": summary['resume_predicted_interview_score'],
        "interview_score": summary['interview_score'],
        "interview_status": summary['interview_status'],
        "interview_is_partial": summary['interview_is_partial'],
        "coding_score": summary['coding_score'],
        "coding_status": summary['coding_status'],
        "coding_is_partial": summary['coding_is_partial'],
        "deterministic_aggregate_score": summary['deterministic_aggregate_score'],
        "readiness": summary['overall_readiness'],
        "roadmap_status": summary['roadmap_status'],
        "roadmap_stale": summary['roadmap_stale'],
    }
    return render_template('report.html', data=report_data)
