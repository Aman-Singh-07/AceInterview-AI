"""
tests/test_phase9d_consolidation.py

Comprehensive regression tests for AceInterview AI Phase 9D:
- Workstream A: Unified Roadmap + Study Planner (/roadmap) & /planner redirect
- Workstream B: Consolidated Progress + Final Report (/report) & /progress-report redirect
- Workstream C: Direct self-contained HTML report download (GET /report/download)
"""

from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re


class _IdCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag.lower())
        for k, v in attrs:
            if k == "id" and v:
                self.ids.append(v)


def _seed_full_consolidated_session(client):
    quote = "Built Python Flask REST APIs with PostgreSQL"
    with client.session_transaction() as sess:
        sess["uploaded_filename"] = "resume_secret_candidate_file_9d.pdf"
        sess["analyzed_filename"] = "resume_secret_candidate_file_9d.pdf"
        sess["target_role"] = "Backend Developer"
        sess["analyzed_role"] = "Backend Developer"
        sess["resume_status"] = "completed"
        sess["resume_is_fallback"] = False
        sess["resume_score_is_fallback"] = False
        sess["ats_score"] = 86
        sess["rubric_version"] = "role-v1.2"
        sess["scoring_engine_version"] = "ats-det-v1.2"
        sess["technical_skills"] = ["Python", "Flask", "PostgreSQL"]
        sess["missing_skills"] = ["Caching", "Redis"]
        sess["strengths"] = ["Structured backend projects"]
        sess["improvements"] = ["Add latency metrics"]
        sess["candidate_profile"] = {
            "schema_version": "1.0",
            "email": "PRIVATE_9D_EMAIL@EXAMPLE.ORG",
            "phone": "+1-555-888-7777",
            "programming_languages": [
                {"name": "Python", "usage": "demonstrated", "evidence": {"source_ref": "L1", "quote": quote, "verification_status": "verified"}},
            ],
            "frameworks": [
                {"name": "Flask", "usage": "demonstrated", "evidence": {"source_ref": "L1", "quote": quote, "verification_status": "verified"}},
            ],
            "projects": [
                {"title": "Ledger Service", "technologies": ["Python", "Flask"]},
            ],
            "professional_experience": [
                {"role": "Junior Backend Dev", "organization": "Acme Systems"},
            ],
            "internships": [
                {"role": "SWE Intern", "organization": "Beta Labs"},
                {"role": "API Intern", "organization": "Gamma Tech"},
            ],
            "education": [
                {"degree": "B.Tech CS"},
            ],
            "certifications": [],
        }
        sess["resume_fact_corrections"] = {
            "schema_version": "1.0",
            "updated_at": "2026-12-27T08:00:00+00:00",
            "edits": {
                "user:cloud_devops_tools:0123456789ab": {
                    "section": "cloud_devops_tools",
                    "action": "add",
                    "original": None,
                    "value": {"name": "Docker", "usage": "listed"},
                    "provenance": "user_corrected",
                    "verification_status": "user_corrected_unverified",
                    "edited_at": "2026-12-27T08:00:00+00:00",
                }
            },
        }
        sess["resume_facts_confirmed"] = True
        sess["interview_status"] = "completed"
        sess["interview_score"] = 80
        sess["interview_questions"] = [
            {"id": 1, "category": "HR", "difficulty": "Medium", "question": "Tell me about a tough deadline."},
            {"id": 2, "category": "Technical", "difficulty": "Medium", "question": "Explain database indexing."},
        ]
        sess["interview_results"] = [
            {
                "question_index": 0,
                "question": "Tell me about a tough deadline.",
                "answer": "RAW_HR_TRANSCRIPT_DO_NOT_LEAK",
                "is_fallback": False,
                "score_is_fallback": False,
                "feedback": {
                    "rubric_type": "HR",
                    "score": 8,
                    "strengths": ["Clear ownership"],
                    "weaknesses": ["Quantify final impact"],
                    "interview_tip": "Reach me at leak@example.com or focus on STAR outcomes.",
                    "study_next": [
                        {"topic": "STAR impact framing", "reason": "Add concrete metrics", "kind": "missed_concept", "source": "ai_evaluation"},
                    ],
                },
            },
            {
                "question_index": 1,
                "question": "Explain database indexing.",
                "answer": "RAW_TECH_TRANSCRIPT_DO_NOT_LEAK",
                "is_fallback": False,
                "score_is_fallback": False,
                "feedback": {
                    "rubric_type": "Technical",
                    "score": 8,
                    "dimensions": [
                        {"key": "technical_correctness", "label": "Technical Correctness", "weight": 0.3, "applicable": True, "rating": 4, "rationale": "Accurate B-tree note."},
                    ],
                    "strengths": ["Solid B-tree explanation"],
                    "weaknesses": ["Discuss write amplification"],
                    "interview_tip": "Mention composite index ordering.",
                    "study_next": [
                        {"topic": "Composite index selectivity", "reason": "Deepen query-plan fluency", "kind": "additional_practice", "source": "deterministic_fallback"},
                    ],
                },
            },
        ]
        sess["coding_status"] = "completed"
        sess["coding_score"] = 84
        sess["last_language"] = "python"
        sess["last_code"] = "SECRET_CODE_SUBMISSION_9D_XYZ()"
        sess["active_problem"] = {"title": "Sliding Window Log", "provenance": "curated_verified"}
        sess["last_review"] = {
            "logic_score": 34,
            "syntax_score": 18,
            "readability_score": 12,
            "complexity_score": 12,
            "edge_cases_score": 8,
            "time_complexity": "O(n)",
            "space_complexity": "O(n)",
            "improvements": ["Guard against empty window input"],
            "is_fallback": False,
            "score_is_fallback": False,
        }
        sess["roadmap_status"] = "completed"
        sess["roadmap_stale"] = False
        sess["roadmap_is_fallback"] = False
        sess["overall_readiness"] = 83
        sess["roadmap_data"] = {
            "summary": "Balanced backend profile ready to focus on caching and indexing.",
            "priority_skills": ["Redis", "Database Indexing"],
            "overall_readiness": 83,
        }


