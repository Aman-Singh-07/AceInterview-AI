import pytest
from flask import session
from utils.session_manager import (
    save_resume_analysis,
    is_resume_already_analyzed,
    get_full_resume_profile,
    save_interview_score,
    finalize_interview_score,
    save_coding_score,
    get_coding_score,
    save_overall_readiness,
    get_overall_readiness,
    get_candidate_profile,
    get_skills_summary,
    clear_pipeline_state,
    check_session_expiration
)
import time

def test_save_resume_analysis_and_retrieval(app):
    with app.test_request_context():
        # Setup mock granite output
        formatted_data = {
            'ats_score': '85',
            'interview_score': '80',
            'technical_skills': ['Python'],
            'missing_skills': ['Docker'],
            'strengths': ['System Design'],
            'candidate_summary': 'Great engineer',
            'improvements': ['Testing'],
            'recommended_topics': ['CI/CD'],
            'suggestions': ['Learn K8s']
        }
        
        # Test save
        save_resume_analysis(formatted_data, "Backend Engineer", filename="resume.pdf")
        
        # Check explicit session flags
        assert session.modified is True
        
        # Test is_resume_already_analyzed
        assert is_resume_already_analyzed("resume.pdf", "Backend Engineer") is True
        assert is_resume_already_analyzed("other.pdf", "Backend Engineer") is False
        
        # Test full profile reconstruction
        profile = get_full_resume_profile()
        assert profile['target_role'] == "Backend Engineer"
        assert profile['ats_score'] == 85
        assert profile['technical_skills'] == ['Python']
        assert profile['improvements'] == ['Testing']

def test_finalize_interview_score(app):
    with app.test_request_context():
        # Mixed results with missing/unscored entry must NOT count as completed
        mixed = [
            {"feedback": {"score": 8}},
            {"feedback": {"score": "7"}},
            {"feedback": {"score": 9}},
            {"feedback": {"invalid": "missing"}},
        ]
        finalize_interview_score(mixed)
        assert session.get('interview_status') == 'fallback'
        assert session.get('interview_score') is None
        assert session.get('interview_scored_count') == 3
        assert session.get('interview_unscored_count') == 1
        assert session.get('interview_partial_average') == 80

        # Fully valid results (including genuine 0) keep exact formula: (8+7+9+0)/4 * 10 = 60
        valid = [
            {"feedback": {"score": 8}},
            {"feedback": {"score": "7"}},
            {"feedback": {"score": 9}},
            {"feedback": {"score": 0}},
        ]
        finalize_interview_score(valid)
        assert session.get('interview_status') == 'completed'
        assert session.get('interview_score') == 60
        assert session.get('interview_unscored_count') == 0

def test_coding_score_precedence(app):
    with app.test_request_context():
        # Unattempted -> None (no fabricated default)
        assert get_coding_score() is None

        # Last review fallback when coding_score not set explicitly
        session['last_review'] = {'total_score': 90}
        assert get_coding_score() == 90

        # Explicit save (including legitimate 0)
        save_coding_score(0)
        assert get_coding_score() == 0

        save_coding_score(95)
        assert get_coding_score() == 95


def test_overall_readiness(app):
    with app.test_request_context():
        assert get_overall_readiness() is None
        save_overall_readiness(0)
        assert get_overall_readiness() == 0
        save_overall_readiness(88)
        assert get_overall_readiness() == 88

def test_get_skills_summary(app):
    with app.test_request_context():
        # Default state must be truthful, never inventing generic skills
        skills, missing = get_skills_summary()
        assert "Not identified" in skills
        assert "General programming" not in skills
        assert "Not yet identified" in missing
        
        # Populated state
        session['technical_skills'] = ['Go', 'Rust']
        session['missing_skills'] = ['AWS']
        skills, missing = get_skills_summary()
        assert skills == "Go, Rust"
        assert missing == "AWS"

def test_clear_pipeline_state(app):
    with app.test_request_context():
        session['target_role'] = "Engineer"
        session['ats_score'] = 100
        session['other_key'] = "keep_me"
        
        clear_pipeline_state()
        
        assert 'target_role' not in session
        assert 'ats_score' not in session
        assert session.get('other_key') == "keep_me"
        assert 'pipeline_start_time' in session

def test_check_session_expiration(app):
    with app.test_request_context():
        # Set old start time (25 hours ago)
        session['pipeline_start_time'] = time.time() - (25 * 3600)
        session['target_role'] = "Engineer"
        
        check_session_expiration()
        
        # Should have cleared pipeline
        assert 'target_role' not in session
