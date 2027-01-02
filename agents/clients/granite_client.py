import atexit
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from email.utils import parsedate_to_datetime
import hashlib
import json
import logging
import os
import random
import re
import threading
import time
from urllib.parse import urlsplit
import httpx
from ibm_watsonx_ai.foundation_models import ModelInference
from ibm_watsonx_ai.credentials import Credentials

_model_instance = None
_model_fingerprint = None
_model_lock = threading.Lock()
CONNECT_TIMEOUT_SECONDS = 10.0
DEFAULT_REQUEST_TIMEOUT = 25
TOTAL_AI_BUDGET_SECONDS = 55.0
MIN_RETRY_REMAINING_SECONDS = 4.0
MAX_AI_ATTEMPTS = 2
_BACKOFF_JITTER_MAX_SECONDS = 0.35
_CHAT_MAX_WORKERS = 4
_chat_executor = ThreadPoolExecutor(max_workers=_CHAT_MAX_WORKERS, thread_name_prefix="watsonx-chat")
_chat_slots = threading.BoundedSemaphore(_CHAT_MAX_WORKERS)
_ai_context = threading.local()

_SAFE_TOKEN_RE = re.compile(r'[^A-Za-z0-9_.:-]+')
# Suppress IBM SDK's unfiltered raw response body warning; structured sanitized
# diagnostics are emitted by _log_ai_event() instead.
logging.getLogger("ibm_watsonx_ai.wml_client_error").setLevel(logging.ERROR)


def _sanitize_token(value, max_len=64):
    if value is None:
        return None
    cleaned = _SAFE_TOKEN_RE.sub('', str(value).strip())
    return cleaned[:max_len] if cleaned else None


def set_ai_log_context(operation=None, correlation_id=None):
    """Sets privacy-safe per-thread diagnostic context for structured AI logs."""
    _ai_context.operation = _sanitize_token(operation, 40) if operation else None
    _ai_context.correlation_id = _sanitize_token(correlation_id, 32) if correlation_id else None


def clear_ai_log_context():
    """Clears per-thread diagnostic context."""
    _ai_context.operation = None
    _ai_context.correlation_id = None


def get_last_ai_error_meta():
    """Returns sanitized metadata from the most recent AI call on this thread."""
    meta = getattr(_ai_context, "last_meta", None)
    return dict(meta) if isinstance(meta, dict) else {}


def _set_last_ai_meta(meta):
    _ai_context.last_meta = dict(meta) if isinstance(meta, dict) else {}


class IBMServiceError(Exception):
    """Base error carrying sanitized classification metadata without raw provider bodies."""

    def __init__(
        self,
        message="",
        *,
        category="provider_error",
        retryable=False,
        auto_retry=False,
        http_status=None,
        provider_code=None,
        retry_after=None,
        trace_id=None,
    ):
        super().__init__(message)
        self.category = category
        self.retryable = bool(retryable)
        self.auto_retry = bool(auto_retry)
        self.http_status = http_status
        self.provider_code = provider_code
        self.retry_after = retry_after
        self.trace_id = trace_id


class TransientIBMError(IBMServiceError):
    def __init__(self, message="", **kwargs):
        kwargs.setdefault("category", "provider_unavailable")
        kwargs.setdefault("retryable", True)
        kwargs.setdefault("auto_retry", True)
        super().__init__(message, **kwargs)


class PermanentIBMError(IBMServiceError):
    def __init__(self, message="", **kwargs):
        kwargs.setdefault("category", "provider_error")
        kwargs.setdefault("retryable", False)
        kwargs.setdefault("auto_retry", False)
        super().__init__(message, **kwargs)


def is_watsonx_configured():
    """True when both Watsonx API key and project ID are present (never exposes values)."""
    return bool((os.getenv("WATSONX_API_KEY") or "").strip() and (os.getenv("WATSONX_PROJECT_ID") or "").strip())


