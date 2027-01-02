from datetime import datetime
import logging
import os
import tempfile
import threading
from flask import Flask, jsonify, render_template, request
from flask_wtf.csrf import CSRFError
from werkzeug.exceptions import HTTPException
from config import Config
from routes.upload_routes import upload_bp
from routes.interview_routes import interview_bp  # <--- NEW IMPORT
from routes.coding_routes import coding_bp
from routes.roadmap_routes import roadmap_bp
from routes.report_routes import report_bp
from routes.planner_routes import planner_bp
from routes.progress_report_routes import progress_report_bp
from routes.license_routes import license_bp

_cleanup_sweeper_lock = threading.Lock()
_cleanup_sweepers = {}


def _run_retention_sweep(app):
    """Runs one safe sweep of expired temp resumes, stale jobs, and expired server sessions."""
    from utils.file_validator import cleanup_abandoned_resumes
    from utils.job_manager import JobManager
    from utils.session_manager import cleanup_expired_session_files
    with app.app_context():
        try:
            JobManager.cleanup_stale_jobs()
            cleanup_abandoned_resumes(app.config['UPLOAD_FOLDER'])
            cleanup_expired_session_files(app)
        except Exception as exc:
            logging.warning("retention_sweep_error type=%s", type(exc).__name__)


def _ensure_cleanup_sweeper(app):
    """
    Starts at most ONE lightweight daemon cleanup thread per canonical
    UPLOAD_FOLDER so abandoned PDFs and stale job files are deleted even
    with zero incoming traffic. Never spawns duplicate workers.
    """
    from utils.file_validator import CLEANUP_INTERVAL_SECONDS
    key = os.path.realpath(app.config['UPLOAD_FOLDER'])
    with _cleanup_sweeper_lock:
        existing = _cleanup_sweepers.get(key)
        if existing is not None and existing["thread"].is_alive():
            return False
        stop_event = threading.Event()

        def _loop():
            while not stop_event.wait(CLEANUP_INTERVAL_SECONDS):
                _run_retention_sweep(app)

        t = threading.Thread(
            target=_loop,
            name="ace-retention-sweeper",
            daemon=True,
        )
        _cleanup_sweepers[key] = {"thread": t, "stop": stop_event}
        t.start()
        return True


def _is_cacheable_public_api_get():
    """
    True strictly for non-personalized, public read-only problem detail GETs
    returning 200 or 304 (error responses are never cached).
    """
    if request.method != 'GET':
        return False
    path = request.path or ''
    if path.startswith('/api/coding/problems/'):
        return True
    return False


def _apply_cache_policy(response):
    """
    Centralizes sensitive-response Cache-Control protections without penalizing
    static assets or genuinely public non-personalized metadata GETs.
    """
    path = request.path or ''
    if path.startswith('/static/'):
        return
    if _is_cacheable_public_api_get() and response.status_code in (200, 304):
        if 'Cache-Control' in response.headers:
            return
    existing_cc = response.headers.get('Cache-Control', '')
    if existing_cc and 'no-store' in existing_cc.lower():
        response.headers.setdefault('Pragma', 'no-cache')
        response.headers.setdefault('Expires', '0')
        return
    response.headers['Cache-Control'] = 'no-store'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'


