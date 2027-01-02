# AceInterview AI

**Privacy-first, anonymous interview preparation studio built with Python, Flask, browser-local code execution, and optional AI evaluation.**

AceInterview AI helps candidates prepare for one target opportunity per temporary session—no registration, no permanent student profile, and no long-term preparation history. Core tools (curated DSA coding practice in four languages, deterministic study planning, career tracks, and consolidated report export) work without AI credentials; optional AI-backed stages add resume extraction, role-tailored mock interviews, static code review, 90-day roadmaps, and a Career Coach when configured.

[![CI/CD](https://github.com/Aman-Singh-07/AceInterview-AI/actions/workflows/ci.yml/badge.svg)](https://github.com/Aman-Singh-07/AceInterview-AI/actions/workflows/ci.yml)
![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![Flask 3.1](https://img.shields.io/badge/Flask-3.1-000000?logo=flask&logoColor=white)
![Bootstrap 5.3](https://img.shields.io/badge/Bootstrap-5.3-7952B3?logo=bootstrap&logoColor=white)
![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)

---

## Live Demo & Branch Status

- **Existing Hosted URL:** [https://aceinterview-ai-26i2.onrender.com/](https://aceinterview-ai-26i2.onrender.com/)

> **Release Status:** The hosted Render deployment at the existing URL above reflects an earlier `main` revision and has **not** yet been updated to this branch. The consolidated features documented here (unified `/roadmap` Preparation Workspace, unified `/report` with offline HTML download, dual-theme design system, temporary session lifecycle, verified 12-problem DSA bank, browser-local four-language execution, and third-party licensing notices) reside on `fix/production-regression` pending review and release approval.

---

## Product Principles & Anonymous Session Model

**One opportunity = One temporary preparation session.**

- **No mandatory accounts:** Temporary anonymous preparation sessions only; no permanent student profile, login, or cross-opportunity history.
- **Session & upload retention:** Server-side resume, assessment, fact-review, and planner data stay scoped to your temporary Flask session (with an **absolute 24-hour lifetime** from session creation or reset; activity does not extend this deadline). Uploaded PDFs are validated (`<= 5 MB`, `%PDF-` signature, parseable structure) and bound to per-session owner tokens. Files become eligible for cleanup after **15 minutes**; periodic cleanup sweeps run approximately every **60 seconds** while the application is running, though actual deletion can be delayed and deletion at exactly 15 minutes is not guaranteed.
- **Start Fresh:** Clicking **Start Fresh** calls `POST /api/session/clear`, deletes the server session and opportunity data, and clears only this app's four opportunity browser-storage keys (`ace_practice_drafts_v1`, `ace_practice_tests_v1`, `ace_practice_history_v1`, `ace_local_practice_last_run_v1`).
- **Appearance preference (`ace_theme_preference_v1`)** is intentionally independent of preparation data and survives Start Fresh and session deletion.
- **External AI processing & browser execution:** Browser-local `Run Code` / `Run Tests` executes inside the isolated `browser_runner/` origin without sending candidate code to a compiler server. When **AI features are enabled and invoked** (resume analysis, mock interviews, AI code review, roadmap generation, Career Coach), extracted/submitted prompts and code are sent to the configured external AI provider (**IBM watsonx.ai**) with basic contact-info redaction; full anonymization and provider-side deletion/retention guarantees are not claimed.

---

## Navigation & Non-Blocking Workflow

Every tool can be opened independently—users are never forced through every stage before practicing coding, planning study tasks, or viewing a partial report.

| Primary Navigation | Route | Purpose |
|:---|:---|:---|
| **Home** (brand link) | `/` | Product overview and quick entry points |
| **Resume** | `/upload` | Upload and analyze a PDF resume (`<= 5 MB`) for an opportunity |
| **Dashboard** | `/dashboard` | Deterministic resume match, evidence disclosures, and fact review/corrections |
| **Prepare** | `/roadmap` | Unified workspace: AI 90-day plan + Career Coach, local DSA curriculum, editable 5-track career planner, weekly schedule, and tasks |
| **Interview** | `/interview` | Role-only or resume-grounded HR, Technical, or Mixed mock interview with presets, follow-ups, and Study Next topics |
| **Coding** | `/coding` | Curated 12-problem DSA bank with browser-local JavaScript, Python, C++, and Java execution, custom tests, hints, and optional AI static review (`/coding/result`) |
| **Report** | `/report` | Consolidated evidence-based evaluation report (Sections A–I, provenance matrix, print view, and direct offline HTML download) |

**Legacy Route Compatibility:** `/planner` redirects (`302`) to `/roadmap#study-planner` (preserving allowlisted `?tab=...` parameters), and `/progress-report` redirects (`302`) to `/report`. Existing `/api/planner/*` and `/api/progress-report` JSON endpoints remain intact.

---

## Core Modules

### 1. Resume Intelligence & Fact Review (`/upload`, `/dashboard`)
- Validates PDF uploads and runs asynchronous background analysis with retry recovery.
- Deterministic Python rubric scoring over AI-extracted, source-line-verified claims (never blindly trusting LLM-generated scores).
- Phase 9C-C **fact review and corrections** let users edit, add, or exclude extracted facts within the session; edits are labeled `Edited by you` / `Not independently verified` and never recalculate the deterministic ATS score.

### 2. Mock Interviews (`/interview`)
- Supports both **resume-grounded** mode and **role-only** mode (with no fabricated resume context).
- Quick, Standard, and Comprehensive presets across **HR**, **Technical**, and **Mixed** interviews.
- Rubric-weighted evaluation calculated deterministically by Python from AI dimension ratings, plus bounded follow-up questions and per-question **Study next** recommendations (marking deterministic fallbacks explicitly).

### 3. Coding Practice & Local Four-Language Execution (`/coding`, `/coding/result`)
- Curated **12-problem** original DSA problem bank (`4 Easy`, `5 Medium`, `3 Hard`) with public tests, hints, and complexity notes (zero paid execution APIs).
- Optional separate-origin browser runner (`CODE_RUNNER_ORIGIN`) executes JavaScript (Web Worker), Python (Pyodide), C++ (Clang-WASM), and Java (TeaVM-Javac + AceCompat) locally in the browser; local practice results are labeled **Browser-local practice — untrusted** and never alter server-side scores.
- Optional AI static code review evaluates submitted source code text across five bounded axes (`Logic 40`, `Syntax 20`, `Readability 15`, `Complexity 15`, `Edge Cases 10`) **without executing code against hidden tests**. Server-verified sandboxed DSA grading is explicitly labeled unavailable.

### 4. Unified Preparation Workspace (`/roadmap`)
- Combines the optional **AI 90-Day Roadmap & AI Career Coach** with the zero-cost **DSA Curriculum**, editable **5-Track Career Planner**, **Study Schedule**, and **Preparation Tasks**.
- Planning, track customization, scheduling, and self-reported task tracking work completely without AI credentials (`ai_not_configured` notice shown transparently).
- Regenerating the AI roadmap preserves all existing `planner_state` tasks, custom skills, and weekly settings.

### 5. Consolidated Report & Direct Download (`/report`, `/report/download`)
- Single evidence-based report covering Sections **A–I** plus an **Evidence Provenance Matrix & Freshness** table.
- Supports partial and skipped stages honestly—missing assessments are labeled `Skipped / Unassessed` (never scored as `0%`), and no arbitrary composite readiness score is fabricated.
- Splits answered interview feedback cleanly into **HR** and **Technical** sections while omitting raw interview transcripts, source code, uploaded filenames, and contact info.
- `GET /report/download` streams a self-contained offline HTML report (`aceinterview-report.html`) generated in memory with embedded print CSS, zero `<script>` tags, zero external URLs, zero temp files on disk, `Cache-Control: no-store`, and `X-Content-Type-Options: nosniff`.
- On-screen `/report` supports both Light and Dark themes; printing and the downloaded standalone HTML file use a high-readability print-friendly Light layout regardless of the active screen theme.

---

## Appearance & Dual-Theme Design System

AceInterview AI uses a centralized **Calm Professional Blue + Neutral Slate** semantic design-token system (`static/css/main.css`) supporting three equal-quality appearance choices in the shared navbar:

- **Light** — soft off-white canvas (`#F7F8FA`), white cards (`#FFFFFF`), slate text (`#172033` / `#4B596D`), calm blue actions (`#3157D5`).
- **Dark** — deep navy/slate canvas (`#0D1321`), elevated surfaces (`#151E2E` / `#1D2A40`), crisp text (`#EEF2F8` / `#B1BDD0`), accessible blue actions (`#6E8FFF` with `#0D1321` text; `#A6B9FF` links).
- **System** *(default)* — follows `prefers-color-scheme`, updating dynamically when OS preferences change, and falls back safely to **Light** if preference detection is unavailable.

**Implementation details:**
- Early synchronous CSP-safe initializer (`static/js/theme_init.js`) resolves and applies `data-bs-theme` before first paint to prevent Light/Dark flashing.
- Stores only `'light' | 'dark' | 'system'` in `localStorage['ace_theme_preference_v1']`; fails safely when storage is disabled or corrupted and never creates a server-side preference record.
- No global CSS inversion filters; respects `prefers-reduced-motion`; semantic token pairs are verified against WCAG 2.2 AA contrast thresholds via an automated validator (manual assistive-technology testing and broader cross-browser release gates remain pending).

---

## Local Setup (Windows / WSL / Linux)

```bash
# 1. Clone the repository
git clone https://github.com/Aman-Singh-07/AceInterview-AI.git
cd AceInterview-AI

# 2. Create and activate a virtual environment
python3 -m venv venv
source venv/bin/activate          # Linux / WSL / macOS
# venv\Scripts\Activate.ps1       # Windows PowerShell

# 3. Install dependencies (use requirements-dev.txt for local pytest tooling)
pip install -r requirements-dev.txt

# 4. Copy the environment template and configure locally
cp .env.example .env
# Generate a strong SECRET_KEY:
python3 -c "import secrets; print(secrets.token_hex(32))"

# 5. Start the development server
python app.py
```

Open `http://127.0.0.1:5000`. Leave `FLASK_ENV=development` on local plain HTTP so session cookies do not require HTTPS.

### Environment Variables

| Variable | Required in Prod | Default / Example | Purpose |
|:---|:---:|:---|:---|
| `WATSONX_API_KEY` | Yes (for AI features) | `your_ibm_api_key_here` | IBM Cloud Watsonx.ai API key |
| `WATSONX_PROJECT_ID` | Yes (for AI features) | `your_project_id_here` | IBM Watsonx.ai project ID |
| `WATSONX_URL` | No | `https://us-south.ml.cloud.ibm.com` | Watsonx service region URL |
| `GRANITE_MODEL_ID` | No | `meta-llama/llama-3-3-70b-instruct` | Allowlisted model (`config.py: VALID_MODELS`) |
| `CODE_RUNNER_ORIGIN` | No | `""` (disabled) | Optional isolated origin hosting `browser_runner/` |
| `SECRET_KEY` | Yes (`>= 16` chars) | `<random-64-hex-chars>` | Signs Flask session cookies & CSRF tokens |
| `FLASK_ENV` | Yes (`production`) | `development` | Enables strict production validation & `Secure` cookies |
| `FLASK_DEBUG` | Yes (`0`) | `0` | Disallowed when `FLASK_ENV=production` |
| `SESSION_COOKIE_SECURE` | No | `True` in prod / `False` in dev | Set `0` only for local plain-HTTP Docker runs |
| `TRUST_PROXY_COUNT` | No | `0` | Reverse-proxy hop count for `ProxyFix` |
| `RATELIMIT_STORAGE_URI` | No | `memory://` | Limiter storage (`memory://` requires `--workers 1`) |
| `PORT` | No | `5000` | Listening port |

---

## Testing

All automated tests run with isolated temporary storage and mocked AI inference (zero live external API calls):

```bash
WATSONX_API_KEY=mock_key WATSONX_PROJECT_ID=mock_id SECRET_KEY=test_secret_key \
  pytest -q
```

Verified prior to Phase 9E at **`471 passed, 0 failed, 0 skipped`** on commit `50e4b66`, and verified at **`558 passed, 0 failed`** on commit `4ddf31f` (WSL Python 3.13 pytest).

---

## Deployment

### Render (Native Python 3)

- **Build Command:** `pip install -r requirements.txt`
- **Start Command:**
  ```bash
  gunicorn --workers 1 --worker-class gthread --threads 8 --timeout 180 --graceful-timeout 30 --keep-alive 5 --bind 0.0.0.0:${PORT:-5000} "app:create_app()"
  ```
- **Health Check Path:** `/health` (returns HTTP `200`, `{"status": "ok"}`, rate-limit exempt)

### Docker

```bash
docker build -t aceinterview-ai .
docker run -p 5000:5000 \
  -e WATSONX_API_KEY=your_ibm_api_key_here \
  -e WATSONX_PROJECT_ID=your_project_id_here \
  -e SECRET_KEY=your_random_64_hex_secret \
  -e SESSION_COOKIE_SECURE=0 \
  aceinterview-ai
```

---

## Key Routes

### HTML Pages & Utility Endpoints
- `GET /` — Landing page
- `GET /upload` — Resume upload
- `GET /dashboard` — Resume analysis dashboard & fact review (redirects to `/upload` if no session resume)
- `GET /roadmap` — Unified Preparation Workspace (AI 90-day roadmap, Career Coach, DSA curriculum, career tracks, study schedule, tasks)
- `GET /planner` — `302` redirect to `/roadmap[?tab=...]#study-planner`
- `GET /interview` — Role-only or resume-grounded mock interview
- `GET /coding` & `GET /coding/result` — Curated DSA bank, browser-local practice, and AI static review
- `GET /report` — Consolidated evaluation report (Sections A–I, dual-theme on screen, print-ready Light layout)
- `GET /report/download` — Direct self-contained offline HTML report (`aceinterview-report.html`)
- `GET /progress-report` — `302` redirect to `/report`
- `GET /licenses/` — Public MIT scope, third-party licenses, notices, and corresponding-source links (`/licenses/THIRD_PARTY_NOTICES.md`, `/licenses/LICENSES/*`)
- `GET /health` — Liveness probe (`{"status": "ok"}`)

### JSON APIs *(all `POST` routes enforce `X-CSRFToken`)*
- `POST /api/upload`, `POST /api/session/clear`, `POST /api/dashboard/start`, `GET /api/dashboard/status/<job_id>`
- `POST /api/interview/start`, `POST /api/interview/answer`, `GET /api/interview/state`
- `GET /api/coding/problems`, `GET /api/coding/problems/<id>`, `POST /api/coding/problems/<id>/select`, `POST /api/coding/generate`, `POST /api/coding/submit`
- `POST /api/roadmap/generate`, `POST /api/roadmap/chat`
- `GET /api/planner/state`, `POST /api/planner/profile`, `POST /api/planner/progress`, `POST /api/planner/recommendation/action`, `POST /api/planner/track/skill`, `POST /api/planner/plan/regenerate`, `POST /api/planner/reset`
- `GET /api/progress-report`

---

## Known Limitations

- AI features require external provider availability and credentials; unconfigured deployments honestly surface `ai_not_configured` while keeping local planning, coding practice, and reporting usable.
- AI static code review inspects source text without executing candidate code against hidden tests; server-verified sandboxed DSA grading is not available.
- Browser-local coding execution results stay in `localStorage` as untrusted personal practice overlays and require `CODE_RUNNER_ORIGIN` to be configured.
- Single-worker Gunicorn (`--workers 1 --threads 8`) is required when using filesystem sessions and in-memory rate limits.
- Sessions have an absolute 24-hour lifetime from creation or reset (activity does not extend this deadline) and do not retain historical trends or sync across devices.
- Formal cross-browser QA (Firefox/Safari) and full manual screen-reader/axe-core audits remain pending outside the automated suite and Chromium checks.

---

## License, Third-Party Notices & Author

- **Original Project Code — MIT License:** The root [LICENSE](LICENSE) (© 2026 Aman Singh) applies **strictly to original AceInterview AI project code**.
- **Third-Party Components:** Third-party Python/frontend dependencies and self-hosted browser compiler/runtime components (including OpenJDK `jdk21` `javac` under `GPL-2.0-only WITH Classpath-exception-2.0`, TeaVM/HPPC/Apache Harmony/Joda-Time-derived code under `Apache-2.0`, Mozilla Rhino `1.7.15` & Pyodide `0.29.5` under `MPL-2.0`, ThreeTen-Backport/OW2 ASM/JZlib/NetBSD `fts` under `BSD-3-Clause`, Unicode CLDR `37`/data files, CPython `3.13.2` under `PSF-2.0`, and LLVM/Clang `22.1.8` under `Apache-2.0 WITH LLVM-exception`) **retain their own respective licenses and copyright ownership**. Users redistributing those components must comply with their applicable third-party license terms.
- **Full Notices & License Texts:** See the in-app `/licenses/` page, [licenses/THIRD_PARTY_NOTICES.md](licenses/THIRD_PARTY_NOTICES.md), [licenses/LICENSES/](licenses/LICENSES/), and [browser_runner/THIRD_PARTY_NOTICES.md](browser_runner/THIRD_PARTY_NOTICES.md).
- **Corresponding Source Links:**
  - OpenJDK `jdk21` (`890adb6410dab4606a4f26a942aed02fb2f55387`): [openjdk/jdk21@890adb64](https://github.com/openjdk/jdk21/tree/890adb6410dab4606a4f26a942aed02fb2f55387) *(bundled in the prepared corresponding-source release asset; pending public GitHub Release publication)*
  - Mozilla Rhino `1.7.15`: [rhino-1.7.15-sources.jar (Maven Central)](https://repo1.maven.org/maven2/org/mozilla/rhino/1.7.15/rhino-1.7.15-sources.jar)
  - Pyodide `0.29.5`: [pyodide/pyodide v0.29.5](https://github.com/pyodide/pyodide/releases/tag/0.29.5)
  - `teavm-javac` (`b414fa1f`): [konsoletyper/teavm-javac@b414fa1f](https://github.com/konsoletyper/teavm-javac/tree/b414fa1fa7601ac21c593893a0a3f45607061698)
- **Manual Pre-Release Note:** Manual ownership/contributor confirmation and upstream license-header confirmation for `memfs.wasm.gz` remain open before public redistribution. Notice collection and archive preparation do not constitute formal legal certification.
- **Author:** **Aman Singh** — [GitHub (@Aman-Singh-07)](https://github.com/Aman-Singh-07) · [LinkedIn](https://www.linkedin.com/in/aman-singh-3a4a06327/)
