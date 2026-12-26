import io
import json
import os
import time
from pathlib import Path
from unittest.mock import patch

import pytest


# ---------------------------------------------------------------------------
# 1. File, Path Containment & Symlink Escape Protections
# ---------------------------------------------------------------------------

def test_unsafe_path_rejected_and_outside_file_preserved(app, client):
    outside_file = Path(app.config["UPLOAD_FOLDER"]) / "unrelated_secret.txt"
    outside_file.write_text("do not touch", encoding="utf-8")

    # Traversal on /dashboard
    dash_res = client.get("/dashboard?filename=../unrelated_secret.txt")
    assert dash_res.status_code == 400

    # Traversal on /api/dashboard/start
    start_res = client.post(
        "/api/dashboard/start",
        json={"filename": "../unrelated_secret.txt", "role": "Software Engineer"},
    )
    assert start_res.status_code == 400

    # Absolute path and backslash traversal
    abs_res = client.post(
        "/api/dashboard/start",
        json={"filename": str(outside_file), "role": "Software Engineer"},
    )
    assert abs_res.status_code == 400

    bs_res = client.post(
        "/api/dashboard/start",
        json={"filename": "..\\unrelated_secret.txt", "role": "Software Engineer"},
    )
    assert bs_res.status_code == 400

    time.sleep(0.2)
    assert outside_file.exists()
    assert outside_file.read_text(encoding="utf-8") == "do not touch"


def test_symlink_escape_rejected_and_target_preserved(app, client):
    outside_target = Path(app.config["UPLOAD_FOLDER"]) / "outside_target.pdf"
    outside_target.write_bytes(b"%PDF-1.4\n%%EOF\n")

    resumes_dir = Path(app.config["UPLOAD_FOLDER"]) / "resumes"
    resumes_dir.mkdir(parents=True, exist_ok=True)
    symlink_name = "resume_" + "0" * 32 + ".pdf"
    symlink_path = resumes_dir / symlink_name

    try:
        os.symlink(outside_target, symlink_path)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation not supported on this filesystem/privilege level")

    with client.session_transaction() as sess:
        sess["uploaded_filename"] = symlink_name

    dash_res = client.get(f"/dashboard?filename={symlink_name}")
    assert dash_res.status_code == 400

    start_res = client.post(
        "/api/dashboard/start",
        json={"filename": symlink_name, "role": "Software Engineer"},
    )
    assert start_res.status_code == 400
    assert outside_target.exists()


def test_background_cleanup_only_deletes_authorized_resume_files(app):
    from services.resume_service import run_dashboard_analysis
    from utils.job_manager import JobManager

    outside_file = Path(app.config["UPLOAD_FOLDER"]) / "keep_me.txt"
    outside_file.write_text("important", encoding="utf-8")

    with app.app_context():
        job_id = JobManager.create_job(filename="resume_" + "3" * 32 + ".pdf", role="SWE")

    run_dashboard_analysis(
        app,
        str(outside_file),
        "SWE",
        job_id,
        "../keep_me.txt",
    )

    assert outside_file.exists()
    with app.app_context():
        job = JobManager.get_job(job_id)
        assert job["status"] == "failed"


# ---------------------------------------------------------------------------
# 2. Session & Job Ownership Enforcement + Stale Analysis Protection
# ---------------------------------------------------------------------------

def test_cross_session_resume_and_job_access_rejected(app, client, mock_granite_ai, synthetic_pdf_bytes):
    mock_granite_ai.return_value = (json.dumps({
        "candidate_summary": "Experienced engineer",
        "ats_score": 88,
        "interview_score": 84,
        "technical_skills": ["Python", "SQL"],
        "missing_skills": ["Kubernetes"],
        "strengths": ["Backend"],
        "improvements": ["Cloud"],
        "recommended_topics": ["Containers"],
        "suggestions": ["Practice K8s"],
    }), None)

    # Client A uploads and starts analysis
    up_res = client.post(
        "/api/upload",
        data={"role": "Backend Developer", "resume": (io.BytesIO(synthetic_pdf_bytes), "alice.pdf")},
        content_type="multipart/form-data",
    )
    assert up_res.status_code == 200
    alice_file = up_res.get_json()["filename"]

    start_res = client.post(
        "/api/dashboard/start",
        json={"filename": alice_file, "role": "Backend Developer"},
    )
    assert start_res.status_code == 200
    alice_job_id = start_res.get_json()["job_id"]

    # Client B (distinct session) attempts unauthorized access
    client_b = app.test_client()
    assert client_b.get(f"/dashboard?filename={alice_file}&role=Backend+Developer").status_code == 403
    assert client_b.post(
        "/api/dashboard/start",
        json={"filename": alice_file, "role": "Backend Developer"},
    ).status_code == 403
    assert client_b.get(f"/api/dashboard/status/{alice_job_id}").status_code == 403

    # Invalid job ID format rejected
    assert client.get("/api/dashboard/status/not-a-valid-uuid").status_code == 400


