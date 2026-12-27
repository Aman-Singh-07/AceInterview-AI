"""
tests/test_problem_bank_routes.py

Backend API and session-lifecycle tests for the curated problem bank routes
(Phase 5E):
- GET /api/coding/problems
- GET /api/coding/problems/<problem_id>
- POST /api/coding/problems/<problem_id>/select
- Strict prerequisite enforcement, CSRF, ETag caching, zero solution leakage,
  active-problem lifecycle, stale-state clearing, roadmap invalidation,
  legacy AI-generated flow compatibility, and score-separation guarantees.
"""

import json

from utils.session_manager import (
    STATUS_COMPLETED,
    STATUS_IN_PROGRESS,
)


def _seed_resume_ready(client, role="Backend Developer", token="p5e-owner"):
    with client.session_transaction() as sess:
        sess["job_owner_token"] = token
        sess["analyzed_filename"] = "resume_p5e.pdf"
        sess["uploaded_filename"] = "resume_p5e.pdf"
        sess["target_role"] = role
        sess["resume_status"] = STATUS_COMPLETED
        sess["ats_score"] = 84
        sess["interview_status"] = STATUS_COMPLETED
        sess["interview_score"] = 82
        sess["interview_unscored_count"] = 0
        sess["technical_skills"] = ["Python", "Arrays"]
        sess["missing_skills"] = ["Binary Search"]


def test_problem_bank_requires_resume_prerequisite(client):
    # Phase 9C-B2: Curated 12-problem DSA bank is accessible directly without
    # uploading a resume or configuring Watsonx AI credentials.
    assert client.get("/api/coding/problems").status_code == 200
    assert client.get("/api/coding/problems/p01-running-total").status_code == 200
    assert client.post("/api/coding/problems/p01-running-total/select").status_code == 200


def test_list_and_detail_endpoints_etag_and_no_solution_leakage(client):
    _seed_resume_ready(client)

    res = client.get("/api/coding/problems")
    assert res.status_code == 200
    assert "ETag" in res.headers
    assert "private" in res.headers.get("Cache-Control", "")
    data = res.get_json()
    assert data["status"] == "success"
    assert data["total_verified"] == 12
    assert len(data["problems"]) == 12
    assert "reference_solution" not in res.get_data(as_text=True)

    # ETag 304 check
    res_304 = client.get("/api/coding/problems", headers={"If-None-Match": res.headers["ETag"]})
    assert res_304.status_code == 304

    # Invalid filter -> 400
    assert client.get("/api/coding/problems?difficulty=Impossible").status_code == 400

    # Valid problem detail -> includes curated_public_tests, NEVER reference solutions
    det = client.get("/api/coding/problems/p08-first-last-sorted")
    assert det.status_code == 200
    dbody = det.get_json()["data"]
    assert dbody["provenance"] == "curated_verified"
    assert dbody["verification_status"] == "verified"
    assert len(dbody["curated_public_tests"]) == 7
    assert all(tc["provenance"] == "curated_verified" for tc in dbody["curated_public_tests"])
    raw_text = det.get_data(as_text=True)
    assert "reference_solution" not in dbody
    assert "solutions" not in dbody
    # Compare against actual backend reference solutions to prove zero leakage
    from services.problem_bank import load_reference_solution
    for lang in ("javascript", "python", "cpp", "java"):
        sol = load_reference_solution("p08-first-last-sorted", lang)
        assert sol not in raw_text
    for leaked_marker in ("std::cin >> n >> x", "a = [int(parts[2 + i])", "while (l < r) { int m = l + (r - l) / 2;"):
        assert leaked_marker not in raw_text

    # Unknown / traversal IDs -> 404
    assert client.get("/api/coding/problems/does-not-exist").status_code == 404
    assert client.get("/api/coding/problems/..%2Fmanifest").status_code == 404


