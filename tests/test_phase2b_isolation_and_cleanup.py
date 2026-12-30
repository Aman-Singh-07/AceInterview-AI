import json
import logging
import os
import time

import app as app_module
from agents.clients import granite_client as gc
from config import Config
from utils.file_validator import (
    RESUME_RETENTION_SECONDS,
    cleanup_abandoned_resumes,
    is_valid_resume_filename,
    resolve_safe_resume_path,
)


def test_legacy_and_opaque_cleanup_protects_active_symlinks_and_unrelated(
    tmp_path, monkeypatch, caplog, synthetic_pdf_bytes
):
    caplog.set_level(logging.INFO)
    upload_dir = tmp_path / "uploads"
    resumes_dir = upload_dir / "resumes"
    jobs_dir = upload_dir / "jobs"
    sess_dir = tmp_path / "flask_session"
    resumes_dir.mkdir(parents=True)
    jobs_dir.mkdir(parents=True)
    sess_dir.mkdir()

    old_ts = time.time() - (RESUME_RETENTION_SECONDS + 300)

    opaque_expired = resumes_dir / ("resume_" + "a" * 32 + ".pdf")
    opaque_active = resumes_dir / ("resume_" + "b" * 32 + ".pdf")
    legacy_expired = resumes_dir / "resume_Synthetic_Legacy_1234abcd.pdf"
    legacy_active = resumes_dir / "resume_Active_Legacy_cafe5678.pdf"
    unrelated = resumes_dir / "notes.txt"
    outside_target = upload_dir / "outside_keep.pdf"
    symlink_legacy = resumes_dir / "resume_Symlink_Legacy_deadbeef.pdf"

    for p in (opaque_expired, opaque_active, legacy_expired, legacy_active, outside_target):
        p.write_bytes(synthetic_pdf_bytes)
        os.utime(p, (old_ts, old_ts))
    unrelated.write_text("keep unrelated", encoding="utf-8")
    os.utime(unrelated, (old_ts, old_ts))

    symlink_created = False
    try:
        os.symlink(outside_target, symlink_legacy)
        symlink_created = True
    except (OSError, NotImplementedError):
        pass

    # Active jobs protect BOTH current opaque and transitional legacy files
    (jobs_dir / "11111111-1111-4111-8111-111111111111.json").write_text(
        json.dumps({"status": "running", "created_at": time.time(), "filename": opaque_active.name}),
        encoding="utf-8",
    )
    (jobs_dir / "22222222-2222-4222-8222-222222222222.json").write_text(
        json.dumps({"status": "queued", "created_at": time.time(), "filename": legacy_active.name}),
        encoding="utf-8",
    )

    # Ordinary request/access validation MUST continue rejecting legacy filenames
    assert not is_valid_resume_filename(legacy_expired.name)
    assert not is_valid_resume_filename(legacy_active.name)
    assert resolve_safe_resume_path(str(upload_dir), legacy_expired.name) is None
    assert resolve_safe_resume_path(str(upload_dir), "../outside_keep.pdf") is None
    assert is_valid_resume_filename(opaque_expired.name)

    # Startup sweep removes both expired opaque and expired legacy files
    monkeypatch.setattr(Config, "UPLOAD_FOLDER", str(upload_dir))
    monkeypatch.setattr(Config, "SESSION_FILE_DIR", str(sess_dir))
    app_module.create_app()

    assert not opaque_expired.exists()
    assert not legacy_expired.exists()
    assert opaque_active.exists()
    assert legacy_active.exists()
    assert unrelated.exists()
    assert outside_target.exists()
    if symlink_created:
        assert symlink_legacy.is_symlink()

    # Periodic cleanup removes freshly expired legacy file without logging its name
    legacy_periodic = resumes_dir / "resume_Periodic_Name_0123abcd.pdf"
    legacy_periodic.write_bytes(synthetic_pdf_bytes)
    os.utime(legacy_periodic, (old_ts, old_ts))
    removed = cleanup_abandoned_resumes(str(upload_dir))
    assert removed == 1
    assert not legacy_periodic.exists()

    log_output = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "Synthetic_Legacy" not in log_output
    assert "Periodic_Name" not in log_output


def test_legacy_filename_still_rejected_on_dashboard_access(client):
    res = client.get("/dashboard?filename=resume_Synthetic_Legacy_1234abcd.pdf")
    assert res.status_code == 400


def test_unmocked_watsonx_inference_blocked_even_with_credentials(monkeypatch):
    gc.reset_watsonx_model()
    monkeypatch.setenv("WATSONX_API_KEY", "synthetic-test-key-not-real")
    monkeypatch.setenv("WATSONX_PROJECT_ID", "synthetic-test-proj-not-real")

    # Even with credentials present, conftest's provider-boundary guard blocks real SDK calls.
    text, err = gc.generate_ai_response("system", "user")
    assert text is None
    assert err is not None
    meta = gc.get_last_ai_error_meta()
    assert meta.get("http_status") is None
    assert meta.get("category") == "internal_or_unknown_error"


def test_roadmap_and_coding_result_ui_polish_present(client):
    with client.session_transaction() as sess:
        sess["analyzed_filename"] = "resume_" + "c" * 32 + ".pdf"
        sess["resume_status"] = "completed"
        sess["ats_score"] = 80
        sess["interview_status"] = "completed"
        sess["interview_score"] = 80
        sess["coding_status"] = "completed"
        sess["coding_score"] = 90
        sess["last_review"] = {
            "total_score": 90,
            "logic_score": 36,
            "syntax_score": 18,
            "readability_score": 14,
            "complexity_score": 14,
            "edge_cases_score": 8,
            "syntax_feedback": "Clean syntax.",
            "logic_feedback": "Solid logic.",
            "readability_feedback": "Clear naming.",
            "time_complexity": "O(n)",
            "space_complexity": "O(n)",
            "bugs": [],
            "improvements": [],
            "explanation": "Well-structured solution.",
            "is_fallback": False,
            "score_is_fallback": False,
        }

    rm_html = client.get("/roadmap").get_data(as_text=True)
    assert 'class="list-unstyled text-secondary small mt-2 mb-0" id="rm-projects"' in rm_html
    assert 'class="list-unstyled text-secondary small mt-2 mb-0" id="rm-certs"' in rm_html

    cr_html = client.get("/coding/result").get_data(as_text=True)
    assert "overflow-auto coding-result-detail" not in cr_html
    assert "Code Review Summary" in cr_html
    assert "No specific issues were identified in this review." in cr_html