def test_stale_job_cannot_contaminate_new_upload_session(client, mock_granite_ai, synthetic_pdf_bytes):
    mock_granite_ai.return_value = (json.dumps({
        "candidate_summary": "Summary",
        "ats_score": 70,
        "interview_score": 70,
        "technical_skills": ["Python"],
        "missing_skills": [],
        "strengths": [],
        "improvements": [],
        "recommended_topics": [],
        "suggestions": [],
    }), None)

    # Upload 1 + start job 1
    up1 = client.post(
        "/api/upload",
        data={"role": "SWE", "resume": (io.BytesIO(synthetic_pdf_bytes), "first.pdf")},
        content_type="multipart/form-data",
    )
    file1 = up1.get_json()["filename"]
    start1 = client.post("/api/dashboard/start", json={"filename": file1, "role": "SWE"})
    job1 = start1.get_json()["job_id"]

    # Upload 2 clears pipeline state and binds new file
    up2 = client.post(
        "/api/upload",
        data={"role": "Data Scientist", "resume": (io.BytesIO(synthetic_pdf_bytes), "second.pdf")},
        content_type="multipart/form-data",
    )
    assert up2.status_code == 200
    file2 = up2.get_json()["filename"]
    assert file2 != file1

    # Polling stale job1 is rejected and cannot overwrite new session
    stale_poll = client.get(f"/api/dashboard/status/{job1}")
    assert stale_poll.status_code == 403
    with client.session_transaction() as sess:
        assert sess.get("uploaded_filename") == file2
        assert sess.get("analyzed_filename") is None


def test_legitimate_upload_and_dashboard_analysis_workflow(app, client, mock_granite_ai, synthetic_pdf_bytes):
    quote = "Python Flask Developer with AWS and SQL experience in backend engineering"
    mock_granite_ai.return_value = (json.dumps({
        "candidate_summary": "Strong Python backend developer.",
        "ats_score": 91,  # Ignored by Phase 3C deterministic scoring engine
        "interview_score": 86,
        "technical_skills": ["Python", "Flask", "SQL"],
        "missing_skills": ["Docker"],
        "strengths": ["API Design"],
        "improvements": ["Containers"],
        "recommended_topics": ["Microservices"],
        "suggestions": ["Containerize services"],
        "profile": {
            "experience_level": "entry_level",
            "programming_languages": [
                {"name": "Python", "usage": "listed", "ref": "L1", "q": quote},
                {"name": "SQL", "usage": "listed", "ref": "L1", "q": quote},
            ],
            "frameworks": [
                {"name": "Flask", "usage": "listed", "ref": "L1", "q": quote},
            ],
            "cloud_devops_tools": [
                {"name": "AWS", "usage": "listed", "ref": "L1", "q": quote},
            ],
        },
    }), None)

    up_res = client.post(
        "/api/upload",
        data={"role": "Backend Developer", "resume": (io.BytesIO(synthetic_pdf_bytes), "candidate.pdf")},
        content_type="multipart/form-data",
    )
    assert up_res.status_code == 200
    filename = up_res.get_json()["filename"]

    loading_page = client.get("/dashboard")
    assert loading_page.status_code == 200
    assert b"Analyzing your resume..." in loading_page.data

    start_res = client.post(
        "/api/dashboard/start",
        json={"filename": filename, "role": "Backend Developer"},
    )
    assert start_res.status_code == 200
    job_id = start_res.get_json()["job_id"]

    # Poll until worker thread finishes
    status_data = None
    for _ in range(30):
        poll_res = client.get(f"/api/dashboard/status/{job_id}")
        assert poll_res.status_code == 200
        status_data = poll_res.get_json()
        assert "owner_token" not in status_data
        if status_data.get("status") == "completed":
            break
        time.sleep(0.05)

    assert status_data is not None
    assert status_data["status"] == "completed"

    det_score = status_data["data"]["ats_score"]
    assert isinstance(det_score, int) and 0 <= det_score <= 100
    assert det_score != 91  # LLM-emitted score never controls official score
    # Reload dashboard renders cached analysis
    rendered = client.get("/dashboard")
    assert rendered.status_code == 200
    assert b"Strong Python backend developer." in rendered.data
    assert f"{det_score}%".encode() in rendered.data
    assert b"Score Breakdown (100 Points)" in rendered.data


# ---------------------------------------------------------------------------
# 3. PDF Content & Signature Validation
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "payload,filename",
    [
        (b"", "empty.pdf"),
        (b"NOT_A_PDF_PAYLOAD", "fake.pdf"),
        (b"%PDF-1.4\nThis is corrupted body without objects", "corrupt.pdf"),
        (b"%PDF-1.4\n%%EOF\n", "script.txt"),
    ],
)
def test_invalid_pdf_uploads_rejected(client, payload, filename):
    res = client.post(
        "/api/upload",
        data={"role": "Software Engineer", "resume": (io.BytesIO(payload), filename)},
        content_type="multipart/form-data",
    )
    assert res.status_code == 400
    assert res.get_json()["status"] == "error"


