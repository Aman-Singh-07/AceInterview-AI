import os
from dotenv import load_dotenv

load_dotenv()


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


class Config:
    import secrets
    SECRET_KEY = os.environ.get('SECRET_KEY')
    if not SECRET_KEY or SECRET_KEY.startswith('your_'):
        SECRET_KEY = secrets.token_hex(32)
    
    DEBUG = _str_to_bool(os.environ.get('FLASK_DEBUG'), default=False)
    if DEBUG and os.environ.get('FLASK_ENV') == 'production':
        raise ValueError("FLASK_DEBUG=1 is not allowed in production!")
    WATSONX_API_KEY = os.environ.get('WATSONX_API_KEY')
    WATSONX_PROJECT_ID = os.environ.get('WATSONX_PROJECT_ID')
    WATSONX_URL = os.environ.get('WATSONX_URL')
    UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), 'uploads')
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024
    
    # Task 6.7: Validate GRANITE_MODEL_ID
    VALID_MODELS = [
        "ibm/granite-13b-chat-v2",
        "ibm/granite-8b-code-instruct",
        "meta-llama/llama-2-70b-chat",
        "meta-llama/llama-3-8b-instruct",
        "meta-llama/llama-3-70b-instruct",
        "meta-llama/llama-3-3-70b-instruct",
        "mistralai/mistral-small-3-1-24b-instruct-2503"
    ]
    GRANITE_MODEL_ID = os.environ.get('GRANITE_MODEL_ID', "meta-llama/llama-3-3-70b-instruct")
    if GRANITE_MODEL_ID not in VALID_MODELS:
        raise ValueError(f"Invalid GRANITE_MODEL_ID: '{GRANITE_MODEL_ID}'. Must be one of {VALID_MODELS}")
    
    # Server-Side Session configuration (Task 6.4)
    # Using filesystem backend to avoid Redis dependency for the prototype
    SESSION_TYPE = 'filesystem'
    SESSION_FILE_DIR = os.path.join(os.path.dirname(__file__), 'flask_session')
    SESSION_PERMANENT = False
    SESSION_USE_SIGNER = True
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'