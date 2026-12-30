import ast
import fnmatch
import json
from pathlib import Path
import threading
import time
import pytest
from config import Config, _build_runtime_settings, _is_weak_secret
from utils.job_manager import JobManager
from utils.session_manager import STATUS_IN_PROGRESS

REPO_ROOT = Path(__file__).resolve().parent.parent


def _parse_dockerignore(path: Path):
    patterns = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        negated = line.startswith("!")
        pat = line[1:].strip() if negated else line
        patterns.append((negated, pat))
    return patterns


def _is_dockerignored(rel_path: str, patterns) -> bool:
    rel = rel_path.replace("\\", "/").lstrip("./")
    ignored = False
    for negated, pat in patterns:
        norm_pat = pat.lstrip("./")
        dir_match = False
        if norm_pat.endswith("/"):
            prefix = norm_pat.rstrip("/")
            dir_match = rel == prefix or rel.startswith(prefix + "/")
        else:
            basename = rel.rsplit("/", 1)[-1]
            dir_match = (
                fnmatch.fnmatch(rel, norm_pat)
                or fnmatch.fnmatch(basename, norm_pat)
                or rel.startswith(norm_pat + "/")
            )
        if dir_match:
            ignored = not negated
    return ignored


class TestProductionConfigAndCookies:
    def test_dev_defaults_allow_local_http_and_keep_cookie_protections(self):
        s = _build_runtime_settings({"FLASK_ENV": "development"})
        assert s["is_production"] is False
        assert s["cookie_secure"] is False
        assert s["debug"] is False

        assert Config.SESSION_COOKIE_HTTPONLY is True
        assert Config.SESSION_COOKIE_SAMESITE == "Lax"
        assert Config.SESSION_PERMANENT is False
        assert Config.SESSION_USE_SIGNER is True

    def test_production_defaults_enable_secure_cookies(self):
        s = _build_runtime_settings({"FLASK_ENV": "production"})
        assert s["is_production"] is True
        assert s["cookie_secure"] is True

        explicit_http = _build_runtime_settings({"FLASK_ENV": "production", "SESSION_COOKIE_SECURE": "0"})
        assert explicit_http["cookie_secure"] is False

    @pytest.mark.parametrize("bad_secret", [None, "", "   ", "short", "your_secret_here", "changeme", "secret"])
    def test_production_rejects_missing_or_weak_secret_key(self, bad_secret):
        assert _is_weak_secret(bad_secret) is True
        cfg = {
            "TESTING": False,
            "DEBUG": False,
            "SECRET_KEY": bad_secret,
            "GRANITE_MODEL_ID": Config.VALID_MODELS[0],
            "SESSION_COOKIE_SECURE": True,
        }
        with pytest.raises(ValueError, match="SECRET_KEY"):
            Config.validate_for_runtime(cfg, env={"FLASK_ENV": "production", "SECRET_KEY": bad_secret or ""})

    def test_production_rejects_debug_mode_and_implicit_insecure_cookie(self):
        strong = "a" * 32
        with pytest.raises(ValueError, match="FLASK_DEBUG"):
            Config.validate_for_runtime(
                {"TESTING": False, "DEBUG": True, "SECRET_KEY": strong, "SESSION_COOKIE_SECURE": True},
                env={"FLASK_ENV": "production", "SECRET_KEY": strong},
            )
        with pytest.raises(ValueError, match="SESSION_COOKIE_SECURE"):
            Config.validate_for_runtime(
                {"TESTING": False, "DEBUG": False, "SECRET_KEY": strong, "SESSION_COOKIE_SECURE": False},
                env={"FLASK_ENV": "production", "SECRET_KEY": strong},
            )

    def test_production_accepts_valid_config(self):
        strong = "x9" * 24
        Config.validate_for_runtime(
            {
                "TESTING": False,
                "DEBUG": False,
                "SECRET_KEY": strong,
                "GRANITE_MODEL_ID": Config.VALID_MODELS[0],
                "SESSION_COOKIE_SECURE": True,
            },
            env={"FLASK_ENV": "production", "SECRET_KEY": strong},
        )


class TestHealthAndDeploymentConfig:
    def test_health_endpoint_lightweight_no_session_and_rate_limit_exempt(self, client, mock_granite_ai):
        for _ in range(60):
            res = client.get("/health")
            assert res.status_code == 200
            assert res.get_json() == {"status": "ok"}
            assert "Set-Cookie" not in res.headers
            assert res.headers.get("X-Content-Type-Options") == "nosniff"
            assert "Content-Security-Policy" in res.headers
        mock_granite_ai.assert_not_called()

    def test_dockerfile_procfile_port_and_gthread_configuration(self):
        dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
        procfile = (REPO_ROOT / "Procfile").read_text(encoding="utf-8")
        app_src = (REPO_ROOT / "app.py").read_text(encoding="utf-8")

        for content in (dockerfile, procfile):
            assert "--workers 1" in content
            assert "--worker-class gthread" in content
            assert "--threads 8" in content
            assert "--timeout 180" in content
            assert "${PORT:-5000}" in content
            assert "app:create_app()" in content

        assert "HEALTHCHECK" in dockerfile
        assert "/health" in dockerfile

        # Ensure module-level duplicate create_app() execution was removed
        tree = ast.parse(app_src)
        top_level_calls = [
            node for node in tree.body
            if isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Name)
            and node.value.func.id == "create_app"
        ]
        assert top_level_calls == []

    def test_dockerignore_excludes_sensitive_and_runtime_paths_but_keeps_app_files(self):
        dockerignore = REPO_ROOT / ".dockerignore"
        assert dockerignore.is_file()
        patterns = _parse_dockerignore(dockerignore)

        must_ignore = [
            ".git",
            ".git/config",
            ".env",
            ".env.local",
            "flask_session/0123456789abcdef0123456789abcdef",
            "uploads/resumes/resume_" + "1" * 32 + ".pdf",
            "uploads/jobs/00000000-0000-4000-8000-000000000000.json",
            "venv/bin/python",
            "__pycache__/app.cpython-313.pyc",
            "routes/__pycache__/upload_routes.cpython-313.pyc",
            ".pytest_cache/v/cache",
            "app.log",
            "private.key",
            "cert.pem",
            "docs/SRS.md",
            "tests/conftest.py",
            "AceInterview AI Problem Statement.pdf",
            "AceInterview AI Project Submission.pptx",
        ]
        for rel in must_ignore:
            assert _is_dockerignored(rel, patterns), f"Expected .dockerignore to exclude {rel}"

        must_keep = [
            "app.py",
            "config.py",
            "extensions.py",
            "requirements.txt",
            "Procfile",
            "routes/upload_routes.py",
            "services/resume_service.py",
            "agents/clients/granite_client.py",
            "prompts/coding_prompt.py",
            "schemas/types.py",
            "utils/session_manager.py",
            "templates/base.html",
            "static/js/main.js",
            "static/css/main.css",
            ".env.example",
        ]
        for rel in must_keep:
            assert not _is_dockerignored(rel, patterns), f"Expected .dockerignore to preserve {rel}"