def classify_availability_state(category):
    """Maps internal error categories to stable user-facing availability states."""
    mapping = {
        "ok": "available",
        "ai_not_configured": "ai_not_configured",
        "auth_error": "auth_failure",
        "authorization_error": "auth_failure",
        "rate_limit": "rate_limit",
        "concurrency_limit": "rate_limit",
        "rate_or_usage_limit_unknown": "rate_limit",
        "monthly_quota_exhausted": "rate_limit",
        "timeout": "timeout",
        "provider_unavailable": "provider_unavailable",
        "network_error": "provider_unavailable",
        "model_unavailable": "provider_unavailable",
        "local_concurrency_limit": "provider_unavailable",
        "invalid_ai_response": "invalid_response",
    }
    return mapping.get(str(category or "").strip(), "provider_unavailable")


def get_ai_provider_status():
    """
    Returns privacy-safe runtime AI availability and provider metadata without
    exposing credentials, project IDs, raw URLs, or model-specific branding terms.
    """
    configured = is_watsonx_configured()
    raw_url = (os.getenv("WATSONX_URL") or "").strip()
    is_custom_endpoint = False
    if raw_url:
        try:
            host = (urlsplit(raw_url).hostname or "").lower()
            if host and not host.endswith(".ml.cloud.ibm.com"):
                is_custom_endpoint = True
        except Exception:
            is_custom_endpoint = False

    if not configured:
        return {
            "configured": False,
            "availability_state": "ai_not_configured",
            "provider_label": "Not configured",
            "is_custom_endpoint": is_custom_endpoint,
            "message": (
                "AI features are currently unavailable because provider credentials are not configured. "
                "Local practice and deterministic planning remain available."
            ),
        }

    provider_label = (
        "configured custom AI endpoint"
        if is_custom_endpoint
        else "configured external AI provider"
    )
    return {
        "configured": True,
        "availability_state": "available",
        "provider_label": provider_label,
        "is_custom_endpoint": is_custom_endpoint,
        "message": (
            f"AI-powered features send submitted text to the {provider_label} for processing. "
            "Review generated suggestions carefully; availability depends on provider status."
        ),
    }


def _compute_model_fingerprint(api_key, project_id, url, model_id):
    """Non-reversible SHA-256 fingerprint for detecting runtime config changes safely."""
    raw = f"{(url or '').strip()}\x00{(model_id or '').strip()}\x00{(project_id or '').strip()}\x00{(api_key or '').strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _get_httpx_client(model):
    sdk_client = getattr(model, "_client", None)
    return getattr(sdk_client, "httpx_client", None)


def _is_httpx_client_closed(model):
    httpx_client = _get_httpx_client(model)
    # Use strict `is True` so unittest MagicMocks are not mistaken for closed clients.
    return httpx_client is not None and getattr(httpx_client, "is_closed", False) is True


def _close_httpx_client_quietly(model):
    if model is None:
        return
    httpx_client = _get_httpx_client(model)
    if httpx_client is None:
        return
    close_fn = getattr(httpx_client, "close", None)
    if callable(close_fn) and getattr(httpx_client, "is_closed", False) is not True:
        try:
            close_fn()
        except Exception:
            pass


def close_watsonx_model():
    """Safely closes the cached singleton's underlying HTTPX client and clears state."""
    global _model_instance, _model_fingerprint
    with _model_lock:
        old = _model_instance
        _model_instance = None
        _model_fingerprint = None
    _close_httpx_client_quietly(old)


def reset_watsonx_model():
    """Resets and closes the cached singleton client (primarily for isolated testing)."""
    close_watsonx_model()


atexit.register(close_watsonx_model)


