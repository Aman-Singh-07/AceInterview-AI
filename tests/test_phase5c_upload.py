"""
Phase 5C regression tests for the redesigned Upload page (/upload):
- Single H1, semantic heading hierarchy, Candidate-provided badge
- All preserved DOM IDs, native browse button, collapsible optional details
- AI configured/unconfigured upfront disclosure (matching granite_client predicate)
- Accurate constraints (5 MB, 20 pages, first 10 parsed, no OCR, password rejection)
- Accurate 24-hour absolute session limit & honest 15-minute periodic cleanup copy
- Honest external AI + heuristic PII redaction disclosure (not anonymization)
- upload.js reads data-max-jd-chars, shows server-validation state at 100%,
  focuses error/success regions, handles 429/503/500/non-JSON, zero innerHTML
- Session lifetime wording corrected on homepage and /licenses/
"""

import io
from pathlib import Path
import re

REPO_ROOT = Path(__file__).resolve().parent.parent


def _read(rel: str) -> str:
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


def test_upload_structure_constraints_disclosures_and_preserved_ids(client, monkeypatch):
    monkeypatch.delenv("WATSONX_API_KEY", raising=False)
    monkeypatch.delenv("WATSONX_PROJECT_ID", raising=False)
    res = client.get("/upload")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    main_html = html.split("<main", 1)[1].split("</main>", 1)[0]

    # Single H1 & candidate-provided evidence badge (never Verified on resume facts)
    h1s = re.findall(r"<h1\b[^>]*>(.*?)</h1>", main_html, re.S)
    assert len(h1s) == 1
    assert "Upload your resume" in h1s[0]
    assert 'data-evidence-state="candidate"' in main_html
    assert 'data-evidence-state="verified"' not in main_html

    # All critical preserved IDs & native browse button + collapsible optional details
    for elem_id in (
        "upload-card",
        "upload-form",
        "targetRole",
        "custom-role-group",
        "customRole",
        "optional-details",
        "targetSeniority",
        "jobDescription",
        "jd-char-count",
        "drop-zone",
        "browse-btn",
        "file-input",
        "file-constraints",
        "file-preview",
        "file-name",
        "file-size",
        "clear-file-btn",
        "progress-container",
        "progress-bar",
        "progress-text",
        "error-alert",
        "analyze-btn",
        "success-card",
        "success-heading",
        "success-filename",
        "success-role",
        "success-mode-note",
        "analyze-resume-link",
        "upload-another-btn",
    ):
        assert f'id="{elem_id}"' in main_html, f"Missing ID: {elem_id}"

    assert 'data-max-jd-chars="6000"' in main_html
    assert '<button type="button" id="browse-btn"' in main_html
    assert 'id="browse-label"' not in main_html
    assert '<details class="ui-disclosure" id="optional-details">' in main_html
    assert '<details class="ui-disclosure" id="optional-details" open' not in main_html
    assert 'id="analyze-btn" class="ui-btn ui-btn-primary w-100" disabled>' in main_html
    assert 'for="file-input"' in main_html
    assert 'id="file-input" name="resume" accept=".pdf,application/pdf" class="visually-hidden" tabindex="-1" aria-describedby="file-constraints"' in main_html
    file_input_tag = main_html.split('id="file-input"', 1)[1].split(">", 1)[0]
    assert "aria-hidden" not in file_input_tag
    assert "d-none" not in main_html.split('id="analyze-btn"')[1].split("</button>")[0]

    # Actual server-side limits & honest OCR / AI / retention disclosures
    for phrase in (
        "5 MB",
        "20 pages",
        "first 10 pages",
        "does <strong>not</strong> perform OCR",
        "password-protected",
        "Files older than 15 minutes become eligible for periodic cleanup",
        "actual removal may be delayed",
        "absolute lifetime limit of 24 hours",
        "Activity does not extend this deadline",
        "external AI service",
        "Heuristic contact-information redaction",
        "not guaranteed to remove all identifying information",
        "advisory estimates",
        "does not verify resume facts",
        "Dashboard after analysis completes",
    ):
        assert phrase in main_html, f"Missing required phrase: {phrase}"

    assert "Storage, AI &amp; privacy" in main_html
    assert "&amp;amp;" not in main_html
    assert "24 hours of inactivity" not in main_html
    assert "anonymization" not in main_html.lower()

    # Zero legacy classes or decorative striped progress bars
    for legacy in (
        "font-poppins",
        "bg-dark-slate",
        "text-ibm-blue",
        "btn-ibm-blue",
        "btn-outline-light",
        "shadow-lg",
        "rounded-pill",
        "progress-bar-striped",
        "progress-bar-animated",
    ):
        assert legacy not in main_html, f"Legacy class remained on /upload: {legacy}"

    # Verify upload.css served cleanly
    assert client.get("/static/css/upload.css").status_code == 200