def create_app():
    from werkzeug.middleware.proxy_fix import ProxyFix

    app = Flask(__name__)
    app.config.from_object(Config)
    Config.validate_for_runtime(app.config)

    # Warn loudly when non-test startup omits FLASK_ENV=production or runs multi-worker
    # with in-process memory rate limits / job admission.
    flask_env = str(os.environ.get('FLASK_ENV', '')).strip().lower()
    if not app.config.get('TESTING') and not os.environ.get('PYTEST_CURRENT_TEST'):
        if not flask_env:
            logging.warning(
                "FLASK_ENV is unset; development defaults are active (ephemeral SECRET_KEY "
                "and non-Secure session cookies if unset). Set FLASK_ENV=production for deployment."
            )
        storage_uri = str(app.config.get('RATELIMIT_STORAGE_URI') or 'memory://')
        web_concurrency = os.environ.get('WEB_CONCURRENCY') or os.environ.get('GUNICORN_WORKERS')
        if web_concurrency and str(web_concurrency).strip().isdigit() and int(web_concurrency) > 1:
            logging.warning(
                "WEB_CONCURRENCY=%s detected; in-process job admission caps and memory:// "
                "rate limits are NOT shared across multiple worker processes. Use --workers 1 "
                "or configure a shared RATELIMIT_STORAGE_URI.",
                int(web_concurrency),
            )
        elif app.config.get('IS_PRODUCTION') and storage_uri == 'memory://':
            logging.info(
                "rate_limiter storage=memory:// scope=single_worker "
                "(supported strictly with --workers 1 gthread deployment)."
            )

    # Apply ProxyFix strictly with the explicit validated hop count BEFORE routes/limiter.
    proxy_hops = int(app.config.get('TRUST_PROXY_COUNT') or 0)
    if proxy_hops > 0:
        app.wsgi_app = ProxyFix(
            app.wsgi_app,
            x_for=proxy_hops,
            x_proto=proxy_hops,
            x_host=proxy_hops,
        )

    # Initialize Server-Side Session BEFORE startup sweep so session_interface is available
    from flask_session import Session
    os.makedirs(app.config['SESSION_FILE_DIR'], exist_ok=True)
    Session(app)

    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    # Clean expired abandoned resumes, stale jobs, & expired sessions immediately on startup
    _run_retention_sweep(app)
    if not app.config.get('TESTING') and not os.environ.get('PYTEST_CURRENT_TEST'):
        _ensure_cleanup_sweeper(app)

    # Register Blueprints
    app.register_blueprint(upload_bp)
    app.register_blueprint(interview_bp)       # <--- NEW REGISTRATION
    app.register_blueprint(coding_bp)
    app.register_blueprint(roadmap_bp)
    app.register_blueprint(report_bp)
    app.register_blueprint(planner_bp)
    app.register_blueprint(progress_report_bp)
    app.register_blueprint(license_bp)

    # Initialize Extensions (CSRF, Limiter) — fail closed on limiter storage errors
    from extensions import csrf, limiter
    csrf.init_app(app)
    try:
        limiter.init_app(app)
    except Exception as exc:
        logging.error("rate_limiter_init_failed error_class=%s", type(exc).__name__)
        raise RuntimeError(
            "Failed to initialize rate limiter storage backend. Verify RATELIMIT_STORAGE_URI."
        ) from None

    @app.after_request
    def set_security_headers(response):
        from config import validate_code_runner_origin
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
        response.headers['Permissions-Policy'] = (
            'camera=(), microphone=(), geolocation=(), payment=(), usb=()'
        )
        # Do not emit deprecated X-XSS-Protection filter header (Phase 9F-B).
        response.headers.pop('X-XSS-Protection', None)

        runner_origin = validate_code_runner_origin(
            app.config.get('CODE_RUNNER_ORIGIN'),
            is_production=bool(app.config.get('IS_PRODUCTION', False)),
            raise_on_invalid=False,
        )
        # Never permit same-origin framing of the runner into Flask's own origin.
        request_origin = request.host_url.rstrip('/').lower()
        frame_src = runner_origin if (runner_origin and runner_origin.lower() != request_origin) else "'none'"
        # style-src keeps 'unsafe-inline' only for existing inline style attributes/print CSS;
        # script-src enforces zero inline scripts or eval on the Flask app origin.
        response.headers['Content-Security-Policy'] = (
            "default-src 'self'; "
            "base-uri 'self'; "
            "object-src 'none'; "
            "frame-ancestors 'none'; "
            "form-action 'self'; "
            "script-src 'self' https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "font-src 'self' https://cdn.jsdelivr.net; "
            "img-src 'self' data:; "
            f"frame-src {frame_src}"
        )

        # HSTS is opt-in and emitted strictly over verified HTTPS in production
        # (never includeSubDomains or preload without domain-wide HTTPS verification).
        if (
            app.config.get('IS_PRODUCTION')
            and app.config.get('ENABLE_HSTS')
            and request.is_secure
        ):
            response.headers['Strict-Transport-Security'] = 'max-age=31536000'

        _apply_cache_policy(response)
        return response

    @app.before_request
    def enforce_session_expiration():
        if request.path in ('/health', '/ready') or request.path.startswith('/static/'):
            return None
        from utils.session_manager import check_session_expiration
        check_session_expiration()
        return None

    @app.context_processor
    def utility_processor():
        from flask import has_request_context, session
        from utils.score_calculator import get_score_color_class, get_score_tone, get_readiness_label
        from utils.session_manager import get_assessment_summary, get_workflow_state

        pipeline_nav = None
        workflow = None
        if has_request_context():
            summary = get_assessment_summary()
            workflow = get_workflow_state()
            pipeline_nav = {
                "summary": summary,
                "workflow": workflow,
                "resume_filename": session.get("analyzed_filename") or session.get("uploaded_filename"),
                "has_coding_result": isinstance(session.get("last_review"), dict),
            }
        return dict(
            get_score_color_class=get_score_color_class,
            get_score_tone=get_score_tone,
            get_readiness_label=get_readiness_label,
            pipeline_nav=pipeline_nav,
            workflow=workflow,
            model_display_name=Config.get_model_display_name(),
            current_year=datetime.now().year,
        )

    @app.errorhandler(CSRFError)
    def handle_csrf_error(e):
        if request.path.startswith('/api/'):
            return jsonify({
                "status": "error",
                "message": "Security token missing or expired. Please refresh the page and try again.",
            }), 400
        return render_template(
            'errors/message.html',
            code=400,
            title="Session Security Check Failed",
            message="Your form token expired or the referrer header was missing. Please refresh and try again.",
        ), 400

    @app.errorhandler(HTTPException)
    def handle_http_exception(e):
        if request.path.startswith('/api/'):
            msg = "Too many requests. Please wait a moment and try again." if e.code == 429 else (e.description or e.name)
            return jsonify({"status": "error", "message": msg}), e.code or 500
        if e.code == 404:
            return render_template('errors/404.html'), 404
        if e.code == 500:
            return render_template('errors/500.html'), 500
        return render_template(
            'errors/message.html',
            code=e.code or 500,
            title=e.name,
            message=e.description or "Unable to complete this request.",
        ), e.code or 500

    @app.errorhandler(404)
    def page_not_found(e):
        if request.path.startswith('/api/'):
            return jsonify({"status": "error", "message": "API endpoint not found."}), 404
        return render_template('errors/404.html'), 404

    @app.errorhandler(500)
    def internal_server_error(e):
        if request.path.startswith('/api/'):
            return jsonify({"status": "error", "message": "Internal server error. Please try again."}), 500
        return render_template('errors/500.html'), 500

    def _check_writable_dir(path):
        """Returns True iff path exists as a writable directory without leaking path details."""
        if not path or not os.path.isdir(path):
            return False
        probe_path = None
        try:
            fd, probe_path = tempfile.mkstemp(prefix='.ace_ready_', dir=path)
            os.close(fd)
            return True
        except OSError:
            return False
        finally:
            if probe_path:
                try:
                    os.unlink(probe_path)
                except OSError:
                    pass

    @app.route('/health', methods=['GET'])
    @limiter.exempt
    def health_check():
        """Lightweight liveness probe with no external AI calls or internal details."""
        return jsonify({"status": "ok"}), 200

    @app.route('/ready', methods=['GET'])
    @limiter.exempt
    def readiness_check():
        """
        Lightweight readiness probe verifying required local writable runtime directories
        without calling external AI services, creating sessions, or exposing paths/secrets.
        """
        session_ok = _check_writable_dir(app.config.get('SESSION_FILE_DIR'))
        upload_ok = _check_writable_dir(app.config.get('UPLOAD_FOLDER'))
        ai_configured = bool(
            str(app.config.get('WATSONX_API_KEY') or '').strip()
            and str(app.config.get('WATSONX_PROJECT_ID') or '').strip()
        )
        ready = session_ok and upload_ok
        payload = {
            "status": "ready" if ready else "not_ready",
            "ai_configured": ai_configured,
            "checks": {
                "session_dir": "ok" if session_ok else "unavailable",
                "upload_dir": "ok" if upload_ok else "unavailable",
            },
        }
        return jsonify(payload), (200 if ready else 503)

    @app.route('/')
    def index():
        return render_template('index.html')

    return app


if __name__ == '__main__':
    application = create_app()
    application.run(
        host='0.0.0.0' if os.environ.get('PORT') else '127.0.0.1',
        port=int(os.environ.get('PORT') or '5000'),
        debug=application.config.get('DEBUG', False),
    )