def _parse_retry_after(headers):
    """Safely parses HTTP Retry-After header (delta-seconds or HTTP-date)."""
    if not headers:
        return None
    raw = None
    try:
        for k, v in headers.items():
            if str(k).lower() == "retry-after":
                raw = str(v).strip()
                break
    except Exception:
        return None
    if not raw:
        return None
    try:
        secs = float(raw)
        if secs >= 0:
            return round(secs, 2)
        return None
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(raw)
        if dt is not None:
            now_ts = time.time()
            delta = dt.timestamp() - now_ts
            return round(max(0.0, delta), 2)
    except Exception:
        return None
    return None


def _extract_ibm_error_details(exc):
    """
    Extracts structured HTTP/provider details from installed IBM Watsonx SDK
    exceptions (ApiRequestFailure wraps response in `exc.response`), httpx errors,
    or test doubles carrying `status_code` without scanning arbitrary strings for
    bare numeric HTTP codes.
    """
    status_code = None
    provider_code = None
    provider_message = ""
    retry_after = None
    trace_id = None

    response = getattr(exc, "response", None)
    if response is not None:
        raw_status = getattr(response, "status_code", None)
        if isinstance(raw_status, int) and not isinstance(raw_status, bool) and 100 <= raw_status <= 599:
            status_code = raw_status
        retry_after = _parse_retry_after(getattr(response, "headers", None))

        payload = None
        try:
            if hasattr(response, "json") and callable(response.json):
                payload = response.json()
        except Exception:
            payload = None
        if payload is None:
            raw_text = getattr(response, "text", None)
            if isinstance(raw_text, str) and raw_text.strip().startswith("{"):
                try:
                    payload = json.loads(raw_text)
                except Exception:
                    payload = None

        if isinstance(payload, dict):
            trace_id = _sanitize_token(payload.get("trace") or payload.get("trace_id"), 64)
            errors = payload.get("errors")
            if isinstance(errors, list) and errors and isinstance(errors[0], dict):
                provider_code = _sanitize_token(errors[0].get("code"), 64)
                if provider_code:
                    provider_code = provider_code.lower()
                raw_msg = errors[0].get("message")
                if isinstance(raw_msg, str):
                    provider_message = raw_msg
            elif isinstance(payload.get("code"), str):
                provider_code = _sanitize_token(payload.get("code"), 64)
                if provider_code:
                    provider_code = provider_code.lower()
                if isinstance(payload.get("message"), str):
                    provider_message = payload.get("message")

    if status_code is None:
        raw_sc = getattr(exc, "status_code", None)
        if isinstance(raw_sc, int) and not isinstance(raw_sc, bool) and 100 <= raw_sc <= 599:
            status_code = raw_sc

    if retry_after is None:
        retry_after = _parse_retry_after(getattr(exc, "headers", None))

    if not provider_message:
        exc_msg = str(exc) if exc is not None else ""
        # Use structured JSON segment if present in stringified WMLClientError body,
        # never scanning bare numeric substrings anywhere in trace/message text.
        if "body:" in exc_msg:
            body_part = exc_msg.split("body:", 1)[1].strip()
            if body_part.startswith("{"):
                try:
                    parsed = json.loads(body_part)
                    if isinstance(parsed, dict):
                        trace_id = trace_id or _sanitize_token(parsed.get("trace") or parsed.get("trace_id"), 64)
                        errs = parsed.get("errors")
                        if isinstance(errs, list) and errs and isinstance(errs[0], dict):
                            provider_code = provider_code or (_sanitize_token(errs[0].get("code"), 64) or "").lower() or None
                            if isinstance(errs[0].get("message"), str):
                                provider_message = errs[0].get("message")
                except Exception:
                    pass
        if not provider_message:
            provider_message = exc_msg

    return {
        "status_code": status_code,
        "provider_code": provider_code,
        "provider_message": provider_message,
        "retry_after": retry_after,
        "trace_id": trace_id,
    }