def test_legacy_redirects_and_allowlisted_tabs(client):
    r1 = client.get("/planner", follow_redirects=False)
    assert r1.status_code == 302
    assert r1.headers["Location"].endswith("/roadmap#study-planner")

    r2 = client.get("/planner?tab=dsa", follow_redirects=False)
    assert r2.status_code == 302
    assert r2.headers["Location"].endswith("/roadmap?tab=dsa#study-planner")

    # Malicious or unknown tab param is dropped cleanly
    r3 = client.get("/planner?tab=<script>evil</script>", follow_redirects=False)
    assert r3.status_code == 302
    assert r3.headers["Location"].endswith("/roadmap#study-planner")

    r4 = client.get("/progress-report", follow_redirects=False)
    assert r4.status_code == 302
    assert r4.headers["Location"].endswith("/report")

    # API contracts remain intact with no-store on progress report API
    assert client.get("/api/planner/state").status_code == 200
    pr_api = client.get("/api/progress-report")
    assert pr_api.status_code == 200
    assert "no-store" in pr_api.headers.get("Cache-Control", "")


def test_unified_roadmap_no_duplicate_ids_and_works_without_ai(client, monkeypatch):
    monkeypatch.setenv("WATSONX_API_KEY", "")
    monkeypatch.setenv("WATSONX_PROJECT_ID", "")

    res = client.get("/roadmap")
    assert res.status_code == 200
    html = res.get_data(as_text=True)

    parser = _IdCollector()
    parser.feed(html)
    dupes = [i for i in set(parser.ids) if parser.ids.count(i) > 1]
    assert dupes == [], f"Duplicate HTML IDs in /roadmap: {dupes}"
    assert parser.tags.count("main") == 1

    # All unified workspace sections present without AI credentials
    for marker in (
        'id="workspace-overview"',
        'id="workspace-roadmap"',
        'id="tab-ai"',
        'id="tab-dsa"',
        'id="tab-track"',
        'id="study-planner"',
        'id="pl-preferences-details"',
        'id="workspace-tasks"',
        'id="pl-unified-tasks"',
        'id="roadmap-ai-unconfigured-notice"',
        'id="initial-planner-state"',
        "text-nowrap",
    ):
        assert marker in html, f"Missing marker in unified /roadmap: {marker}"

    # Navbar has exactly one Roadmap and one Report link (no duplicates)
    nav = html.split("</nav>")[0]
    assert nav.count('href="/roadmap"') == 1
    assert nav.count('href="/report"') == 1
    assert 'href="/planner"' not in nav
    assert 'href="/progress-report"' not in nav


