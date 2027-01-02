# AceInterview AI — Operational Runbook

This runbook covers production startup requirements, health/readiness probes, privacy-preserving runtime constraints, failure triage, and rollback steps for AceInterview AI. All commands reference only verified repository paths and standard Flask/Gunicorn/Docker controls.

---

## 1. Environment Variables

| Variable | Classification | Default | Notes |
| --- | --- | --- | --- |
| `FLASK_ENV` | **Required (prod)** | unset (dev defaults) | Set to `production` to enforce strict startup checks and `Secure` cookies. |
| `FLASK_DEBUG` | **Required `0` (prod)** | `0` | Setting truthy with `FLASK_ENV=production` raises `ValueError` at startup. |
| `SECRET_KEY` | **Required (prod)** | ephemeral random in dev | Must be non-placeholder and `>= 16` chars in production. Rotating it invalidates all active sessions and CSRF tokens immediately. |
| `WATSONX_API_KEY` | Optional (AI features) | unset | Without AI credentials, local coding practice, planner, and report export remain operational (`ai_configured: false` on `/ready`). |
| `WATSONX_PROJECT_ID` | Optional (AI features) | unset | Required alongside `WATSONX_API_KEY` for Watsonx inference. |
| `WATSONX_URL` | Optional | `https://us-south.ml.cloud.ibm.com` | Watsonx service endpoint. |
| `GRANITE_MODEL_ID` | Optional | `meta-llama/llama-3-3-70b-instruct` | Must be in `Config.VALID_MODELS`; live inference also checks `Config.ACTIVE_MODELS`. |
| `TRUST_PROXY_COUNT` | Optional | `0` (`0..3`) | Set to `1` only behind a single trusted reverse proxy (e.g., Render) so `ProxyFix` resolves real client IP and HTTPS scheme safely. |
| `RATELIMIT_STORAGE_URI` | Optional | `memory://` | Allowed schemes: `memory`, `redis`, `rediss`, `memcached`, `mongodb`, `mongodb+srv`. `memory://` requires `--workers 1`. |
| `SESSION_COOKIE_SECURE` | Optional | `True` in prod, `False` in dev | Set `0` only for isolated local plain-HTTP Docker testing. |
| `ENABLE_HSTS` | Optional | `False` | Emit `Strict-Transport-Security: max-age=31536000` **only** when `FLASK_ENV=production`, `ENABLE_HSTS=1`, and verified HTTPS (`request.is_secure`) is active. Never enable prematurely without domain-wide HTTPS verification. |
| `CODE_RUNNER_ORIGIN` | Optional | `""` (disabled) | Bare HTTPS origin of the separately deployed `browser_runner/` static site (no path, query, wildcard, or same origin as Flask). Empty disables browser-local execution cleanly while keeping AI static review available. |
| `MAX_CONTENT_LENGTH_BYTES` | Optional | `8388608` (8 MiB) | Bounded `1 MiB..16 MiB`. |
| `PDF_MAX_FILE_SIZE_BYTES` | Optional | `5242880` (5 MiB) | Bounded `1 KiB..10 MiB`, must be `<= MAX_CONTENT_LENGTH_BYTES`. |
| `PDF_MAX_UPLOAD_PAGES` | Optional | `20` | Bounded `1..100`. |
| `PDF_MAX_PAGE_EXTRACTED_CHARS` | Optional | `20000` | Bounded `500..100000`. |
| `PDF_MAX_TOTAL_EXTRACTED_CHARS` | Optional | `100000` | Bounded `2000..500000`. |
| `MAX_CONCURRENT_ANALYSIS_JOBS` | Optional | `2` | Bounded `1..8` (per single-worker process). |
| `MAX_QUEUED_ANALYSIS_JOBS` | Optional | `4` | Bounded `0..32` (per single-worker process). |
| `PORT` | Optional | `5000` | Gunicorn bind port. |

> Never commit `.env` files, paste secrets into logs, or pass credentials in CLI flags visible in process lists when platform secret injection is available.

---

## 2. Supported Runtime Architecture

- **Start command (`Procfile` / `Dockerfile`):**
  ```bash
  gunicorn --workers 1 --worker-class gthread --threads 8 --timeout 180 --graceful-timeout 30 --keep-alive 5 --bind 0.0.0.0:${PORT:-5000} "app:create_app()"
  ```
- **Single-worker constraint (`--workers 1`):** Filesystem session locks, in-process resume-analysis job admission (`MAX_CONCURRENT_ANALYSIS_JOBS` / `MAX_QUEUED_ANALYSIS_JOBS`), PDF validation semaphore (`BoundedSemaphore(2)`), and default `memory://` rate limits are **single-process**. Do NOT scale Gunicorn workers above `1` without migrating sessions, rate-limit storage, and job coordination to shared backends.
- **Ephemeral filesystem retention:**
  - Server-side session files (`flask_session/`) have an **absolute 24-hour lifetime** from session creation or reset (activity does not extend this deadline).
  - Uploaded temporary resumes (`uploads/resumes/`) and stale job files (`uploads/jobs/`) are swept on startup and by periodic cleanup sweeps approximately every **60 seconds** while the application is running. Files become eligible for cleanup after **15 minutes**, but actual deletion can be delayed and deletion at exactly 15 minutes is not guaranteed.
  - Restarting or redeploying on an ephemeral filesystem discards all active temporary sessions, in-flight resume-analysis jobs, and rate-limit counters. This matches the product model (*one opportunity = one temporary session*), but operators should expect active users to start fresh after a restart.