def test_upload_ai_availability_notice_matches_configuration_and_never_blocks(client, monkeypatch, synthetic_pdf_bytes):
    # Unconfigured: notice shown, no secret values leaked, upload STILL succeeds
    monkeypatch.delenv("WATSONX_API_KEY", raising=False)
    monkeypatch.delenv("WATSONX_PROJECT_ID", raising=False)
    html_off = client.get("/upload").get_data(as_text=True)
    assert 'id="upload-ai-unconfigured-notice"' in html_off
    assert "AI-powered resume analysis is not configured in this deployment." in html_off

    up = client.post(
        "/api/upload",
        data={"role": "Backend Developer", "resume": (io.BytesIO(synthetic_pdf_bytes), "resume.pdf")},
        content_type="multipart/form-data",
    )
    assert up.status_code == 200
    assert up.get_json()["status"] == "success"

    # Configured: notice hidden, secret/endpoint never leaked into HTML
    monkeypatch.setenv("WATSONX_API_KEY", "SECRET_KEY_VALUE_DO_NOT_LEAK")
    monkeypatch.setenv("WATSONX_PROJECT_ID", "SECRET_PROJECT_ID_DO_NOT_LEAK")
    monkeypatch.setenv("WATSONX_URL", "https://custom-ai.internal.example/v1")
    html_on = client.get("/upload").get_data(as_text=True)
    assert 'id="upload-ai-unconfigured-notice"' not in html_on
    assert "SECRET_KEY_VALUE_DO_NOT_LEAK" not in html_on
    assert "SECRET_PROJECT_ID_DO_NOT_LEAK" not in html_on
    assert "custom-ai.internal.example" not in html_on


def test_upload_js_dynamic_limit_states_focus_and_safe_dom():
    js = _read("static/js/upload.js")
    assert "dataset.maxJdChars" in js
    assert "const MAX_JD_CHARS = 6000;" not in js
    assert "Upload complete. Validating PDF on server..." in js
    assert "errorAlert.focus()" in js
    assert "successHeading.focus()" in js
    assert "xhr.status === 429" in js
    assert "xhr.status === 503" in js
    assert "xhr.status >= 500" in js
    assert "optionalDetails.open = true" in js
    assert "browseBtn.addEventListener" in js
    assert "window.syncNavbarWorkflow" in js
    assert ".innerHTML" not in js


def test_session_lifetime_wording_corrected_on_home_and_licenses(client):
    home = client.get("/").get_data(as_text=True)
    assert "absolute lifetime limit of 24 hours" in home
    assert "24 hours of inactivity" not in home

    lic = client.get("/licenses/").get_data(as_text=True)
    assert "24 h absolute lifetime limit" in lic
    assert "24 h inactivity expiry" not in lic


def test_remaining_docs_and_generated_disclosures_use_absolute_24h_lifetime(client):
    readme = _read("README.md")
    runbook = _read("docs/OPERATIONAL_RUNBOOK.md")
    assert "inactivity" not in readme.lower()
    assert "absolute 24-hour lifetime" in readme
    assert "max cleanup retention" not in readme.lower()
    assert "eligible for cleanup after **15 minutes**" in readme
    assert "not guaranteed" in readme.lower()
    assert "inactivity" not in runbook.lower()
    assert "absolute 24-hour lifetime" in runbook
    assert "max 15-minute retention" not in runbook.lower()
    assert "eligible for cleanup after **15 minutes**" in runbook
    assert "not guaranteed" in runbook.lower()

    planner = client.get("/api/planner/state").get_json()["data"]
    assert "absolute 24-hour lifetime" in planner["storage_disclosure"]
    assert "inactivity" not in planner["storage_disclosure"].lower()

    report = client.get("/api/progress-report").get_json()["data"]
    assert "absolute 24-hour lifetime" in report["roadmap_progress"]["expiration_disclosure"]
    assert "inactivity" not in report["roadmap_progress"]["expiration_disclosure"].lower()
    matrix_text = " ".join(row["limitation"] for row in report["provenance_matrix"])
    assert "24 h absolute lifetime" in matrix_text
    assert "24 h absolute session lifetime" in matrix_text
    assert "inactivity" not in matrix_text.lower()
