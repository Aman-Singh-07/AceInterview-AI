import os
import re


def _read_static(rel_path):
    root = os.path.dirname(os.path.dirname(__file__))
    with open(os.path.join(root, rel_path), "r", encoding="utf-8") as fh:
        return fh.read()


class TestPhase2DUIAccessibility:
    def test_base_layout_accessibility_landmarks_and_dark_theme(self, client):
        res = client.get("/")
        assert res.status_code == 200
        html = res.get_data(as_text=True)

        csp = res.headers.get("Content-Security-Policy", "")
        assert "img-src 'self' data:" in csp
        assert 'data-bs-theme="dark"' in html
        assert 'class="skip-link' in html
        assert 'href="#main-content"' in html
        assert '<main id="main-content"' in html
        assert 'aria-label="Toggle navigation"' in html
        assert 'rel="noopener noreferrer"' in html

    def test_workflow_stepper_locks_analysis_until_resume_uploaded(self, client):
        res = client.get("/upload")
        assert res.status_code == 200
        html = res.get_data(as_text=True)

        assert 'aria-label="Assessment progress"' in html
        assert 'aria-current="step"' in html
        assert 'aria-disabled="true"' in html
        assert "1. Resume" in html
        assert "2. Analysis" in html

    def test_workflow_stepper_reflects_completed_and_outdated_stages(self, client, synthetic_pdf_bytes):
        import io
        up_res = client.post(
            "/api/upload",
            data={"role": "Backend Engineer", "resume": (io.BytesIO(synthetic_pdf_bytes), "candidate.pdf")},
            content_type="multipart/form-data",
        )
        assert up_res.status_code == 200
        filename = up_res.get_json()["filename"]

        with client.session_transaction() as sess:
            sess["analyzed_filename"] = filename
            sess["target_role"] = "Backend Engineer"
            sess["resume_status"] = "completed"
            sess["resume_analysis"] = {
                "ats_score": 82,
                "interview_score": 74,
                "is_fallback": False,
                "is_partial": False,
            }
            sess["last_review"] = {
                "total_score": 88,
                "logic_score": 35,
                "syntax_score": 18,
                "readability_score": 13,
                "complexity_score": 13,
                "edge_cases_score": 9,
                "language": "python",
                "time_complexity": "O(n)",
                "space_complexity": "O(n)",
                "logic_feedback": "Good",
                "syntax_feedback": "Valid",
                "readability_feedback": "Clear",
                "bugs": [],
                "improvements": [],
                "explanation": "Linear pass.",
                "is_fallback": False,
                "score_is_fallback": False,
            }
            sess["coding_status"] = "completed"
            sess["coding_score"] = 88
            sess["roadmap_stale"] = True
            sess["roadmap_status"] = "completed"
            sess["roadmap_data"] = {
                "career_readiness": 80,
                "roadmap": {"day_30": ["A"], "day_60": ["B"], "day_90": ["C"]},
                "is_fallback": False,
            }

        res = client.get(f"/dashboard?filename={filename}&role=Backend%20Engineer")
        assert res.status_code == 200
        dash_html = res.get_data(as_text=True)
        assert 'aria-disabled="true"' not in dash_html
        assert "is-completed" in dash_html
        assert "Outdated" in dash_html

    def test_upload_page_form_labels_and_recovery_controls(self, client):
        res = client.get("/upload")
        assert res.status_code == 200
        html = res.get_data(as_text=True)

        assert "<h1 " in html
        assert 'for="targetRole"' in html
        assert 'for="file-input"' in html
        assert 'id="clear-file-btn"' in html
        assert 'id="upload-another-btn"' in html
        assert 'id="error-alert"' in html
        assert 'aria-live="polite"' in html
        assert "5 MB" in html

    def test_interview_page_labels_progress_and_live_region(self, client):
        res = client.get("/interview")
        assert res.status_code == 200
        html = res.get_data(as_text=True)

        assert 'for="int-type"' in html
        assert 'for="int-diff"' in html
        assert 'for="int-count"' in html
        assert 'for="user-answer"' in html
        assert 'role="progressbar"' in html
        assert 'aria-live="polite"' in html

    def test_coding_and_coding_result_advisory_and_accessibility(self, client):
        res = client.get("/coding")
        assert res.status_code == 200
        coding_html = res.get_data(as_text=True)

        assert 'for="code-role"' in coding_html
        assert 'for="code-diff"' in coding_html
        assert 'for="language-select"' in coding_html
        assert 'for="code-editor"' in coding_html
        assert "Advisory Static Analysis" in coding_html

        with client.session_transaction() as sess:
            sess["last_review"] = {
                "total_score": 85,
                "logic_score": 34,
                "syntax_score": 18,
                "readability_score": 12,
                "complexity_score": 13,
                "edge_cases_score": 8,
                "language": "python",
                "time_complexity": "O(n)",
                "space_complexity": "O(1)",
                "logic_feedback": "Solid logic",
                "syntax_feedback": "Clean syntax",
                "readability_feedback": "Readable",
                "bugs": ["None observed"],
                "improvements": ["Add docstring"],
                "explanation": "Constant-space scan.",
                "is_fallback": False,
                "score_is_fallback": False,
            }

        res_result = client.get("/coding/result")
        assert res_result.status_code == 200
        result_html = res_result.get_data(as_text=True)
        assert result_html.count('role="progressbar"') == 5
        assert "Advisory Static Analysis" in result_html
        assert "Retry Coding Challenge" in result_html

    def test_dashboard_without_session_redirects_to_upload(self, client):
        res = client.get("/dashboard", follow_redirects=False)
        assert res.status_code == 302
        assert "/upload" in res.headers.get("Location", "")

        followed = client.get("/dashboard", follow_redirects=True)
        assert followed.status_code == 200
        assert "Please upload and analyze your resume first." in followed.get_data(as_text=True)

    def test_roadmap_and_report_accessibility_and_print_layout(self, client):
        with client.session_transaction() as sess:
            sess["resume_filename"] = "candidate.pdf"
            sess["target_role"] = "Software Engineer"

        res_rm = client.get("/roadmap")
        assert res_rm.status_code == 200
        rm_html = res_rm.get_data(as_text=True)
        assert 'for="coach-input"' in rm_html
        assert 'id="coach-chat-history"' in rm_html
        assert 'aria-live="polite"' in rm_html
        assert "Foundation &amp; Core Gaps" in rm_html
        assert "Applied Projects &amp; Practice" in rm_html
        assert "Mock Mastery &amp; Readiness" in rm_html
        assert 'href="/report"' in rm_html

        res_rep = client.get("/report")
        assert res_rep.status_code == 200
        rep_html = res_rep.get_data(as_text=True)
        assert '<meta name="viewport"' in rep_html
        assert "<header class=\"report-header\">" in rep_html
        assert "<main class=\"container report-container mx-auto\">" in rep_html
        assert "@page" in rep_html
        assert "@media print" in rep_html
        assert "#0043CE" in rep_html
        assert 'id="print-report-btn"' in rep_html
        assert "onclick=" not in rep_html.lower()

    def test_design_tokens_reduced_motion_and_safe_dom_scripts(self):
        main_css = _read_static("static/css/main.css")
        anim_css = _read_static("static/css/animations.css")
        interview_css = _read_static("static/css/interview.css")
        roadmap_css = _read_static("static/css/roadmap.css")
        upload_css = _read_static("static/css/upload.css")
        roadmap_js = _read_static("static/js/roadmap.js")
        interview_js = _read_static("static/js/interview.js")

        assert "--ibm-blue-text: #78A9FF;" in main_css
        assert "--text-secondary: #CBD5E1;" in main_css
        assert "--text-muted: #94A3B8;" in main_css
        assert "#75B798" in main_css
        assert "#EA868F" in main_css
        for css_text in (main_css, anim_css, interview_css, roadmap_css, upload_css):
            assert "prefers-reduced-motion: reduce" in css_text

        # Coach user bubbles must remain light text on blue background, not .text-dark
        assert "ms-auto text-dark" not in roadmap_js
        assert "ms-auto text-white" in roadmap_js
        assert "aria-valuenow" in interview_js

        for js_name in ("main.js", "upload.js", "dashboard.js", "interview.js", "coding.js", "roadmap.js", "report.js"):
            js_src = _read_static(f"static/js/{js_name}")
            assert re.search(r"\.innerHTML\b", js_src) is None
            assert "onclick=" not in js_src.lower()
