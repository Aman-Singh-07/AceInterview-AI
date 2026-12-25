import io
import os
import threading
import pytest
from unittest.mock import patch

# Prevent real .env Watsonx credentials from loading into automated tests BEFORE
# importing config.py (load_dotenv() respects existing env vars with override=False).
os.environ["WATSONX_API_KEY"] = ""
os.environ["WATSONX_PROJECT_ID"] = ""
os.environ["WATSONX_URL"] = "https://127.0.0.1.invalid"

from config import Config
from app import create_app


def _join_request_worker_threads(timeout=2.0):
    """Joins any non-daemon request-scoped worker threads (e.g. dashboard analysis)."""
    for t in threading.enumerate():
        if (
            t is not threading.main_thread()
            and not t.daemon
            and not t.name.startswith("watsonx-chat")
            and t.is_alive()
        ):
            t.join(timeout=timeout)


def _blocked_provider_call(*args, **kwargs):
    raise RuntimeError(
        "Blocked attempt to initialize or invoke live IBM Watsonx provider inside automated tests."
    )


@pytest.fixture(autouse=True)
def block_live_watsonx_in_tests(monkeypatch):
    """
    Test-only isolation layer preventing accidental real Watsonx credential
    inheritance, SDK client creation, or network inference even if real env vars
    are present on the host. Tests that simulate provider behavior explicitly
    patch `granite_client.ModelInference`, `granite_client.Credentials`,
    `get_watsonx_model`, or `generate_ai_response` inside the test body.
    """
    monkeypatch.delenv("WATSONX_API_KEY", raising=False)
    monkeypatch.delenv("WATSONX_PROJECT_ID", raising=False)
    monkeypatch.setenv("WATSONX_URL", "https://127.0.0.1.invalid")
    monkeypatch.setattr(Config, "WATSONX_API_KEY", None, raising=False)
    monkeypatch.setattr(Config, "WATSONX_PROJECT_ID", None, raising=False)

    from agents.clients import granite_client as gc
    gc.reset_watsonx_model()

    with patch("agents.clients.granite_client.ModelInference", side_effect=_blocked_provider_call), \
         patch("agents.clients.granite_client.Credentials", side_effect=_blocked_provider_call):
        yield
        # Always wait for background analysis threads before tearing down mocks.
        _join_request_worker_threads(timeout=3.0)

    gc.reset_watsonx_model()


def build_synthetic_pdf(text="Python Flask Developer with AWS and SQL experience in backend engineering"):
    """Builds a minimal valid single-page PDF in memory for isolated testing."""
    safe_text = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({safe_text}) Tj ET".encode("latin-1")
    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n",
        b"4 0 obj\n<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(buf.tell())
        buf.write(obj)
    xref_pos = buf.tell()
    buf.write(f"xref\n0 {len(objs) + 1}\n".encode())
    buf.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.write(f"{off:010d} 00000 n \n".encode())
    buf.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode())
    return buf.getvalue()


@pytest.fixture
def synthetic_pdf_bytes():
    """Returns minimal valid synthetic PDF bytes."""
    return build_synthetic_pdf()


@pytest.fixture
def app(tmp_path, monkeypatch):
    """Create and configure a new isolated app instance for each test."""
    upload_dir = tmp_path / "uploads"
    session_dir = tmp_path / "flask_session"
    upload_dir.mkdir(parents=True, exist_ok=True)
    session_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(Config, "UPLOAD_FOLDER", str(upload_dir))
    monkeypatch.setattr(Config, "SESSION_FILE_DIR", str(session_dir))

    from agents.resume.resume_agent import resume_cache
    resume_cache.clear()

    app = create_app()
    app.config.update({
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "SESSION_TYPE": "filesystem",
        "UPLOAD_FOLDER": str(upload_dir),
        "SESSION_FILE_DIR": str(session_dir),
    })

    yield app

    # Ensure request-scoped background worker threads finish before tmp_path cleanup
    _join_request_worker_threads(timeout=3.0)


@pytest.fixture
def client(app):
    """A test client for the app."""
    return app.test_client()


@pytest.fixture
def runner(app):
    """A test runner for the app's click commands."""
    return app.test_cli_runner()


@pytest.fixture
def mock_granite_ai():
    """Mocks the generate_ai_response at all call sites to prevent real API calls."""
    with patch('agents.clients.granite_helper.generate_ai_response') as mock_helper, \
         patch('agents.clients.bob_client.generate_ai_response') as mock_bob, \
         patch('agents.resume.resume_agent.generate_ai_response') as mock_resume, \
         patch('agents.clients.granite_client.generate_ai_response') as mock_base:

        mock_helper.return_value = ('{}', None)
        mock_bob.side_effect = mock_helper
        mock_resume.side_effect = mock_helper
        mock_base.side_effect = mock_helper

        yield mock_helper
        # Join request-scoped background threads BEFORE exiting the patch context
        # so an in-flight thread can never invoke unmocked generate_ai_response().
        _join_request_worker_threads(timeout=3.0)