def _log_ai_event(
    level,
    *,
    operation,
    correlation_id,
    attempt,
    elapsed_ms,
    remaining_ms,
    retry_eligible,
    category,
    http_status=None,
    provider_code=None,
    retry_after=None,
    trace_id=None,
):
    """Emits privacy-safe structured diagnostics with zero prompts, tokens, or PII."""
    logging.log(
        level,
        "ai_call op=%s corr=%s attempt=%s status=%s provider_code=%s category=%s "
        "retryable=%s elapsed_ms=%d remaining_ms=%d retry_after=%s trace=%s",
        operation or "unknown",
        correlation_id or "-",
        attempt,
        http_status if http_status is not None else "-",
        provider_code or "-",
        category,
        retry_eligible,
        int(max(0, elapsed_ms)),
        int(max(0, remaining_ms)),
        retry_after if retry_after is not None else "-",
        trace_id or "-",
    )


def get_watsonx_model(deadline=None):
    """
    Initializes and authenticates the IBM watsonx.ai Model object within the
    remaining monotonic deadline budget. Uses a thread-safe double-checked
    singleton with bounded lock acquisition.

    Note: IBM SDK Credentials/ModelInference constructors may perform blocking
    IAM/metadata I/O internally without a cooperative cancellation hook.
    """
    global _model_instance, _model_fingerprint
    from config import Config

    api_key = os.getenv("WATSONX_API_KEY")
    project_id = os.getenv("WATSONX_PROJECT_ID")
    url = os.getenv("WATSONX_URL", "https://us-south.ml.cloud.ibm.com")
    model_id = Config.GRANITE_MODEL_ID
    desired_fp = _compute_model_fingerprint(api_key, project_id, url, model_id)

    cached = _model_instance
    if (
        cached is not None
        and _model_fingerprint == desired_fp
        and not _is_httpx_client_closed(cached)
    ):
        return cached

    if deadline is not None:
        lock_timeout = deadline - time.monotonic()
        if lock_timeout <= 0.1:
            raise TransientIBMError(
                "AI service is temporarily busy. Please try again shortly.",
                category="timeout",
                retryable=True,
                auto_retry=False,
            )
        acquired = _model_lock.acquire(timeout=lock_timeout)
        if not acquired:
            raise TransientIBMError(
                "AI service is temporarily busy. Please try again shortly.",
                category="local_concurrency_limit",
                retryable=True,
                auto_retry=False,
            )
    else:
        _model_lock.acquire()

    stale_to_close = None
    try:
        if (
            _model_instance is not None
            and _model_fingerprint == desired_fp
            and not _is_httpx_client_closed(_model_instance)
        ):
            return _model_instance

        if _model_instance is not None:
            stale_to_close = _model_instance
            _model_instance = None
            _model_fingerprint = None

        remaining = (deadline - time.monotonic()) if deadline is not None else float(DEFAULT_REQUEST_TIMEOUT)
        if deadline is not None and remaining <= 0.5:
            raise TransientIBMError(
                "The AI request timed out before initialization completed. Please try again shortly.",
                category="timeout",
                retryable=True,
                auto_retry=False,
            )

        if not (api_key and str(api_key).strip()) or not (project_id and str(project_id).strip()):
            raise PermanentIBMError(
                "AI service is not configured. Missing provider credentials.",
                category="ai_not_configured",
                retryable=False,
            )

        if model_id not in Config.ACTIVE_MODELS:
            logging.error(
                "ai_model_unavailable configured=%s active=%s",
                model_id,
                ",".join(Config.ACTIVE_MODELS),
            )
            raise PermanentIBMError(
                "The configured AI model is currently unavailable. Please contact the administrator.",
                category="model_unavailable",
                retryable=False,
            )

        credentials = Credentials(url=url, api_key=api_key)

        # Do not configure aggressive stop sequences ("}\n\n", "```\n") globally,
        # so multi-block JSON and plain-text Career Coach replies are never truncated.
        generate_params = {
            "max_tokens": 2000,
            "temperature": 0.0,
        }

        _model_instance = ModelInference(
            model_id=model_id,
            params=generate_params,
            credentials=credentials,
            project_id=project_id,
            max_retries=0,
            retry_status_codes=[],
        )
        # Configure fixed safe socket timeouts on the shared HTTPX client (SDK
        # defaults to 1800s). Never pin the shared timeout to the initializing
        # request's remaining deadline — otherwise one short-deadline cold start
        # permanently shortens timeouts for all later normal requests (F-06).
        # ModelInference.chat() accepts no per-call timeout kwarg, so individual
        # request deadlines are enforced by _invoke_chat_with_timeout() while
        # keeping the underlying socket timeout bounded at DEFAULT_REQUEST_TIMEOUT.
        httpx_client = _get_httpx_client(_model_instance)
        if httpx_client is not None and hasattr(httpx_client, "timeout"):
            httpx_client.timeout = httpx.Timeout(
                connect=min(CONNECT_TIMEOUT_SECONDS, float(DEFAULT_REQUEST_TIMEOUT)),
                read=float(DEFAULT_REQUEST_TIMEOUT),
                write=float(DEFAULT_REQUEST_TIMEOUT),
                pool=min(CONNECT_TIMEOUT_SECONDS, float(DEFAULT_REQUEST_TIMEOUT)),
            )
        _model_fingerprint = desired_fp
        return _model_instance
    finally:
        _model_lock.release()
        if stale_to_close is not None:
            _close_httpx_client_quietly(stale_to_close)


