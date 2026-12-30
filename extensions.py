from flask_wtf.csrf import CSRFProtect
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

# Client IP is resolved from request.remote_addr, which Werkzeug ProxyFix updates
# strictly according to TRUST_PROXY_COUNT (default 0 = ignore forwarding headers).
# Storage backend is driven by app.config['RATELIMIT_STORAGE_URI'] (default
# memory:// for single-worker deployments; configure Redis only if multi-worker).
csrf = CSRFProtect()
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=["200 per day", "50 per hour"],
)
