from datetime import timedelta
import os
import re
from urllib.parse import urlsplit
from dotenv import load_dotenv

load_dotenv()

CODE_RUNNER_PROTOCOL_VERSION = "1.0"
_RUNNER_HOST_RE = re.compile(r"^[A-Za-z0-9.-]+$")

CODE_RUNNER_LIMITS = {
    "max_code_chars": 10000,
    "max_stdin_chars": 262144,
    "max_stdout_bytes": 65536,
    "max_stderr_bytes": 65536,
    "cpp_max_wasm_memory_bytes": 128 * 1024 * 1024,
    "init_timeout_ms": 45000,
    "compile_timeout_ms": 30000,
    "timeouts_ms": {
        "javascript": 3000,
        "python": 3000,
        "cpp": 5000,
        "java": 5000,
    },
}


def validate_code_runner_origin(raw_value, is_production=False, raise_on_invalid=True):
    """
    Validates CODE_RUNNER_ORIGIN as a bare HTTP(S) origin with no path, query,
    fragment, wildcard, or credentials.

    - Empty/None returns '' (runner disabled cleanly; never hardcodes a domain).
    - Production requires HTTPS only.
    - Development/testing permits HTTP on localhost/127.0.0.1 or HTTPS.
    """
    if raw_value is None:
        return ""
    if not isinstance(raw_value, str):
        if raise_on_invalid:
            raise ValueError("CODE_RUNNER_ORIGIN must be a string URL origin.")
        return ""
    cleaned = raw_value.strip()
    if not cleaned:
        return ""
    if cleaned in ("*", "null") or "*" in cleaned:
        if raise_on_invalid:
            raise ValueError("CODE_RUNNER_ORIGIN cannot be a wildcard or 'null'.")
        return ""

    parts = urlsplit(cleaned)
    scheme = (parts.scheme or "").lower()
    host = (parts.hostname or "").lower()
    if parts.username or parts.password or parts.query or parts.fragment:
        if raise_on_invalid:
            raise ValueError("CODE_RUNNER_ORIGIN must not contain credentials, query, or fragment.")
        return ""
    if parts.path not in ("", "/"):
        if raise_on_invalid:
            raise ValueError("CODE_RUNNER_ORIGIN must be a bare origin with no path.")
        return ""
    if not host or not _RUNNER_HOST_RE.match(host):
        if raise_on_invalid:
            raise ValueError("CODE_RUNNER_ORIGIN contains an invalid hostname.")
        return ""
    try:
        port = parts.port
    except ValueError:
        if raise_on_invalid:
            raise ValueError("CODE_RUNNER_ORIGIN contains an invalid port.")
        return ""
    if port is not None and not (1 <= port <= 65535):
        if raise_on_invalid:
            raise ValueError("CODE_RUNNER_ORIGIN port must be between 1 and 65535.")
        return ""

    if scheme == "https":
        pass
    elif scheme == "http" and not is_production and host in ("localhost", "127.0.0.1"):
        pass
    else:
        if raise_on_invalid:
            msg = (
                "CODE_RUNNER_ORIGIN must use HTTPS in production."
                if is_production
                else "CODE_RUNNER_ORIGIN must use https:// (or http://localhost / http://127.0.0.1 in development)."
            )
            raise ValueError(msg)
        return ""

    if port is not None and not ((scheme == "https" and port == 443) or (scheme == "http" and port == 80)):
        return f"{scheme}://{host}:{port}"
    return f"{scheme}://{host}"


