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
    SECRET_KEY = os.environ.get('SECRET_KEY', 'default-dev-key')
    DEBUG = _str_to_bool(os.environ.get('FLASK_DEBUG'), default=False)
    WATSONX_API_KEY = os.environ.get('WATSONX_API_KEY')
    WATSONX_PROJECT_ID = os.environ.get('WATSONX_PROJECT_ID')
    WATSONX_URL = os.environ.get('WATSONX_URL')
    IBM_BOB_API_KEY = os.environ.get('IBM_BOB_API_KEY')
    UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), 'uploads')
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024