def test_task_lifecycle_and_ai_roadmap_regeneration_preserves_planner_state(client, mock_granite_ai):
    _seed_full_consolidated_session(client)

    # Customize profile, add custom skill, complete + reopen + complete task, postpone another
    assert client.post("/api/planner/profile", json={"weekly_hours": 8, "target_track": "backend_engineer"}).status_code == 200
    assert client.post("/api/planner/track/skill", json={
        "track_id": "backend_engineer",
        "action": "add",
        "title": "Idempotency Keys",
        "estimated_hours": 2,
    }).status_code == 200
    assert client.post("/api/planner/progress", json={"item_id": "dsa_arrays_strings", "status": "in_progress"}).status_code == 200
    assert client.post("/api/planner/progress", json={"item_id": "dsa_arrays_strings", "status": "self_reported_complete"}).status_code == 200
    # Reopen and complete again
    assert client.post("/api/planner/progress", json={"item_id": "dsa_arrays_strings", "status": "not_started"}).status_code == 200
    assert client.post("/api/planner/progress", json={"item_id": "dsa_arrays_strings", "status": "self_reported_complete"}).status_code == 200
    assert client.post("/api/planner/recommendation/action", json={"item_id": "dsa_hash_maps", "action": "postpone"}).status_code == 200

    # Mark roadmap stale and trigger AI regeneration
    with client.session_transaction() as sess:
        sess["roadmap_stale"] = True
    mock_granite_ai.return_value = (json.dumps({
        "overall_readiness": 85,
        "summary": "Refreshed roadmap after update.",
        "priority_skills": ["Redis"],
        "day_30_plan": ["Review caching"],
        "day_60_plan": ["Build API"],
        "day_90_plan": ["Mock rounds"],
        "projects": ["Rate limiter"],
        "certifications": [],
        "resources": [],
        "motivation": "Keep steady.",
    }), None)
    gen = client.post("/api/roadmap/generate", json={})
    assert gen.status_code == 200

    # All planner state must survive AI roadmap regeneration untouched
    state = client.get("/api/planner/state").get_json()["data"]
    assert state["profile"]["weekly_hours"] == 8
    assert state["profile"]["target_track"] == "backend_engineer"
    assert state["progress_summary"]["dsa_self_reported_complete"] == 1
    arrays = next(x for x in state["dsa_roadmap"] if x["id"] == "dsa_arrays_strings")
    assert arrays["status"] == "self_reported_complete"
    assert any(s["title"] == "Idempotency Keys" and s["is_custom"] for s in state["career_track"]["skills"])
    assert any(d["id"] == "dsa_hash_maps" and d["action"] == "postpone" for d in state["recommendations"]["deferred"])


def test_consolidated_report_sections_provenance_and_experience_sum(client, mock_granite_ai):
    _seed_full_consolidated_session(client)
    res = client.get("/report")
    assert res.status_code == 200
    assert "no-store" in res.headers.get("Cache-Control", "")
    html = res.get_data(as_text=True)

    parser = _IdCollector()
    parser.feed(html)
    assert parser.tags.count("main") == 1
    assert 'data-bs-theme="light"' in html

    # All Sections A-I + Provenance Matrix present
    for heading in (
        "A. Preparation Overview",
        "B. Resume Assessment",
        "C. Skill-Gap Analysis &amp; Roadmap Summary",
        "D. HR &amp; Behavioral Interview Evaluation",
        "E. Technical Interview Evaluation",
        "F. Coding Practice Outcomes",
        "G. Strengths &amp; Areas for Improvement",
        "H. Unassessed &amp; Skipped Areas",
        "I. Recommended Next Steps",
        "Evidence Provenance Matrix",
    ):
        assert heading in html, f"Missing report heading: {heading}"

    # Verify Phase 9C-C fact-review provenance, split HR/Tech, study_next fallback label, and PII redaction
    assert "Edited by you (1 edited/added, 0 excluded)" in html
    assert "Docker" in html
    assert "Not independently verified" in html
    assert "do not recalculate the deterministic ATS score" in html
    assert "STAR impact framing" in html
    assert "Composite index selectivity" in html
    assert "Local fallback" in html
    assert "leak@example.com" not in html

    # experience_count sums professional_experience (1) + internships (2) = 3
    api_data = client.get("/api/progress-report").get_json()["data"]
    assert api_data["resume_evaluation"]["coverage_counts"]["Experience Entries"] == 3
    assert api_data["composite_readiness_score"] is None
    assert api_data["hr_interview"]["answered_count"] == 1
    assert api_data["technical_interview"]["answered_count"] == 1
    assert api_data["ai_provider_called"] is False
    assert api_data["schema_version"] == "1.1"
    assert "/roadmap#study-planner" in json.dumps(api_data["skill_gap_analysis"]) or "/planner" not in json.dumps(api_data["skill_gap_analysis"])
    mock_granite_ai.assert_not_called()