def _invoke_chat_with_timeout(model, messages, params=None, timeout_seconds=DEFAULT_REQUEST_TIMEOUT):
    """
    Executes model.chat() on a bounded worker pool with non-overlapping slot tracking.

    Limitation: timing out `future.result()` does NOT cancel an already-running
    synchronous HTTP call inside `_chat_executor`. The concurrency permit
    `_chat_slots` is intentionally released only in `_call()`'s `finally` block
    once the underlying call finishes or hits its httpx socket timeout.
    """
    if not _chat_slots.acquire(blocking=False):
        raise TransientIBMError(
            "AI service is temporarily busy. Please try again shortly.",
            category="local_concurrency_limit",
            retryable=True,
            auto_retry=False,
        )

    def _call():
        try:
            if params is not None:
                return model.chat(messages=messages, params=params)
            return model.chat(messages=messages)
        finally:
            _chat_slots.release()

    try:
        future = _chat_executor.submit(_call)
    except Exception:
        _chat_slots.release()
        raise

    try:
        return future.result(timeout=timeout_seconds)
    except FuturesTimeoutError as exc:
        raise TransientIBMError(
            "The AI service took too long to respond. Please try again.",
            category="timeout",
            retryable=True,
            auto_retry=True,
        ) from exc


def _classify_ibm_error(exc):
    """
    Classifies Watsonx exceptions using structured HTTP status codes, provider
    error codes, and exception types. Never scans arbitrary strings for bare
    numeric HTTP codes and never assumes `consumption_limit_reached` implies
    monthly quota exhaustion.
    """
    if isinstance(exc, IBMServiceError):
        return exc

    if isinstance(exc, (TimeoutError, FuturesTimeoutError, httpx.TimeoutException)):
        return TransientIBMError(
            "The AI service took too long to respond. Please try again.",
            category="timeout",
            retryable=True,
            auto_retry=True,
        )
    if isinstance(exc, (ConnectionError, httpx.ConnectError, httpx.NetworkError)):
        return TransientIBMError(
            "Unable to reach the AI service right now. Please try again shortly.",
            category="network_error",
            retryable=True,
            auto_retry=True,
        )

    details = _extract_ibm_error_details(exc)
    status_code = details["status_code"]
    provider_code = details["provider_code"]
    provider_msg_lower = (details["provider_message"] or "").lower()
    retry_after = details["retry_after"]
    trace_id = details["trace_id"]
    exc_name_lower = type(exc).__name__.lower()

    meta = dict(
        http_status=status_code,
        provider_code=provider_code,
        retry_after=retry_after,
        trace_id=trace_id,
    )

    # 401 Authentication failure
    if (
        status_code == 401
        or "invalidcredentials" in exc_name_lower
        or "bxnim0415" in provider_msg_lower
        or (provider_code in ("unauthorized", "authentication_error", "invalid_api_key"))
    ):
        return PermanentIBMError(
            "AI service authentication failed. Please contact the administrator.",
            category="auth_error",
            retryable=False,
            auto_retry=False,
            **meta,
        )

    # 403 Authorization / project permission failure
    if status_code == 403 or provider_code in ("forbidden", "not_authorized", "access_denied"):
        return PermanentIBMError(
            "AI service access was denied. Please contact the administrator.",
            category="authorization_error",
            retryable=False,
            auto_retry=False,
            **meta,
        )

    # 404 Model unavailable / withdrawn
    if (
        status_code == 404
        or provider_code in ("lifecycle_withdrawn", "model_not_supported", "model_not_found")
        or "lifecycle_withdrawn" in provider_msg_lower
        or "model_not_supported" in provider_msg_lower
    ):
        return PermanentIBMError(
            "The configured AI model is currently unavailable. Please contact the administrator.",
            category="model_unavailable",
            retryable=False,
            auto_retry=False,
            **meta,
        )

    # 429 — distinguish concurrency saturation vs explicit monthly quota vs rate limit vs unknown
    if status_code == 429:
        is_concurrent = (
            "concurrent request" in provider_msg_lower
            or "concurrent requests" in provider_msg_lower
            or (provider_code == "consumption_limit_reached" and "concurrent" in provider_msg_lower)
        )
        is_monthly_quota = (
            provider_code in ("monthly_quota_exceeded", "token_quota_exceeded", "monthly_limit_reached")
            or ("monthly" in provider_msg_lower and ("quota" in provider_msg_lower or "limit" in provider_msg_lower))
            or ("quota" in provider_msg_lower and "reset" in provider_msg_lower and "concurrent" not in provider_msg_lower)
        )
        is_rate_limit = (
            provider_code in ("rate_limit_exceeded", "too_many_requests")
            or "rate limit" in provider_msg_lower
            or "too many requests" in provider_msg_lower
            or "requests per second" in provider_msg_lower
        )

        if is_concurrent:
            return TransientIBMError(
                "AI service is temporarily busy. Please try again shortly.",
                category="concurrency_limit",
                retryable=True,
                auto_retry=False,  # Avoid immediate retry amplification during capacity saturation
                **meta,
            )
        if is_monthly_quota:
            return PermanentIBMError(
                "AI service usage quota has been exhausted for the current period.",
                category="monthly_quota_exhausted",
                retryable=False,
                auto_retry=False,
                **meta,
            )
        if is_rate_limit:
            return TransientIBMError(
                "AI service rate limit reached temporarily. Please wait a moment and try again.",
                category="rate_limit",
                retryable=True,
                auto_retry=True,
                **meta,
            )
        # Ambiguous HTTP 429 without sufficient structured evidence
        return TransientIBMError(
            "The AI service temporarily rejected this request due to a rate or usage limit. Please try again shortly.",
            category="rate_or_usage_limit_unknown",
            retryable=True,
            auto_retry=False,
            **meta,
        )

    # 5xx Provider temporarily unavailable
    if status_code in (500, 502, 503, 504):
        return TransientIBMError(
            "The AI service is temporarily unavailable. Please try again shortly.",
            category="provider_unavailable",
            retryable=True,
            auto_retry=True,
            **meta,
        )

    # Fallback: truthful generic error without guessing a cause
    return PermanentIBMError(
        "AI generation error: unable to process the request right now.",
        category="internal_or_unknown_error",
        retryable=False,
        auto_retry=False,
        **meta,
    )


