"""Phase 9F-D tests: third-party manifest verification, /ready probe, CI gates, and runbook."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import verify_third_party_manifest as vtm  # noqa: E402


def _make_mini_runner(tmp_path: Path) -> Path:
    runner = tmp_path / "runner"
    (runner / "assets").mkdir(parents=True)
    (runner / "compat").mkdir(parents=True)
    (runner / "workers").mkdir(parents=True)

    lic_content = "Apache License\nVersion 2.0, January 2004\n" + ("x" * 220)
    lic_path = runner / "assets" / "sample_LICENSE.txt"
    lic_path.write_text(lic_content, encoding="utf-8")
    lic_bytes = lic_path.stat().st_size
    lic_sha = vtm.sha256_file(lic_path)

    worker_path = runner / "workers" / "w.js"
    worker_path.write_text("// worker\n", encoding="utf-8")
    worker_bytes = worker_path.stat().st_size
    worker_sha = vtm.sha256_file(worker_path)

    manifest = {
        "manifest_version": "2.0",
        "managed_subdirs": ["assets", "compat", "workers"],
        "required_license_markers": {
            "assets/sample_LICENSE.txt": ["Apache License", "Version 2.0, January 2004"],
        },
        "required_notice_terms": ["Apache-2.0"],
        "artifacts": [
            {
                "path": "assets/sample_LICENSE.txt",
                "component": "sample",
                "version": "1.0",
                "license": "Apache-2.0",
                "bytes": lic_bytes,
                "sha256": lic_sha,
                "integrity_status": "verified",
                "source_revision_status": "unmodified_official_release",
                "build_documented_status": "upstream_release_artifact",
                "reproducibility_status": "not_applicable_project_code",
                "corresponding_source_status": "included_in_repo",
                "legal_review_status": "completed_approved",
                "source": "https://example.invalid/sample",
                "notice_required": True,
            },
            {
                "path": "workers/w.js",
                "component": "project",
                "version": "1.0",
                "license": "MIT",
                "bytes": worker_bytes,
                "sha256": worker_sha,
                "integrity_status": "verified",
                "source_revision_status": "project_source",
                "build_documented_status": "not_applicable_project_code",
                "reproducibility_status": "not_applicable_project_code",
                "corresponding_source_status": "included_in_repo",
                "legal_review_status": "not_required_project_code",
                "source": "AceInterview-AI",
                "notice_required": False,
            },
        ],
    }
    (runner / "artifact_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (runner / "THIRD_PARTY_NOTICES.md").write_text(
        f"# Notices\nApache-2.0\nassets/sample_LICENSE.txt `{lic_sha}`\n",
        encoding="utf-8",
    )
    return runner


class TestThirdPartyManifestVerification:
    def test_repo_manifest_passes_default_with_open_source_and_legal_warnings(self):
        manifest = json.loads(
            (REPO_ROOT / "browser_runner" / "artifact_manifest.json").read_text(encoding="utf-8")
        )
        assert manifest["manifest_version"] == "2.0"
        assert len(manifest["artifacts"]) == 36
        for entry in manifest["artifacts"]:
            assert "verified" not in entry

        errors, warnings = vtm.verify_manifest(REPO_ROOT / "browser_runner", strict_provenance=False)
        assert errors == []
        teavm_binaries = (
            "assets/teavm/compiler.wasm",
            "assets/teavm/compiler.wasm-runtime.js",
            "assets/teavm/compile-classlib-teavm.bin",
            "assets/teavm/runtime-classlib-teavm.bin",
        )
        for rel in teavm_binaries:
            assert any(
                "corresponding_source_status=prepared_external_archive_unpublished" in w and rel in w
                for w in warnings
            )
            assert any(
                "legal_review_status=pending_qualified_review" in w and rel in w
                for w in warnings
            )
        assert len(warnings) == 23

    def test_repo_manifest_fails_strict_provenance_until_source_published_and_reviewed(self):
        errors, warnings = vtm.verify_manifest(REPO_ROOT / "browser_runner", strict_provenance=True)
        assert warnings == []
        assert any(
            "corresponding_source_status=prepared_external_archive_unpublished" in e
            and "assets/teavm/compiler.wasm" in e
            for e in errors
        )
        assert any(
            "legal_review_status=pending_qualified_review" in e
            and "assets/teavm/compiler.wasm" in e
            for e in errors
        )
        assert len(errors) == 23

    def test_verifier_rejects_overloaded_verified_boolean(self, tmp_path):
        runner = _make_mini_runner(tmp_path)
        manifest_path = runner / "artifact_manifest.json"
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        data["artifacts"][0]["verified"] = True
        manifest_path.write_text(json.dumps(data), encoding="utf-8")
        errors, _ = vtm.verify_manifest(runner, strict_provenance=True)
        assert any("Overloaded 'verified' field is forbidden" in e for e in errors)

    @pytest.mark.parametrize(
        "missing_field",
        [
            "integrity_status",
            "source_revision_status",
            "build_documented_status",
            "reproducibility_status",
            "corresponding_source_status",
            "legal_review_status",
        ],
    )
    def test_verifier_rejects_missing_status_dimension(self, tmp_path, missing_field):
        runner = _make_mini_runner(tmp_path)
        manifest_path = runner / "artifact_manifest.json"
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        del data["artifacts"][0][missing_field]
        manifest_path.write_text(json.dumps(data), encoding="utf-8")
        errors, _ = vtm.verify_manifest(runner, strict_provenance=True)
        assert any(f"Invalid or missing {missing_field}" in e for e in errors)

    def test_verifier_blocks_unpublished_source_and_pending_legal_in_strict_mode(self, tmp_path):
        runner = _make_mini_runner(tmp_path)
        manifest_path = runner / "artifact_manifest.json"
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        data["artifacts"][0]["corresponding_source_status"] = "prepared_external_archive_unpublished"
        data["artifacts"][0]["legal_review_status"] = "pending_qualified_review"
        manifest_path.write_text(json.dumps(data), encoding="utf-8")

        default_errors, default_warnings = vtm.verify_manifest(runner, strict_provenance=False)
        assert default_errors == []
        assert len(default_warnings) == 2

        strict_errors, strict_warnings = vtm.verify_manifest(runner, strict_provenance=True)
        assert strict_warnings == []
        assert any("prepared_external_archive_unpublished" in e for e in strict_errors)
        assert any("pending_qualified_review" in e for e in strict_errors)

    def test_verifier_detects_missing_rhino_mpl2_marker(self, tmp_path):
        runner = _make_mini_runner(tmp_path)
        lic = runner / "assets" / "rhino_LICENSE.txt"
        lic.write_text("Unrelated filler text\n" * 20, encoding="utf-8")
        lic_sha = vtm.sha256_file(lic)
        manifest_path = runner / "artifact_manifest.json"
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        data["required_license_markers"]["assets/rhino_LICENSE.txt"] = [
            "Mozilla Public License Version 2.0",
            "Rhino",
        ]
        data["artifacts"].append(
            {
                "path": "assets/rhino_LICENSE.txt",
                "component": "rhino",
                "version": "1.0",
                "license": "MPL-2.0",
                "bytes": lic.stat().st_size,
                "sha256": lic_sha,
                "integrity_status": "verified",
                "source_revision_status": "unmodified_official_release",
                "build_documented_status": "upstream_release_artifact",
                "reproducibility_status": "not_applicable_project_code",
                "corresponding_source_status": "included_in_repo",
                "legal_review_status": "completed_approved",
                "source": "org.teavm:teavm-relocated-libs-rhino",
                "notice_required": False,
            }
        )
        manifest_path.write_text(json.dumps(data), encoding="utf-8")
        errors, _ = vtm.verify_manifest(runner, strict_provenance=True)
        assert any("rhino_LICENSE.txt" in e and "Mozilla Public License Version 2.0" in e for e in errors)

    def test_verifier_detects_stubbed_notice_file(self, tmp_path):
        runner = _make_mini_runner(tmp_path)
        notice = runner / "assets" / "sample_NOTICE.txt"
        notice.write_text("short", encoding="utf-8")
        manifest_path = runner / "artifact_manifest.json"
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        data["required_license_markers"]["assets/sample_NOTICE.txt"] = ["Apache"]
        data["artifacts"].append(
            {
                "path": "assets/sample_NOTICE.txt",
                "component": "sample",
                "version": "1.0",
                "license": "Apache-2.0 NOTICE",
                "bytes": notice.stat().st_size,
                "sha256": vtm.sha256_file(notice),
                "integrity_status": "verified",
                "source_revision_status": "unmodified_official_release",
                "build_documented_status": "upstream_release_artifact",
                "reproducibility_status": "not_applicable_project_code",
                "corresponding_source_status": "included_in_repo",
                "legal_review_status": "not_required_project_code",
                "source": "https://example.invalid/sample",
                "notice_required": False,
            }
        )
        manifest_path.write_text(json.dumps(data), encoding="utf-8")
        errors, _ = vtm.verify_manifest(runner, strict_provenance=True)
        assert any("sample_NOTICE.txt" in e and "short/stubbed" in e for e in errors)

    def test_verifier_detects_tampered_hash_and_size(self, tmp_path):
        runner = _make_mini_runner(tmp_path)
        (runner / "workers" / "w.js").write_text("// tampered!\n", encoding="utf-8")
        errors, _ = vtm.verify_manifest(runner)
        assert any("Byte size mismatch" in e for e in errors)
        assert any("SHA-256 mismatch" in e for e in errors)

    def test_verifier_detects_unmanifested_file(self, tmp_path):
        runner = _make_mini_runner(tmp_path)
        (runner / "assets" / "sneaky.wasm").write_bytes(b"abc")
        errors, _ = vtm.verify_manifest(runner)
        assert any("Unmanifested file" in e and "sneaky.wasm" in e for e in errors)

    def test_verifier_detects_stubbed_license_and_missing_marker(self, tmp_path):
        runner = _make_mini_runner(tmp_path)
        lic = runner / "assets" / "sample_LICENSE.txt"
        lic.write_text("stub", encoding="utf-8")
        errors, _ = vtm.verify_manifest(runner)
        assert any("short/stubbed" in e for e in errors)

    def test_verifier_detects_truncated_digest_in_notices(self, tmp_path):
        runner = _make_mini_runner(tmp_path)
        notices = runner / "THIRD_PARTY_NOTICES.md"
        notices.write_text(
            notices.read_text(encoding="utf-8") + "\n`1F2DBFB27DCE8482...`\n",
            encoding="utf-8",
        )
        errors, _ = vtm.verify_manifest(runner)
        assert any("truncated hex digests" in e for e in errors)

    def test_verifier_detects_missing_manifest_file(self, tmp_path):
        runner = _make_mini_runner(tmp_path)
        (runner / "workers" / "w.js").unlink()
        errors, _ = vtm.verify_manifest(runner)
        assert any("Missing artifact file: workers/w.js" in e for e in errors)


class TestHealthAndReadinessEndpoints:
    def test_health_remains_lightweight_liveness_probe(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.get_json() == {"status": "ok"}
        assert "no-store" in resp.headers.get("Cache-Control", "").lower()
        assert "Set-Cookie" not in resp.headers

    def test_ready_returns_200_without_ai_credentials_secrets_paths_or_cookies(self, app, client, monkeypatch):
        monkeypatch.setitem(app.config, "WATSONX_API_KEY", None)
        monkeypatch.setitem(app.config, "WATSONX_PROJECT_ID", None)
        session_dir = Path(app.config["SESSION_FILE_DIR"])
        before_files = set(session_dir.iterdir()) if session_dir.exists() else set()

        resp = client.get("/ready")
        assert resp.status_code == 200
        body = resp.get_json()
        assert body == {
            "status": "ready",
            "ai_configured": False,
            "checks": {"session_dir": "ok", "upload_dir": "ok"},
        }
        raw = resp.get_data(as_text=True)
        assert str(app.config["SESSION_FILE_DIR"]) not in raw
        assert str(app.config["UPLOAD_FOLDER"]) not in raw
        assert "no-store" in resp.headers.get("Cache-Control", "").lower()
        assert "Set-Cookie" not in resp.headers
        after_files = set(session_dir.iterdir()) if session_dir.exists() else set()
        assert after_files == before_files

    def test_ready_reports_ai_configured_boolean_without_calling_provider(self, app, client, monkeypatch):
        monkeypatch.setitem(app.config, "WATSONX_API_KEY", "fake-test-key-never-returned")
        monkeypatch.setitem(app.config, "WATSONX_PROJECT_ID", "fake-test-project-never-returned")

        resp = client.get("/ready")
        assert resp.status_code == 200
        body = resp.get_json()
        assert body["ai_configured"] is True
        raw = resp.get_data(as_text=True)
        assert "fake-test-key-never-returned" not in raw
        assert "fake-test-project-never-returned" not in raw

    def test_ready_returns_503_when_storage_dir_unavailable(self, app, client, monkeypatch, tmp_path):
        missing_dir = tmp_path / "does_not_exist"
        monkeypatch.setitem(app.config, "UPLOAD_FOLDER", str(missing_dir))

        resp = client.get("/ready")
        assert resp.status_code == 503
        body = resp.get_json()
        assert body["status"] == "not_ready"
        assert body["checks"]["session_dir"] == "ok"
        assert body["checks"]["upload_dir"] == "unavailable"
        assert str(missing_dir) not in resp.get_data(as_text=True)

    def test_ready_cleans_up_probe_files(self, app, client):
        resp = client.get("/ready")
        assert resp.status_code == 200
        for key in ("SESSION_FILE_DIR", "UPLOAD_FOLDER"):
            folder = Path(app.config[key])
            leftovers = [p.name for p in folder.iterdir() if p.name.startswith(".ace_ready_")]
            assert leftovers == []


class TestCiWorkflowAndOperationalDocs:
    def test_ci_workflow_gates_and_least_privilege(self):
        ci_text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        try:
            import yaml
            data = yaml.safe_load(ci_text)
            assert data.get("permissions") == {"contents": "read"}
            on_section = data.get("on") or data.get(True)
            assert "push" in on_section
            assert "pull_request" in on_section
            assert "workflow_dispatch" in on_section
            assert "pull_request_target" not in on_section
            assert "docker-verify" in data["jobs"]
        except ImportError:
            assert "permissions:\n  contents: read" in ci_text
            assert "  push:" in ci_text
            assert "  pull_request:" in ci_text
            assert "  workflow_dispatch:" in ci_text
            assert "pull_request_target" not in ci_text
            assert "  docker-verify:" in ci_text

        assert "continue-on-error" not in ci_text
        assert "pip install --upgrade pip" not in ci_text
        assert "flake8==7.5.0" in ci_text
        assert "pip-audit==2.10.1" in ci_text
        assert "node --check" in ci_text
        assert "browser_runner/build_headers.mjs --check" in ci_text
        assert "tools/verify_third_party_manifest.py" in ci_text
        assert "CVE-2026-137940" in ci_text
        assert "/ready" in ci_text
        assert "/health" in ci_text
        assert 'test "$uid" -ne 0' in ci_text

    def test_runbook_and_requirements_pins_present(self):
        runbook = (REPO_ROOT / "docs" / "OPERATIONAL_RUNBOOK.md").read_text(encoding="utf-8")
        for term in ("/health", "/ready", "TRUST_PROXY_COUNT", "ENABLE_HSTS", "CODE_RUNNER_ORIGIN", "workers 1", "compiler.wasm"):
            assert term in runbook

        rt = (REPO_ROOT / "requirements.txt").read_text(encoding="utf-8")
        for pin in (
            "anyio==4.14.2",
            "certifi==2026.10.18",
            "cryptography==50.0.0",
            "pillow==13.0.0",
            "urllib3==2.8.0",
            "Werkzeug==3.1.9",
        ):
            assert pin in rt

        dev = (REPO_ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
        assert "pytest==9.0.3" in dev
        assert shutil.which("node") is not None
