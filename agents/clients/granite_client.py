from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
import logging
import os
import threading
import time
import httpx
from ibm_watsonx_ai.foundation_models import ModelInference
from ibm_watsonx_ai.credentials import Credentials

_model_instance = None
_model_lock = threading.Lock()
DEFAULT_REQUEST_TIMEOUT = 25
TOTAL_AI_BUDGET_SECONDS = 55.0
MIN_RETRY_REMAINING_SECONDS = 4.0
MAX_AI_ATTEMPTS = 2
_CHAT_MAX_WORKERS = 4
_chat_executor = ThreadPoolExecutor(max_workers=_CHAT_MAX_WORKERS, thread_name_prefix="watsonx-chat")
_chat_slots = threading.BoundedSemaphore(_CHAT_MAX_WORKERS)


class TransientIBMError(Exception):
    pass


class PermanentIBMError(Exception):
    pass


def reset_watsonx_model():
    """Resets the cached singleton client (primarily for isolated testing)."""
    global _model_instance
    with _model_lock:
        _model_instance = None


def get_watsonx_model():
    """
    Initializes and authenticates the IBM watsonx.ai Model object.
    Pulls credentials securely from environment variables.
    Reuses the client instance across requests (thread-safe double-checked Singleton).
    """
    global _model_instance
    if _model_instance is not None:
        return _model_instance

    with _model_lock:
        if _model_instance is not None:
            return _model_instance

        api_key = os.getenv("WATSONX_API_KEY")
        project_id = os.getenv("WATSONX_PROJECT_ID")
        url = os.getenv("WATSONX_URL", "https://us-south.ml.cloud.ibm.com")

        from config import Config
        model_id = Config.GRANITE_MODEL_ID

        if not api_key or not project_id:
            raise ValueError("IBM Watsonx credentials (API KEY or PROJECT ID) are missing.")

        if model_id not in Config.ACTIVE_MODELS:
            active_list = ", ".join(Config.ACTIVE_MODELS)
            raise PermanentIBMError(
                f"Configured model '{model_id}' is retired or unavailable on IBM Watsonx.ai us-south. "
                f"Set GRANITE_MODEL_ID to an active model: {active_list}."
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
        )
        # Bound underlying HTTP client socket timeouts (SDK defaults to 1800s)
        sdk_client = getattr(_model_instance, "_client", None)
        httpx_client = getattr(sdk_client, "httpx_client", None)
        if httpx_client is not None and hasattr(httpx_client, "timeout"):
            httpx_client.timeout = httpx.Timeout(
                connect=10.0,
                read=float(DEFAULT_REQUEST_TIMEOUT),
                write=10.0,
                pool=10.0,
            )
        return _model_instance


def _invoke_chat_with_timeout(model, messages, params=None, timeout_seconds=DEFAULT_REQUEST_TIMEOUT):
    """Executes model.chat() on a bounded worker pool with non-overlapping slot tracking."""
    if not _chat_slots.acquire(blocking=False):
        raise TransientIBMError("AI service is busy; please wait a moment and try again.")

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
        raise TransientIBMError("IBM Watsonx request timed out.") from exc


def _classify_ibm_error(exc):
    """Classifies Watsonx exceptions into accurate, credential-safe error categories."""
    if isinstance(exc, TransientIBMError):
        return exc
    if isinstance(exc, PermanentIBMError):
        return exc
    if isinstance(exc, TimeoutError):
        return TransientIBMError("IBM Watsonx request timed out. Please retry.")
    if isinstance(exc, ConnectionError):
        return TransientIBMError("Unable to reach IBM Watsonx right now. Please retry.")

    status_code = getattr(exc, "status_code", None)
    error_msg = str(exc)
    lower = error_msg.lower()
    if (
        status_code in (401, 403)
        or "invalidcredentials" in type(exc).__name__.lower()
        or "bxnim0415" in lower
        or "api key" in lower and ("not found" in lower or "invalid" in lower)
        or any(tok in error_msg for tok in ("401", "403"))
        or "unauthorized" in lower
        or "forbidden" in lower
    ):
        logging.error("IBM Watsonx auth/permission failure (type=%s, status=%s)", type(exc).__name__, status_code)
        return PermanentIBMError("IBM Watsonx authentication failed: verify API key and project permissions.")
    if (
        status_code == 404
        or "lifecycle_withdrawn" in lower
        or "model_not_supported" in lower
        or "model not supported" in lower
        or ("not found" in lower and "model" in lower)
    ):
        logging.error("IBM Watsonx model unavailable (type=%s, status=%s)", type(exc).__name__, status_code)
        return PermanentIBMError("Configured IBM Watsonx model is unavailable or withdrawn in this region.")
    if status_code == 429 or "429" in error_msg or "rate limit" in lower or "quota" in lower:
        logging.warning("IBM Watsonx rate limit/quota hit (type=%s, status=%s)", type(exc).__name__, status_code)
        return TransientIBMError("IBM Watsonx rate limit or quota reached. Please wait a moment and try again.")
    if "timeout" in lower or "timed out" in lower:
        logging.warning("IBM Watsonx timeout (type=%s, status=%s)", type(exc).__name__, status_code)
        return TransientIBMError("IBM Watsonx request timed out. Please try again.")
    if status_code in (500, 502, 503, 504) or any(tok in error_msg for tok in ("500", "502", "503", "504")) or "temporarily unavailable" in lower:
        logging.warning("IBM Watsonx server error (type=%s, status=%s)", type(exc).__name__, status_code)
        return TransientIBMError("IBM Watsonx service is temporarily unavailable. Please try again.")
    logging.error("Permanent IBM Watsonx error (type=%s, status=%s): %s", type(exc).__name__, status_code, error_msg[:240])
    return PermanentIBMError("AI generation error: unable to process the request right now.")


