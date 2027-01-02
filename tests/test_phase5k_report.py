"""Focused regression tests for Phase 5K/5L Report (/report & /report/download)."""

import json
import re
import shutil
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def _read(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")


def _node_cmd():
    return shutil.which("node") or shutil.which("node.exe")


def _seed_full(client):
    with client.session_transaction() as sess:
        sess["uploaded_filename"] = "secret_resume_5l.pdf"
        sess["analyzed_filename"] = "secret_resume_5l.pdf"
        sess["target_role"] = "Backend Developer"
        sess["analyzed_role"] = "Backend Developer"
        sess["resume_status"] = "completed"
        sess["resume_is_fallback"] = False
        sess["resume_score_is_fallback"] = False
        sess["ats_score"] = 84
        sess["rubric_version"] = "role-v1.2"
        sess["assessment_confidence"] = "high"
        sess["technical_skills"] = ["Python", "SQL", "Flask"]
        sess["missing_skills"] = ["Sliding Window", "Caching"]
        sess["strengths"] = ["Clean API design"]
        sess["candidate_profile"] = {
            "schema_version": "1.0",
            "email": "private5l@example.com",
            "programming_languages": [{"name": "Python"}, {"name": "SQL"}],
            "projects": [{"title": "Ledger Service"}],
            "professional_experience": [{"role": "Backend Intern"}],
            "education": [{"degree": "B.Tech CS"}],
            "certifications": [],
        }
        sess["resume_fact_corrections"] = {
            "schema_version": "1.0",
            "edits": {
                "user:cloud_devops_tools:0123456789ab": {
                    "section": "cloud_devops_tools",
                    "action": "add",
                    "original": None,
                    "value": {"name": "Docker", "usage": "listed"},
                    "provenance": "user_corrected",
                    "verification_status": "user_corrected_unverified",
                }
            },
        }
        sess["resume_facts_confirmed"] = True
        sess["interview_status"] = "completed"
        sess["interview_score"] = 78
        sess["interview_questions"] = [
            {"id": 1, "category": "HR", "difficulty": "Medium", "question": "Describe a tight deadline."},
            {"id": 2, "category": "Technical", "difficulty": "Medium", "question": "Explain B-tree indexes."},
        ]
        sess["interview_results"] = [
            {
                "question_index": 0,
                "question": "Describe a tight deadline.",
                "answer": "RAW_HR_5L",
                "is_fallback": False,
                "score_is_fallback": False,
                "feedback": {
                    "rubric_type": "HR",
                    "score": 8,
                    "strengths": ["Clear prioritization"],
                    "weaknesses": ["Quantify final outcome"],
                    "interview_tip": "Use measurable impact metrics.",
                    "study_next": [{"topic": "STAR impact", "source": "ai_evaluation"}],
                },
            },
            {
                "question_index": 1,
                "question": "Explain B-tree indexes.",
                "answer": "RAW_TECH_5L",
                "is_fallback": False,
                "score_is_fallback": False,
                "feedback": {
                    "rubric_type": "Technical",
                    "score": 8,
                    "dimensions": [{"key": "clarity", "label": "Clarity", "applicable": True, "rating": 4}],
                    "strengths": ["Solid lookup explanation"],
                    "weaknesses": ["Mention write amplification"],
                    "interview_tip": "Highlight composite index ordering.",
                    "study_next": [{"topic": "Index selectivity", "source": "deterministic_fallback"}],
                },
            },
        ]
        sess["coding_status"] = "completed"
        sess["coding_score"] = 82
        sess["last_language"] = "python"
        sess["last_code"] = "RAW_CODE_5L()"
        sess["active_problem"] = {"title": "Running Total of an Array", "provenance": "curated_verified"}
        sess["coding_metadata"] = {"provenance": "curated_verified"}
        sess["last_review"] = {
            "logic_score": 32,
            "syntax_score": 18,
            "readability_score": 12,
            "complexity_score": 12,
            "edge_cases_score": 8,
            "time_complexity": "O(n)",
            "space_complexity": "O(n)",
            "improvements": ["Add empty-input comment"],
            "is_fallback": False,
            "score_is_fallback": False,
        }
        sess["planner_state"] = {
            "schema_version": "1.0",
            "profile": {"target_track": "backend_engineer", "weekly_hours": 6, "weak_topics": ["Dynamic Programming"]},
            "progress": {"dsa_arrays_strings": {"status": "self_reported_complete", "provenance": "self_reported"}},
        }
        sess["roadmap_status"] = "completed"
        sess["roadmap_stale"] = False
        sess["roadmap_is_fallback"] = False
        sess["overall_readiness"] = 81
        sess["roadmap_data"] = {
            "summary": "Balanced backend profile focusing on caching.",
            "priority_skills": ["Caching", "Database Indexing"],
        }


def test_report_and_download_parity_and_clean_identifiers(client):
    _seed_full(client)

    online = client.get("/report").get_data(as_text=True)
    dl_res = client.get("/report/download")
    assert dl_res.status_code == 200
    assert dl_res.headers.get("Content-Type") == "text/html; charset=utf-8"
    assert dl_res.headers.get("Content-Disposition") == 'attachment; filename="aceinterview-report.html"'
    assert "no-store" in dl_res.headers.get("Cache-Control", "")
    assert dl_res.headers.get("Pragma") == "no-cache"
    assert dl_res.headers.get("X-Content-Type-Options") == "nosniff"
    dl = dl_res.get_data(as_text=True)

    # Approved parity fields present in BOTH /report and /report/download
    for expected in (
        "Coding Review",
        "AI Static Code Review",
        "Spec Verified",
        "Parsed counts:",
        "Projects:",
        "Experience Entries:",
        "Education Entries:",
        "role-v1.2",
        "Reviewed &amp; confirmed",
        "Priority Skills (AI Roadmap):",
        "Caching, Database Indexing",
        "360 / 360 min",
        "Use measurable impact metrics.",
        "Highlight composite index ordering.",
        "12 original curated problems",
        "Spec Verified (Curated Problem)",
        "Time Complexity:",
        "Space Complexity:",
        "O(n)",
        "Server-verified DSA assessment: Not available",
        "Longest Distinct Character Segment",
        "Longest Increasing Subsequence Length",
        "Session preparation preferences",
        "Browser-local practice history (this device)",
        "Self-reported study plan progress",
    ):
        assert expected in online, f"Missing online: {expected}"
        assert expected in dl, f"Missing download: {expected}"

    # Zero visible raw problem IDs, raw provenance enums, session keys, or storage keys
    for page_name, html in (("online", online), ("download", dl)):
        main_html = html.split("<main", 1)[1].split("</main>", 1)[0]
        assert re.search(r"\(p\d{2}-[a-z-]+\)", main_html) is None, f"Raw problem ID in {page_name}"
        assert "curated_verified" not in main_html, f"Raw provenance enum in {page_name}"
        assert "session['" not in main_html and "session[&#39;" not in main_html, f"Raw session path in {page_name}"
        assert "localStorage['" not in main_html and "localStorage[&#39;" not in main_html, f"Raw storage key in {page_name}"

    # Accessible table markup: scope="col", scope="row", data-label
    for page_name, html in (("online", online), ("download", dl)):
        assert 'scope="col"' in html, page_name
        assert 'scope="row"' in html, page_name
        assert 'data-label="Skill / Topic"' in html, page_name
        assert 'data-label="Origin"' in html, page_name

    # Standalone offline download: zero script, zero inline handlers, zero external URLs
    assert "<script" not in dl.lower()
    assert re.search(r"\son[a-z]+\s*=", dl, flags=re.I) is None
    assert re.search(r'(?:src|href)\s*=\s*["\']https?://', dl, flags=re.I) is None
    assert re.search(r'url\(\s*["\']?https?://', dl, flags=re.I) is None
    assert "private5l@example.com" not in dl
    assert "RAW_CODE_5L" not in dl
    assert "RAW_HR_5L" not in dl


def test_download_preserves_provisional_failed_fallback_in_progress_unassessed(client):
    with client.session_transaction() as sess:
        sess["resume_status"] = "fallback"
        sess["resume_is_fallback"] = True
        sess["ats_score"] = None
        sess["interview_status"] = "provisional"
        sess["interview_is_provisional"] = True
        sess["interview_score"] = None
        sess["coding_status"] = "failed"
        sess["coding_score"] = None
        sess["roadmap_status"] = "completed"
        sess["roadmap_stale"] = True

    dl = client.get("/report/download").get_data(as_text=True)
    assert "Fallback Result (Not Scored)" in dl
    assert "Provisional (Practice Only)" in dl
    assert "Failed (Not Scored)" in dl
    assert "AI Roadmap: Outdated" in dl
    assert "0/3 stages" in dl
    assert "Assessment Average: Unassessed" in dl
    main_dl = dl.split("<main", 1)[1].split("</main>", 1)[0]
    assert re.search(r"(?<!\d)0%", main_dl) is None


def test_report_css_wrapping_mobile_cards_and_print_contract():
    css = _read("static/css/progress_report.css")
    dl = _read("templates/report_download.html")
    assert "overflow-wrap: anywhere" not in css
    assert "overflow-wrap: anywhere" not in dl
    assert "overflow-wrap: break-word" in css
    assert "overflow-wrap: break-word" in dl
    assert "content: attr(data-label)" in css
    assert "content: attr(data-label)" in dl
    assert "#0B6F66" in css
    assert "@page" in css and "@media print" in css
    assert "pr-touch-btn" in css and "min-height: 44px" in css
    assert "pr-header-badge" in css


def test_report_js_formats_problem_titles_without_raw_ids():
    node = _node_cmd()
    assert node is not None
    report_js = (REPO / "static" / "js" / "report.js").resolve().as_uri()
    script = f"""
globalThis.document = {{ addEventListener() {{}} }};
const {{ formatProblemDisplayName, formatLanguageLabel }} = await import({json.dumps(report_js)});
console.log(JSON.stringify({{
  p01: formatProblemDisplayName('p01-running-total'),
  p12: formatProblemDisplayName('p12-longest-increasing-subseq'),
  unk: formatProblemDisplayName('p99-custom-example-task'),
  js: formatLanguageLabel('javascript'),
  py: formatLanguageLabel('python'),
  cpp: formatLanguageLabel('cpp'),
}}));
"""
    proc = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    out = json.loads(proc.stdout.strip())
    assert out == {
        "p01": "Running Total of an Array",
        "p12": "Longest Increasing Subsequence Length",
        "unk": "Custom Example Task",
        "js": "JavaScript",
        "py": "Python",
        "cpp": "C++",
    }