- **Graceful shutdown:** Gunicorn sends `SIGTERM` with `--graceful-timeout 30`; `agents/clients/granite_client.py` registers `atexit.register(close_watsonx_model)` to close the shared HTTP client on exit.
- **Separate-origin browser runner prerequisite:** Never serve `browser_runner/` from Flask `static/`. Before deploying `browser_runner/` to Cloudflare Pages (or equivalent header-capable static host), generate and verify `_headers` for the exact HTTPS Flask origin:
  ```bash
  ACE_APP_ORIGIN=https://<verified-flask-origin> node browser_runner/build_headers.mjs
  node browser_runner/build_headers.mjs --check --require-origin
  ```
  The checked-in `browser_runner/_headers` intentionally fails closed with `frame-ancestors 'none'`.

---

## 3. Health vs. Readiness Probes

| Endpoint | Purpose | Checks Performed | Response |
| --- | --- | --- | --- |
| `GET /health` | Liveness probe (used by Docker `HEALTHCHECK` & platform health checks) | Process responsiveness only; zero AI calls, zero session access, rate-limit exempt | `200` `{"status": "ok"}` |
| `GET /ready` | Readiness probe | Verifies `SESSION_FILE_DIR` and `UPLOAD_FOLDER` exist and accept temporary file creation/deletion; reports boolean `ai_configured` without calling AI, exposing paths, leaking secrets, or creating session cookies; rate-limit exempt | `200` `{"status": "ready", "ai_configured": true\|false, "checks": {"session_dir": "ok", "upload_dir": "ok"}}` or `503` with `"status": "not_ready"` and `"unavailable"` on failing directory checks |

---

## 4. Detecting an Unhealthy Runtime

1. **Startup failure (crash loop):** Check startup stderr for `ValueError` from `Config.validate_for_runtime()` (weak/missing `SECRET_KEY`, `FLASK_DEBUG=1` in prod, invalid `TRUST_PROXY_COUNT`, invalid `CODE_RUNNER_ORIGIN`, invalid `RATELIMIT_STORAGE_URI`, or `PDF_MAX_FILE_SIZE_BYTES > MAX_CONTENT_LENGTH_BYTES`) or `RuntimeError` from rate-limiter storage initialization.
2. **Failed readiness (`GET /ready` returns `503`):**
   - Verify container user (`myuser`) owns and can write to `/app/uploads` and `/app/flask_session` (mode `700`), while application code remains read-only.
   - Check disk space / read-only filesystem mount state.
3. **AI failures with `/ready` returning `200`:**
   - Check `ai_configured` in `/ready`.
   - Inspect structured logs (`ai_event`, `ai_model_unavailable`, `resume_analysis_unexpected_error`) for `category`, `http_status`, and `retry_after` (logs intentionally omit prompts, resumes, answers, API keys, and tokens).
   - Confirm `GRANITE_MODEL_ID` is in `Config.ACTIVE_MODELS` (`meta-llama/llama-3-3-70b-instruct` or `mistralai/mistral-small-3-1-24b-instruct-2503`).
4. **Browser runner failing to load:**
   - Verify `CODE_RUNNER_ORIGIN` is set to the exact HTTPS bare origin of the runner deployment.
   - Confirm runner headers serve `frame-ancestors <verified-flask-origin>` (not `'none'`).
   - Emergency mitigation: unset `CODE_RUNNER_ORIGIN` and restart Flask to disable the embedded runner cleanly while keeping AI static review and all other modules online.

---

## 5. Rollback & Recovery Procedure

1. **Halt bad rollout / trigger rollback:**
   - On Render (native Python service) or container host, redeploy the previous verified Git commit SHA / immutable image tag. (Keep platform auto-deploy disabled during manual verification gates.)
   - Confirm no unverified changes to `SECRET_KEY`, `TRUST_PROXY_COUNT`, or `CODE_RUNNER_ORIGIN` were bundled with the rollback.
2. **What is lost on restart/redeploy:**
   - Active temporary sessions (`flask_session/`), pending/completed temp resumes (`uploads/`), in-flight background resume jobs, and in-memory rate-limit counters.
   - Browser-local practice drafts/history stored in a visitor's own `localStorage` remain on the visitor's device and are unaffected.
3. **If `SECRET_KEY` exposure is suspected:**
   - Rotate `SECRET_KEY` immediately in the hosting secret store and restart the service. All prior session cookies and CSRF tokens are invalidated immediately.
   - Rotate `WATSONX_API_KEY` at the IBM Cloud IAM console if provider credentials may have been exposed.
4. **Post-recovery verification checklist:**
   - `GET /health` returns HTTP `200` with `{"status": "ok"}`.
   - `GET /ready` returns HTTP `200` with `session_dir: "ok"`, `upload_dir: "ok"`, and expected `ai_configured` boolean.
   - Response headers include `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `Content-Security-Policy`, `Cache-Control: no-store` on dynamic responses, and **no** `X-XSS-Protection`.
   - If `ENABLE_HSTS=1`, verify `Strict-Transport-Security` is emitted only over HTTPS.
   - Verify `GET /`, `GET /upload`, `GET /coding`, `GET /roadmap`, and `GET /report` return HTTP `200`.
   - Run automated CI/local check suite (`python tools/verify_third_party_manifest.py`, `node browser_runner/build_headers.mjs --check`, `pytest -q`) before re-enabling traffic.
   - Note: OpenJDK GPLv2+CE binary provenance for `browser_runner/assets/teavm/compiler.wasm` remains an open release gate requiring source-commit rebuild and qualified legal review prior to public/commercial redistribution (see `browser_runner/THIRD_PARTY_NOTICES.md`).