def _call_granite_with_retry(
    model,
    system_prompt,
    user_prompt,
    params=None,
    timeout_seconds=DEFAULT_REQUEST_TIMEOUT,
    deadline=None,
):
    """Calls Watsonx chat API with bounded per-attempt timeout and total deadline."""
    effective_deadline = deadline if deadline is not None else (time.monotonic() + TOTAL_AI_BUDGET_SECONDS)
    messages = [{"role": "system", "content": system_prompt}]
    if user_prompt:
        messages.append({"role": "user", "content": user_prompt})

    last_exc = None
    for attempt in range(1, MAX_AI_ATTEMPTS + 1):
        remaining = effective_deadline - time.monotonic()
        if remaining <= 0.5:
            raise TransientIBMError("IBM Watsonx request timed out within the allowed time budget. Please try again.")
        attempt_timeout = min(float(timeout_seconds), remaining)
        try:
            logging.debug(
                "Calling Watsonx chat API (model=%s, attempt=%d, timeout=%.1fs)",
                getattr(model, "model_id", "unknown"),
                attempt,
                attempt_timeout,
            )
            response = _invoke_chat_with_timeout(model, messages, params=params, timeout_seconds=attempt_timeout)
            if isinstance(response, dict) and response.get("choices"):
                content = response["choices"][0].get("message", {}).get("content", "")
                extracted_text = str(content).strip()
                if extracted_text:
                    return extracted_text
            raise PermanentIBMError("Unexpected empty response format from IBM Watsonx.")
        except Exception as exc:
            classified = _classify_ibm_error(exc)
            if not isinstance(classified, TransientIBMError):
                raise classified from exc
            last_exc = classified
            remaining_after = effective_deadline - time.monotonic()
            if attempt >= MAX_AI_ATTEMPTS or remaining_after < MIN_RETRY_REMAINING_SECONDS:
                raise classified from exc
            backoff = min(1.5 * attempt, max(0.0, remaining_after - MIN_RETRY_REMAINING_SECONDS))
            if backoff > 0:
                time.sleep(backoff)

    raise last_exc or TransientIBMError("IBM Watsonx request failed temporarily. Please try again.")


def generate_ai_response(
    system_prompt,
    user_prompt=None,
    params=None,
    timeout_seconds=DEFAULT_REQUEST_TIMEOUT,
    deadline=None,
):
    """
    Sends the prompt to IBM Watsonx via the chat-completion endpoint within a bounded deadline.
    Returns a tuple: (response_text, error_message)
    """
    effective_deadline = deadline if deadline is not None else (time.monotonic() + TOTAL_AI_BUDGET_SECONDS)
    try:
        model = get_watsonx_model()
        response_text = _call_granite_with_retry(
            model,
            system_prompt,
            user_prompt,
            params=params,
            timeout_seconds=timeout_seconds,
            deadline=effective_deadline,
        )
        return response_text, None
    except TransientIBMError as e:
        return None, str(e) or "IBM Watsonx request failed temporarily. Please try again."
    except PermanentIBMError as e:
        return None, str(e)
    except Exception as e:
        classified = _classify_ibm_error(e)
        return None, str(classified)