def test_oversized_pdf_rejected(client):
    oversized = b"%PDF-1.4\n" + (b"0" * (5 * 1024 * 1024 + 10))
    res = client.post(
        "/api/upload",
        data={"role": "Software Engineer", "resume": (io.BytesIO(oversized), "big.pdf")},
        content_type="multipart/form-data",
    )
    assert res.status_code == 400
    assert "5 MB" in res.get_json()["message"]


# ---------------------------------------------------------------------------
# 4. Input Validation Across JSON Endpoints
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "endpoint,body,content_type",
    [
        ("/api/dashboard/start", "null", "application/json"),
        ("/api/dashboard/start", "[]", "application/json"),
        ("/api/dashboard/start", "not-json", "application/json"),
        ("/api/interview/start", "null", "application/json"),
        ("/api/interview/start", json.dumps({"type": "Invalid"}), "application/json"),
        ("/api/interview/start", json.dumps({"difficulty": "Impossible"}), "application/json"),
        ("/api/interview/start", json.dumps({"num_questions": 0}), "application/json"),
        ("/api/interview/start", json.dumps({"num_questions": 25}), "application/json"),
        ("/api/interview/start", json.dumps({"num_questions": True}), "application/json"),
        ("/api/interview/answer", "null", "application/json"),
        ("/api/interview/answer", json.dumps({"answer": 123}), "application/json"),
        ("/api/interview/answer", json.dumps({"answer": "a" * 10001}), "application/json"),
        ("/api/coding/generate", "null", "application/json"),
        ("/api/coding/generate", json.dumps({"difficulty": "Extreme"}), "application/json"),
        ("/api/coding/generate", json.dumps({"role": "x" * 101}), "application/json"),
        ("/api/coding/submit", "null", "application/json"),
        ("/api/coding/submit", json.dumps({"code": "   "}), "application/json"),
        ("/api/coding/submit", json.dumps({"code": "x" * 10001}), "application/json"),
        ("/api/roadmap/chat", "null", "application/json"),
        ("/api/roadmap/chat", json.dumps({"message": "   "}), "application/json"),
        ("/api/roadmap/chat", json.dumps({"message": "x" * 2001}), "application/json"),
    ],
)
def test_invalid_inputs_return_400(client, endpoint, body, content_type):
    if endpoint.startswith(("/api/interview/", "/api/coding/", "/api/roadmap/")):
        with client.session_transaction() as sess:
            sess["analyzed_filename"] = "resume.pdf"
            sess["uploaded_filename"] = "resume.pdf"
            sess["resume_status"] = "completed"
            sess["ats_score"] = 80
            sess["interview_status"] = "completed"
            sess["interview_score"] = 75
            sess["coding_status"] = "completed"
            sess["coding_score"] = 80
            if endpoint == "/api/roadmap/chat":
                sess["roadmap_status"] = "completed"
                sess["roadmap_stale"] = False
                sess["overall_readiness"] = 78
    res = client.post(endpoint, data=body, content_type=content_type)
    assert res.status_code == 400
    assert res.get_json()["status"] == "error"


# ---------------------------------------------------------------------------
# 5. CSP Preservation & Frontend XSS / Inline Handler Removal
# ---------------------------------------------------------------------------

def test_report_csp_preserved_and_no_inline_handlers(client):
    with client.session_transaction() as sess:
        sess["analyzed_filename"] = "resume.pdf"
        sess["resume_status"] = "completed"
        sess["ats_score"] = 80
        sess["interview_status"] = "completed"
        sess["interview_score"] = 75
        sess["coding_status"] = "completed"
        sess["coding_score"] = 80
        sess["roadmap_status"] = "completed"
        sess["overall_readiness"] = 79
    res = client.get("/report")
    assert res.status_code == 200

    csp = res.headers.get("Content-Security-Policy", "")
    assert "script-src 'self' https://cdn.jsdelivr.net" in csp
    assert "'unsafe-inline'" not in csp.split("script-src")[1].split(";")[0]

    html = res.get_data(as_text=True)
    assert "onclick=" not in html.lower()
    assert 'id="print-report-btn"' in html
    assert "js/report.js" in html


def test_frontend_js_uses_safe_dom_rendering():
    repo_root = Path(__file__).resolve().parent.parent
    for js_name in ("main.js", "roadmap.js", "interview.js", "coding.js", "report.js"):
        content = (repo_root / "static" / "js" / js_name).read_text(encoding="utf-8")
        assert "onclick=" not in content.lower()
        assert "insertAdjacentHTML" not in content
        assert ".innerHTML" not in content