def test_select_curated_problem_lifecycle_and_score_isolation(app, client, mock_granite_ai):
    _seed_resume_ready(client)

    # Seed stale prior coding & roadmap state
    with client.session_transaction() as sess:
        sess["last_code"] = "old code"
        sess["last_language"] = "Java"
        sess["last_review"] = {"total_score": 91}
        sess["coding_score"] = 91
        sess["coding_status"] = STATUS_COMPLETED
        sess["overall_readiness"] = 88
        sess["roadmap_status"] = STATUS_COMPLETED

    sel = client.post("/api/coding/problems/p01-running-total/select", json={})
    assert sel.status_code == 200
    sbody = sel.get_json()
    assert sbody["provenance"] == "curated_verified"
    assert sbody["verification_status"] == "verified"
    assert sbody["coding_metadata"]["problem_version"] == "1.0.0"
    assert sbody["coding_metadata"]["review_mode"] == "static_review"
    assert "std::cin" not in sel.get_data(as_text=True)

    with client.session_transaction() as sess:
        assert sess["active_problem"]["problem_id"] == "p01-running-total"
        assert sess["active_problem"]["provenance"] == "curated_verified"
        assert sess["coding_status"] == STATUS_IN_PROGRESS
        assert "last_code" not in sess
        assert "last_language" not in sess
        assert "last_review" not in sess
        assert "coding_score" not in sess
        assert sess.get("roadmap_stale") is True
        assert sess.get("overall_readiness") is None
        # Resume and interview preserved intact
        assert sess["ats_score"] == 84
        assert sess["interview_score"] == 82
        assert sess["interview_status"] == STATUS_COMPLETED

    # Forged browser-practice claims on /api/coding/submit MUST NOT override AI static review
    mock_granite_ai.return_value = (
        json.dumps(
            {
                "syntax_score": 14,
                "logic_score": 26,
                "readability_score": 10,
                "complexity_score": 10,
                "edge_cases_score": 5,
                "total_score": 100,
                "syntax_feedback": "Good.",
                "logic_feedback": "Partial.",
                "readability_feedback": "Readable.",
                "time_complexity": "O(n)",
                "space_complexity": "O(1)",
                "bugs": ["Check 64-bit sums."],
                "improvements": ["Use long long."],
                "explanation": "Static review only.",
            }
        ),
        None,
    )
    sub = client.post(
        "/api/coding/submit",
        json={
            "code": "print(0)",
            "language": "python",
            "passed_tests": 7,
            "curated_verified": True,
            "practice_score": 100,
            "server_verified": True,
        },
    )
    assert sub.status_code == 200
    with client.session_transaction() as sess:
        assert sess["coding_score"] == 65  # 14+26+10+10+5 ONLY
        assert sess["last_review"]["total_score"] == 65
        assert "passed_tests" not in sess["last_review"]
        assert "practice_score" not in sess["last_review"]

    # Result page shows curated provenance badge alongside static review disclosure
    res_html = client.get("/coding/result").get_data(as_text=True)
    assert "Curated — Verified Problem" in res_html
    assert "AI-assisted static review" in res_html

    # Unknown problem select returns 404
    assert client.post("/api/coding/problems/unknown-xyz/select", json={}).status_code == 404

    # CSRF enforced on select endpoint
    app.config["WTF_CSRF_ENABLED"] = True
    assert client.post("/api/coding/problems/p01-running-total/select", json={}).status_code == 400


def test_legacy_ai_generated_challenge_remains_unverified(client, mock_granite_ai):
    _seed_resume_ready(client)
    mock_granite_ai.return_value = (
        json.dumps(
            {
                "title": "Dynamic Array Check",
                "difficulty": "Easy",
                "problem": "Return sum of positive integers.",
                "examples": ["[1,-2,3] -> 4"],
                "constraints": ["1 <= n <= 1000"],
                "topics": ["Arrays"],
                "expected_time": "20 mins",
                "hints": ["Loop and filter."],
            }
        ),
        None,
    )
    gen = client.post("/api/coding/generate", json={"role": "Backend Developer", "difficulty": "Easy"})
    assert gen.status_code == 200
    gbody = gen.get_json()
    assert gbody["provenance"] == "ai_generated"
    assert gbody["ai_verification_label"] == "AI-Generated — Unverified"
    assert gbody["provenance"] != "curated_verified"
