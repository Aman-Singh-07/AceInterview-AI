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
        assert 'data-theme-preference="system"' in html
        assert 'data-bs-theme="light"' in html
        assert 'theme_init.js' in html
        assert 'class="skip-link' in html
        assert 'href="#main-content"' in html
        assert '<main id="main-content"' in html
        assert 'aria-label="Toggle navigation"' in html
        assert 'rel="noopener noreferrer"' in html

    def test_single_navbar_locks_analysis_until_resume_uploaded(self, client):
        # Phase 9C-B2: Navbar exposes non-blocking navigation to all preparation stages
        # without aria-disabled lock spans, plus the Start Fresh session control.
        res = client.get("/upload")
        assert res.status_code == 200
        html = res.get_data(as_text=True)

        assert 'aria-label="Primary navigation"' in html
        assert 'aria-current="page"' in html
        assert 'aria-disabled="true"' not in html
        assert 'data-action="start-fresh-opportunity"' in html
        assert "workflow-stepper" not in html
        for label in ("Resume", "Interview", "Code", "Plan", "Report"):
            assert label in html

    def test_single_navbar_unlocks_dashboard_after_resume_upload(self, client, synthetic_pdf_bytes):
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
            sess["analyzed_role"] = "Backend Engineer"
            sess["target_role"] = "Backend Engineer"
            sess["resume_status"] = "completed"
            sess["ats_score"] = 82
            sess["resume_predicted_interview_score"] = 74

        res = client.get("/dashboard")
        assert res.status_code == 200
        dash_html = res.get_data(as_text=True)
        # Phase 9C-B2: Navbar links stay navigable across stages while completion
        # checkmarks remain gated on verified server-side stage completion.
        assert 'href="/dashboard"' in dash_html
        assert 'href="/interview"' in dash_html
        assert 'href="/coding"' in dash_html
        assert 'href="/roadmap"' in dash_html
        assert 'href="/report"' in dash_html
        # Navbar itself must expose zero aria-disabled lock spans
        assert 'aria-disabled="true"' not in dash_html.split("</nav>")[0]
        assert "workflow-stepper" not in dash_html
        assert "Estimated ATS Match" in dash_html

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
        with client.session_transaction() as sess:
            sess["analyzed_filename"] = "candidate.pdf"
            sess["resume_status"] = "completed"
            sess["ats_score"] = 80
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
        with client.session_transaction() as sess:
            sess["analyzed_filename"] = "candidate.pdf"
            sess["resume_status"] = "completed"
            sess["ats_score"] = 80
        res = client.get("/coding")
        assert res.status_code == 200
        coding_html = res.get_data(as_text=True)

        assert 'for="code-role"' in coding_html
        assert 'for="code-diff"' in coding_html
        assert 'for="language-select"' in coding_html
        assert 'for="code-editor"' in coding_html
        assert "AI-assisted static review" in coding_html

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
        assert "AI-assisted static review" in result_html
        assert "Retry Coding Challenge" in result_html

    def test_dashboard_without_session_redirects_to_upload(self, client):
        res = client.get("/dashboard", follow_redirects=False)
        assert res.status_code == 302
        assert "/upload" in res.headers.get("Location", "")

        followed = client.get("/dashboard", follow_redirects=True)
        assert followed.status_code == 200
        assert "Please upload and analyze your resume first." in followed.get_data(as_text=True)

    def test_roadmap_and_report_accessibility_and_print_layout(self, client):
        # State 5: Roadmap unlocked, Final Report still locked
        with client.session_transaction() as sess:
            sess["analyzed_filename"] = "candidate.pdf"
            sess["target_role"] = "Software Engineer"
            sess["resume_status"] = "completed"
            sess["ats_score"] = 80
            sess["interview_status"] = "completed"
            sess["interview_score"] = 76
            sess["coding_status"] = "completed"
            sess["coding_score"] = 84

        res_rm = client.get("/roadmap")
        assert res_rm.status_code == 200
        rm_html = res_rm.get_data(as_text=True)
        assert 'for="coach-input"' in rm_html
        assert 'id="coach-chat-history"' in rm_html
        assert 'aria-live="polite"' in rm_html
        assert "Foundation and Skill Development" in rm_html
        assert "Practical Projects and Applied Learning" in rm_html
        assert "Interview Preparation and Career Readiness" in rm_html
        # Phase 9C-B2: Partial report link is accessible even before roadmap completes
        assert 'href="/report"' in rm_html
        assert 'id="report-locked-note"' in rm_html

        # State 6: Roadmap completed unlocks Final Report
        with client.session_transaction() as sess:
            sess["roadmap_status"] = "completed"
            sess["overall_readiness"] = 82

        res_rm_done = client.get("/roadmap")
        assert 'href="/report"' in res_rm_done.get_data(as_text=True)

        res_rep = client.get("/report")
        assert res_rep.status_code == 200
        rep_html = res_rep.get_data(as_text=True)
        assert '<meta name="viewport"' in rep_html
        assert '<header class="report-header pr-header">' in rep_html
        assert rep_html.count("<main ") == 1  # Single landmark (from base.html)
        assert 'class="container report-container pr-sheet p-3 p-md-5 mx-auto"' in rep_html
        # Phase 9E: On-screen /report follows the active theme (no forced light override)
        assert '<div class="pr-body p-2 p-md-4">' in rep_html
        assert 'id="print-report-btn"' in rep_html
        assert 'id="download-report-btn"' in rep_html
        assert "onclick=" not in rep_html.lower()
        # Print rules moved into shared progress_report.css and self-contained download template
        pr_css = _read_static("static/css/progress_report.css")
        dl_tpl = _read_static("templates/report_download.html")
        for src in (pr_css, dl_tpl):
            assert "@page" in src
            assert "@media print" in src
            assert "#0B6F66" in src

    def test_design_tokens_reduced_motion_and_safe_dom_scripts(self):
        main_css = _read_static("static/css/main.css")
        anim_css = _read_static("static/css/animations.css")
        interview_css = _read_static("static/css/interview.css")
        roadmap_css = _read_static("static/css/roadmap.css")
        upload_css = _read_static("static/css/upload.css")
        roadmap_js = _read_static("static/js/roadmap.js")
        interview_js = _read_static("static/js/interview.js")

        assert "--link-text: #6FD3C5;" in main_css
        assert "--text-secondary: #A9B1B9;" in main_css
        assert "--text-muted: #8F99A2;" in main_css
        assert "--status-success: #6FD39A;" in main_css
        assert "--status-error: #F48C85;" in main_css
        for css_text in (main_css, anim_css, interview_css, roadmap_css, upload_css):
            assert "prefers-reduced-motion: reduce" in css_text

        # Coach bubbles use semantic dual-theme classes (no hardcoded inline colors)
        assert "ms-auto text-dark" not in roadmap_js
        assert "coach-msg-user" in roadmap_js
        assert "coach-msg-ai" in roadmap_js
        assert "aria-valuenow" in interview_js

        for js_name in ("theme_init.js", "main.js", "upload.js", "dashboard.js", "interview.js", "coding.js", "roadmap.js", "report.js"):
            js_src = _read_static(f"static/js/{js_name}")
            assert re.search(r"\.innerHTML\b", js_src) is None
            assert "onclick=" not in js_src.lower()
