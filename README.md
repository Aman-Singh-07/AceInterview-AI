# AceInterview AI

**End-to-end AI interview preparation and career readiness platform built with Python, Flask, and IBM Watsonx.ai.**

AceInterview AI guides candidates from a PDF resume to a tailored mock interview, a timed coding challenge with advisory static code review, a 90-day career roadmap, a context-aware AI Career Coach, and a printable evaluation report—all connected through centralized server-side session state.

[![CI/CD](https://github.com/Aman-Singh-07/AceInterview-AI/actions/workflows/ci.yml/badge.svg)](https://github.com/Aman-Singh-07/AceInterview-AI/actions/workflows/ci.yml)
![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![Flask 3.1](https://img.shields.io/badge/Flask-3.1-000000?logo=flask&logoColor=white)
![IBM Watsonx.ai](https://img.shields.io/badge/IBM_Watsonx-AI-0F62FE)
![Bootstrap 5.3](https://img.shields.io/badge/Bootstrap-5.3-7952B3?logo=bootstrap&logoColor=white)
![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)

---

## Live Demo

- **Current Hosted Deployment:** [https://aceinterview-ai-26i2.onrender.com/](https://aceinterview-ai-26i2.onrender.com/)

> **Release Status Note:** The live Render deployment currently serves the earlier `main` commit (`5c3915a`). The hardened architecture, accessibility redesign, `app:create_app()` Gunicorn configuration, `/health` endpoint, tests, and preview screenshots documented below represent the **improved local release branch (`fix/security-privacy-hardening`)**, awaiting final approval and deployment.

---

## Overview & Problem Statement

Interview preparation is often fragmented across disconnected tools: static question banks ignore a candidate's actual resume, standalone ATS checkers provide no structured follow-up practice, and coding judges check outputs without explaining code readability, complexity, or career skill gaps.

**AceInterview AI** unifies these stages into one session-coordinated web workflow powered by IBM Watsonx.ai foundation models (`meta-llama/llama-3-3-70b-instruct` by default, swappable across IBM Granite and Mistral models via environment configuration).

---

## Core Features

- **Resume Intelligence & ATS Gap Analysis** — Validates PDF uploads (`<= 5 MB`, `%PDF-` signature, parseable structure), extracts text locally via `pdfplumber`, runs asynchronous background analysis via `JobManager`, deletes temporary PDFs immediately afterward, and visualizes ATS compatibility, resume-predicted baseline readiness, detected skills, and skill gaps.
- **Personalized Mock Interviews** — Configures `HR`, `Technical`, or `Mixed` interviews grounded in the candidate's target role and resume skills. Evaluates each response on a `0–10` scale with strengths, areas to improve, sample stronger answers, and interview tips, concluding with an explicit completion summary before advancing.
- **Timed Coding Challenge (`Python`, `Java`, `C++`, `JavaScript`)** — Generates algorithmic coding problems tailored to the candidate's role and difficulty level, with a countdown timer, tab indentation, duplicate submission protection, and failure recovery.
- **IBM BOB Advisory Static Code Review** — A prompt-engineered review persona powered by IBM Watsonx.ai evaluates code statically across five bounded scoring axes (`Logic 40`, `Syntax 20`, `Readability 15`, `Complexity 15`, `Edge Cases 10`), returning Big-O estimates, feedback, potential bugs, and improvements **without compiling or executing user code**.
- **90-Day Career Roadmap & AI Career Coach** — Synthesizes official stage scores and skill gaps into a cached 30/60/90-day learning plan, automatically invalidating outdated roadmaps when upstream assessments change, alongside a context-aware chat coach.
- **Printable Candidate Evaluation Report** — Summarizes ATS, Interview, Coding, Deterministic Stage Average, and AI-Estimated Readiness with explicit status labels (`Completed`, `In Progress`, `Not Attempted`, `Fallback Result`, `Outdated`) and CSP-safe browser Print / Save-as-PDF support.

---

## Screenshots (Improved Local Release Preview)

> Captured locally from the improved release candidate (`fix/security-privacy-hardening`) using a synthetic PDF resume, isolated temporary sessions, and mocked AI responses. The currently hosted Render URL still reflects the earlier `main` version until deployed.

| Landing Page | Resume Analysis Dashboard |
|:---:|:---:|
| ![Landing Page](docs/images/preview/landing.png) | ![Resume Analysis Dashboard](docs/images/preview/dashboard.png) |
| *5-stage readiness overview and locked nav state* | *ATS score, baseline estimate, skills, and progress stepper* |

| AI Mock Interview | Coding Challenge Workspace |
|:---:|:---:|
| ![AI Mock Interview](docs/images/preview/interview.png) | ![Coding Challenge Workspace](docs/images/preview/coding.png) |
| *Structured feedback, sample answer, and explicit next step* | *Timed editor, language selector, and static-analysis notice* |

| IBM BOB Code Review | Candidate Evaluation Report |
|:---:|:---:|
| ![IBM BOB Code Review](docs/images/preview/review.png) | ![Candidate Evaluation Report](docs/images/preview/report.png) |
| *5-axis static breakdown, Big-O, and advisory feedback* | *Print-ready grid separating stage average vs. AI readiness* |

| 90-Day Career Roadmap & AI Coach | Mobile Interface (`390x844`) |
|:---:|:---:|
| ![Career Roadmap and AI Coach](docs/images/preview/roadmap.png) | ![Mobile Dashboard Interface](docs/images/preview/mobile.png) |
| *Phased 30/60/90-day plan and contextual coach chat* | *Responsive dark layout with zero horizontal overflow* |

*(Original earlier-release screenshots remain preserved under `docs/images/` for historical reference.)*

---

## User Workflow

1. **Upload Resume (`/upload`)** — Select a target role and upload a text-readable PDF (`<= 5 MB`).
2. **Analyze Dashboard (`/dashboard`)** — Poll background analysis job to view ATS compatibility, baseline estimate, detected/missing skills, and suggestions.
3. **Mock Interview (`/interview`)** — Complete tailored HR/Technical/Mixed questions, review per-answer feedback, and explicitly choose to proceed.
4. **Coding Challenge (`/coding` -> `/coding/result`)** — Solve an algorithmic prompt in Python, Java, C++, or JavaScript and inspect IBM BOB's 5-axis static review.
5. **Career Roadmap & Coach (`/roadmap`)** — Generate the cached 30/60/90-day plan and ask follow-up questions to the AI Career Coach.
6. **Evaluation Report (`/report`)** — Review consolidated stage statuses and save/print to PDF via browser print dialog.

---

## System Architecture

```mermaid
flowchart TB
    Browser["Candidate Browser (Bootstrap 5.3 + Vanilla JS)"]
    Flask["Flask App Factory & 5 Blueprints (CSRF, Rate Limiter, CSP)"]
    State["session_manager.py & JobManager (Atomic UUIDv4 JSON + RLock)"]
    Agents["Domain Agents & string.Template Prompts"]
    Repair["json_cleaner.py (7-Stage Repair) + Typed Fallbacks"]
    Client["granite_client.py (Thread-Safe Singleton, 4-Worker Pool, Tenacity)"]
    Watsonx["IBM Watsonx.ai Chat Completions API"]
    Disk["Local Filesystem (flask_session/, transient uploads/)"]

    Browser --> Flask
    Flask --> State
    State --> Disk
    Flask --> Agents
    Agents --> Repair
    Repair --> Client
    Client --> Watsonx
```

### AI Agent & Assessment Pipeline

| Stage | Agent Module | Prompt Module | Key Output |
|:---|:---|:---|:---|
| **Resume Analysis** | `agents/resume/resume_agent.py` | `prompts/prompt_templates.py` | ATS score, baseline estimate, skills, gaps, recommendations |
| **Question Generation** | `agents/interview/interview_agent.py` | `prompts/interview_prompt.py` | Validated list of role/difficulty-tailored questions |
| **Answer Evaluation** | `agents/interview/interview_evaluator.py` | `prompts/interview_prompt.py` | Clamped `0–10` score, strengths, weaknesses, sample answer, tip |
| **Coding Problem** | `agents/coding/coding_agent.py` | `prompts/coding_prompt.py` | Structured algorithmic problem, examples, constraints, hints |
| **Code Review (IBM BOB)** | `agents/coding/code_review.py` | `prompts/coding_prompt.py` | Bounded 5-axis static scores (`0–100`), Big-O, bugs, suggestions |
| **Roadmap & Coach** | `agents/roadmap/roadmap_agent.py` | `prompts/roadmap_prompt.py` | Cached 30/60/90-day milestones and context-aware chat replies |

---

## Technical Highlights & Design Decisions

- **App Factory Entry Point (`app:create_app()`):** Eliminated duplicate import-time initialization so Gunicorn and `pytest` construct isolated application instances cleanly.
- **Bounded AI Concurrency & Fault Tolerance:** `granite_client.py` uses a thread-safe singleton, `httpx.Timeout` (`read=45s`), `tenacity` retries (up to 3 attempts with exponential backoff), and a non-blocking 4-worker chat slot pool so hung calls fail fast without leaking threads.
- **7-Stage JSON Repair & Fallback Integrity:** `utils/json_cleaner.py` strips fences/preambles, extracts balanced JSON blocks, fixes trailing commas/truncations, and unwraps single-key envelopes; explicit `is_fallback`, `is_partial`, and `score_is_fallback` flags guarantee fallback defaults are never stored as official scores, while legitimate `0` scores are preserved.
- **Brace-Safe Prompts:** Code review prompts use `string.Template` rather than `str.format()` so Java, C++, and JavaScript braces pass verbatim to IBM BOB.
- **Revision-Aware Caching & Sync:** Upstream score updates automatically invalidate cached roadmaps so the dashboard, roadmap, Career Coach, and final report always stay synchronized.

---

## Security, Privacy & Reliability

- **CSRF & Rate Limiting:** All `POST` endpoints enforce `X-CSRFToken` via `Flask-WTF`; `Flask-Limiter` applies `5/min` on heavy AI endpoints, `30/min; 180/hr` on interview answers, `60/min; 600/hr` on job status polling, and exempts `/health`.
- **Upload & Path Containment:** Validates `.pdf` extension, `5 MB` max size, `%PDF-` signature, and `pdfplumber` structure; enforces canonical path containment, rejects symlinks, binds resumes/jobs to per-session owner tokens (`403` on cross-session access), and deletes temporary PDFs in `finally:` immediately after analysis.
- **Browser Hardening & Accessibility:** Enforces `CSP` (`script-src 'self' https://cdn.jsdelivr.net; img-src 'self' data:`), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, safe DOM APIs (zero `.innerHTML` / `onclick=`), dark-mode WCAG 2.2 AA contrast tokens (`#0F172A`, `#1E293B`, `#78A9FF`), skip links, ARIA live regions, and `prefers-reduced-motion`.
- **Production Config Guards:** `FLASK_ENV=production` enforces `SESSION_COOKIE_SECURE=True` by default, rejects weak/missing `SECRET_KEY` (`< 16` chars or placeholder), and blocks `FLASK_DEBUG=1`.

---

## Technology Stack

| Layer | Technologies |
|:---|:---|
| **Backend** | Python 3.13, Flask 3.1.3, Gunicorn 26.0.0 (`gthread`), Flask-Session 0.8.0, Flask-WTF 1.2.1, Flask-Limiter 3.8.0 |
| **AI & Parsing** | IBM Watsonx.ai (`ibm_watsonx_ai 1.5.14`), Meta Llama 3.3 70B Instruct (default, Granite/Mistral swappable), `tenacity`, `pydantic`, `pdfplumber` |
| **Frontend** | HTML5, Jinja2, CSS3 (custom dark design system), Bootstrap 5.3.2, Bootstrap Icons, Vanilla JS (ES6 Fetch) |
| **Testing & CI/CD** | `pytest` 8.0.2 (`119` tests across `14` modules), `flake8` (CI), Docker (`python:3.13-slim`, `.dockerignore`), GitHub Actions |

---

## Repository Structure

```text
AceInterview-AI/
├── app.py                  # Flask app factory, security headers, /health
├── config.py               # Environment config, model allowlist, prod checks
├── extensions.py           # CSRFProtect and Flask-Limiter initialization
├── Dockerfile / Procfile   # Single-worker gthread Gunicorn deployment
├── .dockerignore           # Excludes .git, .env, sessions, uploads, caches
├── .env.example            # Safe environment variable template
├── agents/                 # Resume, interview, coding, review, roadmap agents
├── prompts/                # Separated string.Template prompt definitions
├── routes/                 # Five Flask Blueprints (upload, interview, coding, roadmap, report)
├── schemas/                # TypedDict response contracts & fallback defaults
├── services/               # Async background resume analysis service
├── utils/                  # File/PDF validation, JSON repair, JobManager, session_manager
├── templates/ & static/    # Jinja2 SSR views, accessible CSS tokens, CSP-safe JS
├── tests/                  # 119 isolated pytest tests across 14 modules
├── .github/workflows/      # CI/CD pipeline (flake8 -> pytest -> Docker build)
└── docs/                   # Canonical SRS, MMMUT Practical 01, preview screenshots, historical docs
```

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

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure environment variables (copy safe template and fill locally)
cp .env.example .env
# Generate a strong SECRET_KEY:
python3 -c "import secrets; print(secrets.token_hex(32))"

# 5. Run the development server
python app.py
```

Open `http://127.0.0.1:5000` in your browser. *(On local HTTP, leave `FLASK_ENV=development` so session cookies do not require HTTPS.)*

### Environment Variables

| Variable | Required in Prod | Default / Example Placeholder | Purpose |
|:---|:---:|:---|:---|
| `WATSONX_API_KEY` | Yes | `your_ibm_api_key_here` | IBM Cloud Watsonx.ai API key |
| `WATSONX_PROJECT_ID` | Yes | `your_project_id_here` | IBM Watsonx.ai project identifier |
| `WATSONX_URL` | No | `https://us-south.ml.cloud.ibm.com` | Watsonx service region URL |
| `GRANITE_MODEL_ID` | No | `meta-llama/llama-3-3-70b-instruct` | Allowlisted model (`config.py: VALID_MODELS`) |
| `SECRET_KEY` | Yes (`>= 16` chars) | `<random-64-hex-chars>` | Signs Flask session cookies & CSRF tokens |
| `FLASK_ENV` | Yes (`production`) | `development` | Enables strict production checks & `Secure` cookies |
| `FLASK_DEBUG` | Yes (`0`) | `0` | Disallowed when `FLASK_ENV=production` |
| `SESSION_COOKIE_SECURE` | No | `True` in prod / `False` in dev | Set `0` only for local plain-HTTP Docker runs |
| `PORT` | No | `5000` | Listening port (injected automatically by Render) |

---

## Deployment

### Native Python (Render Production Service)

- **Build Command:** `pip install --upgrade pip && pip install -r requirements.txt`
- **Start Command:** *(Replaces legacy `gunicorn app:app`, which is incompatible with the app-factory entry point)*
  ```bash
  gunicorn --workers 1 --worker-class gthread --threads 8 --timeout 180 --graceful-timeout 30 --keep-alive 5 --bind 0.0.0.0:${PORT:-5000} "app:create_app()"
  ```
- **Python Version:** `3.13` (set via Render `PYTHON_VERSION` env var)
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

*(Pass `SESSION_COOKIE_SECURE=0` only when accessing a local Docker container over plain HTTP.)*

---

## Testing

All tests use isolated temporary directories and mocked IBM Watsonx inference (no live API calls required):

```bash
WATSONX_API_KEY=mock_key WATSONX_PROJECT_ID=mock_id SECRET_KEY=test_secret_key \
  pytest tests/ -v
```

Latest verified result on the local release candidate: **`119 passed, 348 warnings`** (`Flask-Session 0.8.0` deprecation notices and `Flask-Limiter` in-memory warning), plus Python `py_compile`, JavaScript `node --check`, `git diff --check`, and headless Chrome CDP checks across `320px`–`1440px` viewports.

---

## API & Page Routes

### HTML Pages & Probe
| Method | Path | Description |
|:---|:---|:---|
| `GET` | `/` | Landing page |
| `GET` | `/upload` | Resume upload interface |
| `GET` | `/dashboard` | AI resume analysis dashboard (redirects to `/upload` if no session resume) |
| `GET` | `/interview` | Mock interview setup & chat |
| `GET` | `/coding` | Timed coding challenge workspace |
| `GET` | `/coding/result` | IBM BOB 5-axis static code review results |
| `GET` | `/roadmap` | 90-day career roadmap & AI Career Coach |
| `GET` | `/report` | Printable candidate evaluation report |
| `GET` | `/health` | Lightweight liveness probe (`{"status": "ok"}`, rate-limit exempt) |

### JSON APIs *(all `POST` endpoints require `X-CSRFToken`)*
| Method | Endpoint | Rate Limit | Description |
|:---|:---|:---|:---|
| `POST` | `/api/upload` | `5/min` | Upload & validate PDF resume (`multipart/form-data`) |
| `POST` | `/api/dashboard/start` | `5/min` | Start async resume analysis job |
| `GET` | `/api/dashboard/status/<job_id>` | `60/min; 600/hr` | Poll analysis job state (`owner_token` redacted) |
| `POST` | `/api/interview/start` | `5/min` | Generate role-tailored interview questions |
| `POST` | `/api/interview/answer` | `30/min; 180/hr` | Submit & evaluate answer (`409` duplicate lock) |
| `POST` | `/api/coding/generate` | `5/min` | Generate algorithmic coding problem |
| `POST` | `/api/coding/submit` | `5/min` | Submit code (`Python`/`Java`/`C++`/`JavaScript`) for static review |
| `POST` | `/api/roadmap/generate` | `5/min` | Generate & cache 90-day career roadmap |
| `POST` | `/api/roadmap/chat` | `5/min` | Chat with context-aware AI Career Coach |

---

## Documentation & Academic Records

- **Canonical SRS:** [docs/SRS.md](docs/SRS.md) — Full IEEE-style specification (`FR-001`–`FR-022`, `NFR-001`–`NFR-017`, 9 Mermaid diagrams, Requirement Traceability Matrix).
- **MMMUT BCS-355 Practical No. 1:** [docs/practicals/Practical_01_System_Analysis_and_SRS.md](docs/practicals/Practical_01_System_Analysis_and_SRS.md) — Concise, viva-ready laboratory record.
- **Preserved Project Materials:** [AceInterview AI Problem Statement.pdf](AceInterview%20AI%20Problem%20Statement.pdf) and [AceInterview AI Project Submission.pptx](AceInterview%20AI%20Project%20Submission.pptx).

---

## Known Limitations & Future Enhancements

**Current Limitations**
- Dependent on external IBM Watsonx.ai availability and credentials; outages trigger non-scored fallback states.
- IBM BOB performs advisory **static** code analysis only—candidate code is never compiled or executed against unit tests.
- Single-worker Gunicorn (`--workers 1 --threads 8`) is required due to filesystem sessions (`Flask-Session`), in-memory rate limits (`Flask-Limiter`), and process-local locks/caches.
- ATS, baseline readiness, interview scores, and roadmap readiness are LLM-generated formative estimates, not certified hiring evaluations.
- No persistent user accounts or database; sessions expire after 24 hours of inactivity.
- Render's edge proxy enforces its own HTTP timeout externally, and full manual screen-reader/axe-core audits remain pending.

**Future Enhancements**
- Externalize sessions, rate limits, and job queues to Redis / Celery for horizontal scaling.
- Optional user authentication and persistent assessment history.
- Sandboxed code execution alongside static review.
- Voice/video interview simulation and company-specific tracks.

---

## License, Author & Acknowledgements

- **License:** [MIT License](LICENSE) — © 2026 Aman Singh.
- **Author:** **Aman Singh** — [GitHub (@Aman-Singh-07)](https://github.com/Aman-Singh-07) · [LinkedIn](https://www.linkedin.com/in/aman-singh-3a4a06327/)
- **Acknowledgements:** IBM SkillsBuild & AICTE Internship program, IBM Watsonx.ai, Meta Llama 3.3, Flask, and Bootstrap.
