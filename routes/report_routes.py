from flask import Blueprint, render_template, session
from utils.session_manager import (
    STATUS_COMPLETED,
    get_assessment_summary,
)

report_bp = Blueprint('report', __name__)


@report_bp.route('/report', methods=['GET'])
def generate_report():
    """
    Renders a printable report summarizing real candidate assessment states and
    scores at any preparation stage. Never fabricates scores or readiness
    percentages for skipped, stale, failed, fallback, or unassessed sections.
    """
    summary = get_assessment_summary()
    has_resume = bool(session.get('uploaded_filename') or session.get('analyzed_filename') or summary['resume_status'] != 'not_attempted')

    unassessed_stages = []
    if summary['ats_score'] is None:
        unassessed_stages.append("Resume Analysis")
    if summary['interview_score'] is None:
        unassessed_stages.append("Mock Interview")
    if summary['coding_score'] is None:
        unassessed_stages.append("Coding Assessment")

    completed_stage_count = 3 - len(unassessed_stages)
    valid_readiness = (
        summary['overall_readiness']
        if (
            summary['roadmap_status'] == STATUS_COMPLETED
            and not summary['roadmap_stale']
            and not summary['roadmap_is_fallback']
            and summary['overall_readiness'] is not None
        )
        else None
    )
    is_partial_report = bool(unassessed_stages or valid_readiness is None)

    report_data = {
        "role": summary['target_role'] if has_resume else (
            (summary.get('interview_metadata') or {}).get('interview_role') or "Not specified yet"
        ),
        "has_any_assessment": completed_stage_count > 0,
        "completed_stage_count": completed_stage_count,
        "unassessed_stages": unassessed_stages,
        "is_partial_report": is_partial_report,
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
        "readiness": valid_readiness,
        "roadmap_status": summary['roadmap_status'],
        "roadmap_stale": summary['roadmap_stale'],
        "roadmap_is_fallback": summary['roadmap_is_fallback'],
    }
    return render_template('report.html', data=report_data)