def _call_granite_with_retry(
    model,
    system_prompt,
    user_prompt,
    params=None,
    timeout_seconds=DEFAULT_REQUEST_TIMEOUT,
    deadline=None,
    operation=None,
    correlation_id=None,
):
    """Calls Watsonx chat API with bounded per-attempt timeout, Retry-After, and shared deadline."""
    effective_deadline = deadline if deadline is not None else (time.monotonic() + TOTAL_AI_BUDGET_SECONDS)
    messages = [{"role": "system", "content": system_prompt}]
    if user_prompt:
        messages.append({"role": "user", "content": user_prompt})

    op = operation or getattr(_ai_context, "operation", None)
    corr = correlation_id or getattr(_ai_context, "correlation_id", None)
    last_exc = None

    for attempt in range(1, MAX_AI_ATTEMPTS + 1):
        attempt_start = time.monotonic()
        remaining = effective_deadline - attempt_start
        if remaining <= 0.5:
            err = TransientIBMError(
                "The AI service took too long to respond. Please try again.",
                category="timeout",
                retryable=True,
                auto_retry=False,
            )
            _log_ai_event(
                logging.WARNING,
                operation=op,
                correlation_id=corr,
                attempt=attempt,
                elapsed_ms=0,
                remaining_ms=remaining * 1000,
                retry_eligible=True,
                category=err.category,
            )
            raise err

        attempt_timeout = min(float(timeout_seconds), remaining)
        try:
            response = _invoke_chat_with_timeout(model, messages, params=params, timeout_seconds=attempt_timeout)
            elapsed_ms = (time.monotonic() - attempt_start) * 1000
            if isinstance(response, dict) and response.get("choices"):
                content = response["choices"][0].get("message", {}).get("content", "")
                extracted_text = str(content).strip()
                if extracted_text:
                    _log_ai_event(
                        logging.INFO,
                        operation=op,
                        correlation_id=corr,
                        attempt=attempt,
                        elapsed_ms=elapsed_ms,
                        remaining_ms=(effective_deadline - time.monotonic()) * 1000,
                        retry_eligible=False,
                        category="ok",
                        http_status=200,
                    )
                    _set_last_ai_meta({
                        "category": "ok",
                        "retryable": False,
                        "http_status": 200,
                        "attempts": attempt,
                        "elapsed_ms": int(elapsed_ms),
                    })
                    return extracted_text
            raise PermanentIBMError(
                "AI returned an empty or unexpected response format. Please try again.",
                category="invalid_ai_response",
                retryable=False,
                auto_retry=False,
            )
        except Exception as exc:
            elapsed_ms = (time.monotonic() - attempt_start) * 1000
            classified = _classify_ibm_error(exc)
            remaining_after = effective_deadline - time.monotonic()

            _log_ai_event(
                logging.WARNING if classified.retryable else logging.ERROR,
                operation=op,
                correlation_id=corr,
                attempt=attempt,
                elapsed_ms=elapsed_ms,
                remaining_ms=remaining_after * 1000,
                retry_eligible=classified.retryable,
                category=classified.category,
                http_status=classified.http_status,
                provider_code=classified.provider_code,
                retry_after=classified.retry_after,
                trace_id=classified.trace_id,
            )
            _set_last_ai_meta({
                "category": classified.category,
                "retryable": classified.retryable,
                "http_status": classified.http_status,
                "provider_code": classified.provider_code,
                "retry_after": classified.retry_after,
                "trace_id": classified.trace_id,
                "attempts": attempt,
                "elapsed_ms": int(elapsed_ms),
                "remaining_ms": int(max(0, remaining_after * 1000)),
            })

            if not classified.retryable or not classified.auto_retry:
                raise classified from exc

            last_exc = classified
            if attempt >= MAX_AI_ATTEMPTS or remaining_after < MIN_RETRY_REMAINING_SECONDS:
                raise classified from exc

            if classified.retry_after is not None:
                required_wait = float(classified.retry_after)
                if required_wait > max(0.0, remaining_after - MIN_RETRY_REMAINING_SECONDS):
                    raise classified from exc
                backoff = required_wait
            else:
                base_wait = 1.5 * attempt + random.uniform(0.0, _BACKOFF_JITTER_MAX_SECONDS)
                backoff = min(base_wait, max(0.0, remaining_after - MIN_RETRY_REMAINING_SECONDS))

            if backoff > 0:
                time.sleep(backoff)

    raise last_exc or TransientIBMError(
        "The AI service could not complete this request right now. Please try again.",
        category="provider_unavailable",
        retryable=True,
    )