class TestConcurrentRequestsAndSessionIntegrity:
    def test_polling_and_health_stay_responsive_during_slow_ai_and_duplicate_blocked(self, app, mock_granite_ai):
        conc_fn = "resume_" + "2" * 32 + ".pdf"
        with app.app_context():
            job_id = JobManager.create_job(filename=conc_fn, role="SWE", owner_token="owner-tok")

        ai_client = app.test_client()
        with ai_client.session_transaction() as sess:
            sess["job_owner_token"] = "owner-tok"
            sess["uploaded_filename"] = conc_fn
            sess["analyzed_filename"] = conc_fn
            sess["resume_status"] = "completed"
            sess["ats_score"] = 80
            sess["active_job_id"] = job_id
            sess["interview_questions"] = [
                {"id": 1, "category": "Technical", "difficulty": "Medium", "question": "Q1?"},
                {"id": 2, "category": "Technical", "difficulty": "Medium", "question": "Q2?"},
            ]
            sess["current_q_index"] = 0
            sess["interview_results"] = []
            sess["interview_status"] = STATUS_IN_PROGRESS

        gate_started = threading.Event()
        gate_release = threading.Event()

        def slow_ai(system_prompt, user_prompt=None, **kwargs):
            gate_started.set()
            gate_release.wait(timeout=2.0)
            return json.dumps({
                "rubric_type": "Technical",
                "dimensions": [
                    {"key": "technical_correctness", "applicable": True, "rating": 3, "rationale": "Accurate."},
                    {"key": "reasoning_problem_solving", "applicable": True, "rating": 3, "rationale": "Sound."},
                    {"key": "completeness_relevance", "applicable": True, "rating": 4, "rationale": "Complete."},
                    {"key": "practical_application", "applicable": True, "rating": 3, "rationale": "Practical."},
                    {"key": "clarity_precision", "applicable": True, "rating": 3, "rationale": "Clear."},
                ],
                "strengths": ["Clear"],
                "weaknesses": ["SLAs"],
                "improved_answer": "Add latency targets.",
                "interview_tip": "Use numbers.",
            }), None

        mock_granite_ai.side_effect = slow_ai
        outcomes = {}

        def run_slow_answer():
            outcomes["ai"] = ai_client.post(
                "/api/interview/answer",
                json={"answer": "I use retries and circuit breakers.", "question_index": 0},
            ).status_code

        t_ai = threading.Thread(target=run_slow_answer)
        t_ai.start()
        assert gate_started.wait(timeout=1.0)

        # Separate clients hitting /health and status polling while AI call is blocked
        poll_client = app.test_client()
        with poll_client.session_transaction() as sess:
            sess["job_owner_token"] = "owner-tok"
            sess["uploaded_filename"] = conc_fn
            sess["active_job_id"] = job_id

        t0 = time.monotonic()
        h_res = poll_client.get("/health")
        p_res = poll_client.get(f"/api/dashboard/status/{job_id}")
        elapsed = time.monotonic() - t0

        assert h_res.status_code == 200
        assert p_res.status_code == 200
        assert p_res.get_json()["status"] == "queued"
        assert "owner_token" not in p_res.get_json()
        assert elapsed < 0.5

        # Same-session duplicate submission while AI is in flight returns 409 Conflict
        dup_client = app.test_client()
        with dup_client.session_transaction() as sess:
            sess["job_owner_token"] = "owner-tok"
            sess["uploaded_filename"] = conc_fn
            sess["analyzed_filename"] = conc_fn
            sess["resume_status"] = "completed"
            sess["ats_score"] = 80
            sess["interview_questions"] = [{"id": 1, "question": "Q1?"}, {"id": 2, "question": "Q2?"}]
            sess["current_q_index"] = 0
        dup_res = dup_client.post(
            "/api/interview/answer",
            json={"answer": "Duplicate answer.", "question_index": 0},
        )
        assert dup_res.status_code == 409

        gate_release.set()
        t_ai.join(timeout=3.0)
        assert outcomes["ai"] == 200
        with ai_client.session_transaction() as sess:
            assert sess["current_q_index"] == 1