def _parse_bounded_int(value, default, *, min_val, max_val, name):
    """Safely parses a bounded integer environment variable without silent coercion."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return default
    if isinstance(value, bool):
        raise ValueError(f"{name} must be an integer between {min_val} and {max_val}.")
    try:
        parsed = int(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be an integer between {min_val} and {max_val}.") from exc
    if parsed < min_val or parsed > max_val:
        raise ValueError(f"{name} must be between {min_val} and {max_val}.")
    return parsed


def _parse_trust_proxy_count(raw_value):
    """Validates an explicit bounded reverse-proxy hop count (0..3; default 0)."""
    return _parse_bounded_int(raw_value, 0, min_val=0, max_val=3, name="TRUST_PROXY_COUNT")


_ALLOWED_LIMITER_SCHEMES = {"memory", "redis", "rediss", "memcached", "mongodb", "mongodb+srv"}


def _validate_rate_limit_storage_uri(raw_uri, *, raise_on_invalid=True):
    """
    Validates RATELIMIT_STORAGE_URI without echoing credentials in exceptions.
    Defaults to 'memory://' (strictly for single-worker deployment).
    """
    if raw_uri is None or (isinstance(raw_uri, str) and not raw_uri.strip()):
        return "memory://"
    if not isinstance(raw_uri, str):
        if raise_on_invalid:
            raise ValueError("RATELIMIT_STORAGE_URI must be a valid URI string.")
        return "memory://"
    cleaned = raw_uri.strip()
    if cleaned == "memory://":
        return "memory://"
    parts = urlsplit(cleaned)
    scheme = (parts.scheme or "").lower()
    if scheme not in _ALLOWED_LIMITER_SCHEMES:
        if raise_on_invalid:
            raise ValueError(
                "RATELIMIT_STORAGE_URI uses an unsupported scheme. "
                f"Allowed schemes: {sorted(_ALLOWED_LIMITER_SCHEMES)}."
            )
        return "memory://"
    if scheme != "memory" and not parts.hostname:
        if raise_on_invalid:
            raise ValueError("RATELIMIT_STORAGE_URI requires a valid host for external storage backends.")
        return "memory://"
    return cleaned


def _str_to_bool(value, default=False):
    """
    Safely converts an environment variable string to a boolean.

    THE FIX: os.environ.get('FLASK_DEBUG', default=False) previously
    returned whatever string was in the .env file (e.g. "False", "0"),
    and Python treats any non-empty string as truthy — so DEBUG was
    ALWAYS True in practice, even when someone explicitly set
    FLASK_DEBUG=False. This helper actually inspects the value.
    """
    if value is None:
        return default
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def _is_weak_secret(secret_value):
    """True when SECRET_KEY is missing, a template placeholder, or too short."""
    if not secret_value or not isinstance(secret_value, str):
        return True
    cleaned = secret_value.strip()
    if len(cleaned) < 16:
        return True
    lower = cleaned.lower()
    return lower.startswith('your_') or lower in {'changeme', 'secret', 'default', 'dev'}


def _build_runtime_settings(env=None):
    """Derives environment-aware configuration without mutating process env."""
    source = os.environ if env is None else env
    flask_env = str(source.get('FLASK_ENV', '')).strip().lower()
    is_production = flask_env == 'production'
    debug = _str_to_bool(source.get('FLASK_DEBUG'), default=False)
    raw_secret = source.get('SECRET_KEY')
    cookie_secure = _str_to_bool(source.get('SESSION_COOKIE_SECURE'), default=is_production)
    enable_hsts = _str_to_bool(source.get('ENABLE_HSTS'), default=False)
    return {
        'flask_env': flask_env,
        'is_production': is_production,
        'debug': debug,
        'raw_secret': raw_secret,
        'cookie_secure': cookie_secure,
        'enable_hsts': enable_hsts,
    }


class Config:
    import secrets
    _settings = _build_runtime_settings()

    SECRET_KEY = _settings['raw_secret']
    if _is_weak_secret(SECRET_KEY) and not _settings['is_production']:
        SECRET_KEY = secrets.token_hex(32)

    DEBUG = _settings['debug']
    IS_PRODUCTION = _settings['is_production']
    if DEBUG and IS_PRODUCTION:
        raise ValueError("FLASK_DEBUG=1 is not allowed in production!")
    WATSONX_API_KEY = os.environ.get('WATSONX_API_KEY')
    WATSONX_PROJECT_ID = os.environ.get('WATSONX_PROJECT_ID')
    WATSONX_URL = os.environ.get('WATSONX_URL')
    UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), 'uploads')
    MAX_CONTENT_LENGTH = _parse_bounded_int(
        os.environ.get('MAX_CONTENT_LENGTH_BYTES'),
        8 * 1024 * 1024,
        min_val=1024 * 1024,
        max_val=16 * 1024 * 1024,
        name='MAX_CONTENT_LENGTH_BYTES',
    )

    # Configurable PDF upload & extraction bounds (Phase 9B / F-09)
    PDF_MAX_FILE_SIZE_BYTES = _parse_bounded_int(
        os.environ.get('PDF_MAX_FILE_SIZE_BYTES'),
        5 * 1024 * 1024,
        min_val=1024,
        max_val=10 * 1024 * 1024,
        name='PDF_MAX_FILE_SIZE_BYTES',
    )
    PDF_MAX_UPLOAD_PAGES = _parse_bounded_int(
        os.environ.get('PDF_MAX_UPLOAD_PAGES'),
        20,
        min_val=1,
        max_val=100,
        name='PDF_MAX_UPLOAD_PAGES',
    )
    PDF_MAX_PAGE_EXTRACTED_CHARS = _parse_bounded_int(
        os.environ.get('PDF_MAX_PAGE_EXTRACTED_CHARS'),
        20000,
        min_val=500,
        max_val=100000,
        name='PDF_MAX_PAGE_EXTRACTED_CHARS',
    )
    PDF_MAX_TOTAL_EXTRACTED_CHARS = _parse_bounded_int(
        os.environ.get('PDF_MAX_TOTAL_EXTRACTED_CHARS'),
        100000,
        min_val=2000,
        max_val=500000,
        name='PDF_MAX_TOTAL_EXTRACTED_CHARS',
    )

    # Bounded in-process background resume-analysis execution (Phase 9B / single-worker scope)
    MAX_CONCURRENT_ANALYSIS_JOBS = _parse_bounded_int(
        os.environ.get('MAX_CONCURRENT_ANALYSIS_JOBS'),
        2,
        min_val=1,
        max_val=8,
        name='MAX_CONCURRENT_ANALYSIS_JOBS',
    )
    MAX_QUEUED_ANALYSIS_JOBS = _parse_bounded_int(
        os.environ.get('MAX_QUEUED_ANALYSIS_JOBS'),
        4,
        min_val=0,
        max_val=32,
        name='MAX_QUEUED_ANALYSIS_JOBS',
    )

    # Explicit trusted reverse-proxy hop count (0 = ignore forwarding headers)
    TRUST_PROXY_COUNT = _parse_trust_proxy_count(os.environ.get('TRUST_PROXY_COUNT'))

    # Rate-limiter storage backend (default memory:// = single-worker only; zero-cost)
    RAW_RATELIMIT_STORAGE_URI = os.environ.get('RATELIMIT_STORAGE_URI')
    RATELIMIT_STORAGE_URI = _validate_rate_limit_storage_uri(RAW_RATELIMIT_STORAGE_URI, raise_on_invalid=False)

    # Optional standalone cross-origin browser execution runner (Phase 5D-B).
    # Keep raw env string so validate_for_runtime() catches malformed non-empty values
    # instead of silently normalizing them to '' at startup.
    RAW_CODE_RUNNER_ORIGIN = os.environ.get('CODE_RUNNER_ORIGIN')
    CODE_RUNNER_ORIGIN = validate_code_runner_origin(
        RAW_CODE_RUNNER_ORIGIN,
        is_production=_settings['is_production'],
        raise_on_invalid=False,
    )
    CODE_RUNNER_PROTOCOL_VERSION = CODE_RUNNER_PROTOCOL_VERSION
    CODE_RUNNER_LIMITS = CODE_RUNNER_LIMITS

    # Verified active models on IBM Watsonx.ai us-south (2026-12-25)
    ACTIVE_MODELS = [
        "meta-llama/llama-3-3-70b-instruct",
        "mistralai/mistral-small-3-1-24b-instruct-2503",
    ]
    MODEL_DISPLAY_NAMES = {
        "meta-llama/llama-3-3-70b-instruct": "Meta Llama 3.3 70B Instruct",
        "mistralai/mistral-small-3-1-24b-instruct-2503": "Mistral Small 3.1 24B Instruct",
        "ibm/granite-13b-chat-v2": "IBM Granite 13B Chat v2 (Legacy)",
        "ibm/granite-8b-code-instruct": "IBM Granite 8B Code Instruct (Legacy)",
        "meta-llama/llama-2-70b-chat": "Meta Llama 2 70B Chat (Legacy)",
        "meta-llama/llama-3-8b-instruct": "Meta Llama 3 8B Instruct (Legacy)",
        "meta-llama/llama-3-70b-instruct": "Meta Llama 3 70B Instruct (Legacy)",
    }

    # Task 6.7: Validate GRANITE_MODEL_ID (legacy IDs retained only for config test compatibility)
    VALID_MODELS = [
        "ibm/granite-13b-chat-v2",
        "ibm/granite-8b-code-instruct",
        "meta-llama/llama-2-70b-chat",
        "meta-llama/llama-3-8b-instruct",
        "meta-llama/llama-3-70b-instruct",
        "meta-llama/llama-3-3-70b-instruct",
        "mistralai/mistral-small-3-1-24b-instruct-2503"
    ]
    GRANITE_MODEL_ID = os.environ.get('GRANITE_MODEL_ID', "meta-llama/llama-3-3-70b-instruct").strip()
    if GRANITE_MODEL_ID not in VALID_MODELS:
        raise ValueError(f"Invalid GRANITE_MODEL_ID: '{GRANITE_MODEL_ID}'. Must be one of {VALID_MODELS}")

    @classmethod
    def get_model_display_name(cls, model_id=None):
        """Returns a human-readable label for the configured Watsonx model."""
        active_id = model_id or cls.GRANITE_MODEL_ID
        return cls.MODEL_DISPLAY_NAMES.get(active_id, active_id)

    # Server-Side Session configuration (Task 6.4)
    # Using filesystem backend to avoid Redis dependency for the prototype
    SESSION_TYPE = 'filesystem'
    SESSION_FILE_DIR = os.path.join(os.path.dirname(__file__), 'flask_session')
    SESSION_PERMANENT = False
    PERMANENT_SESSION_LIFETIME = timedelta(hours=24)
    SESSION_USE_SIGNER = True
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    SESSION_COOKIE_SECURE = _settings['cookie_secure']
    ENABLE_HSTS = _settings['enable_hsts']

    @classmethod
    def validate_for_runtime(cls, app_config=None, env=None):
        """
        Enforces strict configuration validation across proxy, rate-limit, PDF,
        job-capacity, runner-origin, and production security settings without
        leaking secrets into exception messages.
        """
        cfg = app_config or {}
        if cfg.get('TESTING'):
            return

        source = os.environ if env is None else env
        flask_env = str(source.get('FLASK_ENV', '')).strip().lower()
        is_production = flask_env == 'production'

        # Validate non-secret operational controls in both development and production.
        if 'TRUST_PROXY_COUNT' in cfg:
            _parse_trust_proxy_count(cfg.get('TRUST_PROXY_COUNT'))
        elif source.get('TRUST_PROXY_COUNT') is not None:
            _parse_trust_proxy_count(source.get('TRUST_PROXY_COUNT'))

        if 'RAW_RATELIMIT_STORAGE_URI' in cfg and cfg.get('RAW_RATELIMIT_STORAGE_URI'):
            _validate_rate_limit_storage_uri(cfg.get('RAW_RATELIMIT_STORAGE_URI'), raise_on_invalid=True)
        elif 'RATELIMIT_STORAGE_URI' in cfg and cfg.get('RATELIMIT_STORAGE_URI') is not None:
            _validate_rate_limit_storage_uri(cfg.get('RATELIMIT_STORAGE_URI'), raise_on_invalid=True)
        elif source.get('RATELIMIT_STORAGE_URI') is not None:
            _validate_rate_limit_storage_uri(source.get('RATELIMIT_STORAGE_URI'), raise_on_invalid=True)

        max_content = _parse_bounded_int(
            cfg.get('MAX_CONTENT_LENGTH', cls.MAX_CONTENT_LENGTH),
            cls.MAX_CONTENT_LENGTH,
            min_val=1024 * 1024,
            max_val=16 * 1024 * 1024,
            name='MAX_CONTENT_LENGTH',
        )
        max_pdf_size = _parse_bounded_int(
            cfg.get('PDF_MAX_FILE_SIZE_BYTES', cls.PDF_MAX_FILE_SIZE_BYTES),
            cls.PDF_MAX_FILE_SIZE_BYTES,
            min_val=1024,
            max_val=10 * 1024 * 1024,
            name='PDF_MAX_FILE_SIZE_BYTES',
        )
        if max_pdf_size > max_content:
            raise ValueError("PDF_MAX_FILE_SIZE_BYTES cannot exceed MAX_CONTENT_LENGTH.")

        _parse_bounded_int(
            cfg.get('PDF_MAX_UPLOAD_PAGES', cls.PDF_MAX_UPLOAD_PAGES),
            cls.PDF_MAX_UPLOAD_PAGES,
            min_val=1,
            max_val=100,
            name='PDF_MAX_UPLOAD_PAGES',
        )
        _parse_bounded_int(
            cfg.get('PDF_MAX_PAGE_EXTRACTED_CHARS', cls.PDF_MAX_PAGE_EXTRACTED_CHARS),
            cls.PDF_MAX_PAGE_EXTRACTED_CHARS,
            min_val=500,
            max_val=100000,
            name='PDF_MAX_PAGE_EXTRACTED_CHARS',
        )
        _parse_bounded_int(
            cfg.get('PDF_MAX_TOTAL_EXTRACTED_CHARS', cls.PDF_MAX_TOTAL_EXTRACTED_CHARS),
            cls.PDF_MAX_TOTAL_EXTRACTED_CHARS,
            min_val=2000,
            max_val=500000,
            name='PDF_MAX_TOTAL_EXTRACTED_CHARS',
        )
        _parse_bounded_int(
            cfg.get('MAX_CONCURRENT_ANALYSIS_JOBS', cls.MAX_CONCURRENT_ANALYSIS_JOBS),
            cls.MAX_CONCURRENT_ANALYSIS_JOBS,
            min_val=1,
            max_val=8,
            name='MAX_CONCURRENT_ANALYSIS_JOBS',
        )
        _parse_bounded_int(
            cfg.get('MAX_QUEUED_ANALYSIS_JOBS', cls.MAX_QUEUED_ANALYSIS_JOBS),
            cls.MAX_QUEUED_ANALYSIS_JOBS,
            min_val=0,
            max_val=32,
            name='MAX_QUEUED_ANALYSIS_JOBS',
        )

        # Validate CODE_RUNNER_ORIGIN strictly against raw non-empty value so invalid
        # origins never silently normalize to '' during runtime validation (F-03).
        raw_runner = None
        if app_config is not None:
            if cfg.get('CODE_RUNNER_ORIGIN'):
                raw_runner = cfg.get('CODE_RUNNER_ORIGIN')
            elif 'RAW_CODE_RUNNER_ORIGIN' in cfg and cfg.get('RAW_CODE_RUNNER_ORIGIN'):
                raw_runner = cfg.get('RAW_CODE_RUNNER_ORIGIN')
            elif 'CODE_RUNNER_ORIGIN' not in cfg and source.get('CODE_RUNNER_ORIGIN'):
                raw_runner = source.get('CODE_RUNNER_ORIGIN')
        else:
            raw_runner = source.get('CODE_RUNNER_ORIGIN')

        if raw_runner is not None and (not isinstance(raw_runner, str) or raw_runner.strip()):
            validate_code_runner_origin(raw_runner, is_production=is_production, raise_on_invalid=True)

        if not is_production:
            return

        if cfg.get('DEBUG') or _str_to_bool(source.get('FLASK_DEBUG'), default=False):
            raise ValueError("FLASK_DEBUG must be disabled in production.")

        secret_val = cfg.get('SECRET_KEY') if app_config is not None else source.get('SECRET_KEY')
        if _is_weak_secret(secret_val):
            raise ValueError("SECRET_KEY must be set to a strong non-placeholder value (at least 16 characters) in production.")

        model_id = cfg.get('GRANITE_MODEL_ID', cls.GRANITE_MODEL_ID)
        if model_id not in cls.VALID_MODELS:
            raise ValueError(f"Invalid GRANITE_MODEL_ID: '{model_id}'.")

        if 'SESSION_COOKIE_SECURE' in cfg and not cfg['SESSION_COOKIE_SECURE']:
            # Allow explicit opt-out only if operator consciously sets SESSION_COOKIE_SECURE=0
            if source.get('SESSION_COOKIE_SECURE') is None:
                raise ValueError("SESSION_COOKIE_SECURE must be enabled in production.")