def test_direct_download_html_self_contained_secure_and_isolated(app, client, mock_granite_ai, tmp_path):
    _seed_full_consolidated_session(client)
    upload_dir = Path(app.config["UPLOAD_FOLDER"])
    before_files = sorted(str(p.relative_to(upload_dir)) for p in upload_dir.rglob("*")) if upload_dir.exists() else []

    dl = client.get("/report/download")
    assert dl.status_code == 200
    assert dl.headers.get("Content-Type") == "text/html; charset=utf-8"
    assert dl.headers.get("Content-Disposition") == 'attachment; filename="aceinterview-report.html"'
    assert "no-store" in dl.headers.get("Cache-Control", "")
    assert dl.headers.get("Pragma") == "no-cache"
    assert dl.headers.get("X-Content-Type-Options") == "nosniff"

    body = dl.get_data(as_text=True)
    # Zero scripts & zero external network URLs (100% offline self-contained)
    assert "<script" not in body.lower()
    assert re.search(r'(?:src|href)\s*=\s*["\']https?://', body, flags=re.IGNORECASE) is None
    assert re.search(r'url\(\s*["\']?https?://', body, flags=re.IGNORECASE) is None
    assert "@media print" in body
    assert "@page" in body

    # Same Sections A-I and real scores present
    for expected in (
        "Candidate Evaluation Report",
        "Backend Developer",
        "86%",
        "80%",
        "84%",
        "83%",
        "A. Preparation Overview",
        "B. Resume Assessment",
        "D. HR &amp; Behavioral Interview Evaluation",
        "E. Technical Interview Evaluation",
        "F. Coding Practice Outcomes",
        "I. Recommended Next Steps",
        "Evidence Provenance Matrix",
        "Edited by you (1 edited/added, 0 excluded)",
        "Docker",
        "Freshness" if "Freshness" in body else "currently available session state",
    ):
        assert expected in body, f"Missing in downloaded HTML: {expected}"

    # Zero sensitive data leaks (PII, filename, transcripts, source code, redacted email)
    for forbidden in (
        "PRIVATE_9D_EMAIL@EXAMPLE.ORG",
        "+1-555-888-7777",
        "RAW_HR_TRANSCRIPT_DO_NOT_LEAK",
        "RAW_TECH_TRANSCRIPT_DO_NOT_LEAK",
        "SECRET_CODE_SUBMISSION_9D_XYZ",
        "resume_secret_candidate_file_9d.pdf",
        "leak@example.com",
    ):
        assert forbidden not in body, f"Sensitive leak in downloaded report: {forbidden}"

    # Zero temp files written to UPLOAD_FOLDER
    after_files = sorted(str(p.relative_to(upload_dir)) for p in upload_dir.rglob("*")) if upload_dir.exists() else []
    assert after_files == before_files
    mock_granite_ai.assert_not_called()

    # Cross-session isolation: Session B gets clean unassessed report, NOT Session A's data
    client_b = app.test_client()
    dl_b = client_b.get("/report/download")
    assert dl_b.status_code == 200
    body_b = dl_b.get_data(as_text=True)
    assert "Backend Developer" not in body_b
    assert "86%" not in body_b
    assert "Unassessed" in body_b

    # XSS payload escaped in download too
    with client_b.session_transaction() as sess:
        sess["planner_state"] = {
            "schema_version": "1.0",
            "profile": {"strengths": ["<img src=x onerror=alert(1)>"]},
            "progress": {},
        }
    body_xss = client_b.get("/report/download").get_data(as_text=True)
    assert "<img src=x onerror=alert(1)>" not in body_xss
    assert "&lt;img src=x onerror=alert(1)&gt;" in body_xss

    # Explicit Start Fresh / session clear wipes report & download cleanly
    assert client.post("/api/session/clear", json={}).status_code == 200
    cleared_dl = client.get("/report/download").get_data(as_text=True)
    assert "Backend Developer" not in cleared_dl
    assert "86%" not in cleared_dl


def test_report_js_safe_dom():
    root = Path(__file__).resolve().parent.parent
    src = (root / "static" / "js" / "report.js").read_text(encoding="utf-8")
    assert re.search(r"\.innerHTML\b", src) is None
    assert "onclick=" not in src.lower()
    assert "eval(" not in src.lower()
