from flask import Blueprint, render_template
from utils.session_manager import (
    get_candidate_profile,
    get_coding_score,
    get_overall_readiness,
)

report_bp = Blueprint('report', __name__)

@report_bp.route('/report', methods=['GET'])
def generate_report():
    """Renders a printable report summarizing all REAL candidate scores."""
    profile = get_candidate_profile()

    report_data = {
        "role": profile['target_role'],
        "ats_score": profile['ats_score'],
        "interview_score": profile['interview_score'],
        "coding_score": get_coding_score(),
        "readiness": get_overall_readiness(),
    }
    return render_template('report.html', data=report_data)