def generate_ai_response(
    system_prompt,
    user_prompt=None,
    params=None,
    timeout_seconds=DEFAULT_REQUEST_TIMEOUT,
    deadline=None,
):
    """
    Sends the prompt to IBM Watsonx via the chat-completion endpoint within a bounded deadline.
    Returns a tuple: (response_text, error_message) and populates thread-local diagnostic meta.
    """
    effective_deadline = deadline if deadline is not None else (time.monotonic() + TOTAL_AI_BUDGET_SECONDS)
    start_ts = time.monotonic()
    op = getattr(_ai_context, "operation", None)
    corr = getattr(_ai_context, "correlation_id", None)
    _set_last_ai_meta({})
    try:
        model = get_watsonx_model(deadline=effective_deadline)
        response_text = _call_granite_with_retry(
            model,
            system_prompt,
            user_prompt,
            params=params,
            timeout_seconds=timeout_seconds,
            deadline=effective_deadline,
            operation=op,
            correlation_id=corr,
        )
        return response_text, None
    except IBMServiceError as e:
        if not get_last_ai_error_meta():
            elapsed_ms = (time.monotonic() - start_ts) * 1000
            remaining_ms = (effective_deadline - time.monotonic()) * 1000
            _log_ai_event(
                logging.WARNING if e.retryable else logging.ERROR,
                operation=op,
                correlation_id=corr,
                attempt=0,
                elapsed_ms=elapsed_ms,
                remaining_ms=remaining_ms,
                retry_eligible=e.retryable,
                category=e.category,
                http_status=e.http_status,
                provider_code=e.provider_code,
                retry_after=e.retry_after,
                trace_id=e.trace_id,
            )
            _set_last_ai_meta({
                "category": e.category,
                "retryable": e.retryable,
                "http_status": e.http_status,
                "provider_code": e.provider_code,
                "retry_after": e.retry_after,
                "trace_id": e.trace_id,
                "attempts": 0,
                "elapsed_ms": int(elapsed_ms),
                "remaining_ms": int(max(0, remaining_ms)),
            })
        return None, str(e) or "The AI service could not complete this request right now. Please try again."
    except Exception as e:
        classified = _classify_ibm_error(e)
        elapsed_ms = (time.monotonic() - start_ts) * 1000
        remaining_ms = (effective_deadline - time.monotonic()) * 1000
        _log_ai_event(
            logging.WARNING if classified.retryable else logging.ERROR,
            operation=op,
            correlation_id=corr,
            attempt=0,
            elapsed_ms=elapsed_ms,
            remaining_ms=remaining_ms,
            retry_eligible=classified.retryable,
            category=classified.category,
            http_status=classified.http_status,
            provider_code=classified.provider_code,
            retry_after=classified.retry_after,
            trace_id=classified.trace_id,
        )
        _set_last_ai_meta({
            "category": classified.category,
            "retryable": classified.retryable,
            "http_status": classified.http_status,
            "provider_code": classified.provider_code,
            "retry_after": classified.retry_after,
            "trace_id": classified.trace_id,
            "attempts": 0,
            "elapsed_ms": int(elapsed_ms),
            "remaining_ms": int(max(0, remaining_ms)),
        })
        return None, str(classified)