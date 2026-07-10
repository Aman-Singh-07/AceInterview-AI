<p align="center">
  <img src="https://img.shields.io/badge/Python-3.13-3776AB?style=for-the-badge&logo=python&logoColor=white" />
  <img src="https://img.shields.io/badge/Flask-3.1-000000?style=for-the-badge&logo=flask&logoColor=white" />
  <img src="https://img.shields.io/badge/IBM_Watsonx-AI-052FAD?style=for-the-badge&logo=ibm&logoColor=white" />
  <img src="https://img.shields.io/badge/Granite_LLM-Enterprise-0F62FE?style=for-the-badge&logo=ibm&logoColor=white" />
  <img src="https://img.shields.io/badge/HTML5-E34F26?style=for-the-badge&logo=html5&logoColor=white" />
  <img src="https://img.shields.io/badge/CSS3-1572B6?style=for-the-badge&logo=css3&logoColor=white" />
  <img src="https://img.shields.io/badge/JavaScript-F7DF1E?style=for-the-badge&logo=javascript&logoColor=black" />
  <img src="https://img.shields.io/badge/Bootstrap-5.3-7952B3?style=for-the-badge&logo=bootstrap&logoColor=white" />
  <img src="https://img.shields.io/badge/Docker-Ready-2496ED?style=for-the-badge&logo=docker&logoColor=white" />
  <img src="https://img.shields.io/badge/License-MIT-green?style=for-the-badge" />
</p>

<h1 align="center">🎯 AceInterview AI</h1>

<p align="center">
  <strong>AI-powered interview preparation platform powered by IBM watsonx and Granite LLMs</strong>
</p>

<p align="center">
  Upload your resume, practice AI mock interviews, solve coding challenges with AI code review,<br/>
  and receive a personalized 90-day career roadmap — all in one seamless, end-to-end pipeline.
</p>

<p align="center">
  <a href="#-features">Features</a> •
  <a href="#-ai-workflow">AI Workflow</a> •
  <a href="#-architecture">Architecture</a> •
  <a href="#-technology-stack">Tech Stack</a> •
  <a href="#-getting-started">Get Started</a> •
  <a href="#-docker">Docker</a> •
  <a href="#-api-routes">API</a> •
  <a href="#-license">License</a>
</p>

---

## 🌐 Live Demo

Experience the full capabilities of AceInterview AI live!

<img width="540" height="540" alt="aceinterview_qr" src="https://github.com/user-attachments/assets/f9135534-a517-4d9e-a3b7-8e2607bae191" />


[![Live Demo](https://img.shields.io/badge/Live_Demo-Visit_App-0F62FE?style=for-the-badge&logo=render&logoColor=white)](https://aceinterview-ai-26i2.onrender.com)
---

## 📸 Screenshots

| Landing Page | Resume Dashboard | Live Interview |
|:---:|:---:|:---:|
| <img src="docs/images/landing.png" width="300" alt="Landing Page"> | <img src="docs/images/dashboard.png" width="300" alt="Resume Dashboard"> | <img src="docs/images/interview.png" width="300" alt="Live AI Interview"> |
| *Homepage with hero section* | *ATS score & skill analysis* | *Real-time AI interview chat* |

| Coding Challenge | Code Review | Career Roadmap |
|:---:|:---:|:---:|
| <img src="docs/images/coding.png" width="300" alt="Coding Workspace"> | <img src="docs/images/review.png" width="300" alt="IBM BOB Code Review"> | <img src="docs/images/roadmap.png" width="300" alt="Career Roadmap"> |
| *Timed coding workspace* | *IBM BOB detailed review* | *90-day personalized plan* |

---

## ✨ Features

### 🔬 Resume Intelligence
Upload a PDF resume and receive a comprehensive AI-powered analysis including ATS compatibility score, technical skills extraction, missing skills gap analysis, strengths identification, and personalized improvement suggestions.

### 💬 AI Mock Interview
Configure interview type (HR/Technical/Mixed), difficulty level, and question count. The AI generates role-specific questions personalized to your resume, evaluates each answer in real-time with scores, strengths, weaknesses, and pro tips.

### 💻 Timed Coding Challenge
Receive an AI-generated coding problem tailored to your target role. Solve it in a built-in code editor with a 20-minute countdown timer, tab support, and auto-submit on timeout.

### 🤖 IBM BOB Code Review
Your submitted code is reviewed by "IBM BOB" — a prompt-engineered AI persona powered by IBM Granite. Receive granular scores across Logic (40pts), Syntax (20pts), Readability (15pts), Complexity (15pts), and Edge Cases (10pts), plus Big-O analysis, bug detection, and improvement suggestions.

### 🗺️ 90-Day Career Roadmap
Based on your resume analysis, interview performance, and coding scores, the AI generates a phased 30/60/90-day learning plan with priority skills, recommended projects, certifications, and a motivational message.

### 💬 AI Career Coach Chat
After generating your roadmap, engage in a live conversation with an AI Career Coach that has full context of your performance across all pipeline stages.

### 📊 Comprehensive Report
View a consolidated summary report with all scores (ATS, Interview, Coding, Overall Readiness) in a single printable page.

---

## 🧠 AI Workflow

```mermaid
graph LR
    A["📄 Upload Resume"] --> B["🔬 AI Resume Analysis"]
    B --> C["📊 Dashboard + ATS Score"]
    C --> D["💬 AI Mock Interview"]
    D --> E["📝 Real-time Evaluation"]
    E --> F["💻 Coding Challenge"]
    F --> G["🤖 IBM BOB Code Review"]
    G --> H["📋 Full Report"]
    G --> I["🗺️ 90-Day Roadmap"]
    I --> J["💬 AI Career Coach"]

    style A fill:#0F62FE,color:#fff
    style B fill:#1E293B,color:#fff
    style C fill:#1E293B,color:#fff
    style D fill:#0F62FE,color:#fff
    style E fill:#1E293B,color:#fff
    style F fill:#0F62FE,color:#fff
    style G fill:#1E293B,color:#fff
    style H fill:#0F62FE,color:#fff
    style I fill:#0F62FE,color:#fff
    style J fill:#1E293B,color:#fff
```

### Pipeline Detail

| Stage | AI Agent | Prompt Module | Output |
|:------|:---------|:--------------|:-------|
| Resume Analysis | `agents/resume/resume_agent.py` | `prompts/prompt_templates.py` | ATS score, skills, gaps, suggestions |
| Interview Generation | `agents/interview/interview_agent.py` | `prompts/interview_prompt.py` | Role-specific questions |
| Answer Evaluation | `agents/interview/interview_evaluator.py` | `prompts/interview_prompt.py` | Score, strengths, weaknesses, tips |
| Coding Problem | `agents/coding/coding_agent.py` | `prompts/coding_prompt.py` | Problem, examples, constraints, hints |
| Code Review | `agents/coding/code_review.py` | `prompts/coding_prompt.py` | 5-axis scoring, bugs, Big-O |
| Roadmap Generation | `agents/roadmap/roadmap_agent.py` | `prompts/roadmap_prompt.py` | 30/60/90 day plan, projects, certs |

---

## 🏗️ Architecture

AceInterview AI follows a **modular Flask Blueprint architecture** with clear separation of concerns:

```
┌─────────────────────────────────────────────────────────┐
│                    Flask Application                     │
│  ┌─────────────┐  ┌──────────────┐  ┌──────────────┐   │
│  │   Routes     │  │  Templates   │  │   Static     │   │
│  │  (Blueprints)│  │  (Jinja2)    │  │  (CSS/JS)    │   │
│  └──────┬───────┘  └──────────────┘  └──────────────┘   │
│         │                                                │
│  ┌──────▼───────┐  ┌──────────────┐  ┌──────────────┐   │
│  │  Services    │  │   Schemas    │  │    Utils      │   │
│  │  (Business)  │  │  (TypedDict) │  │ (JSON/PDF/   │   │
│  └──────┬───────┘  └──────────────┘  │  Session)     │   │
│         │                             └──────────────┘   │
│  ┌──────▼───────────────────────────────────────────┐   │
│  │              AI Agent Layer                       │   │
│  │  ┌────────┐ ┌───────────┐ ┌────────┐ ┌────────┐ │   │
│  │  │ Resume │ │ Interview │ │ Coding │ │Roadmap │ │   │
│  │  └────┬───┘ └─────┬─────┘ └────┬───┘ └────┬───┘ │   │
│  │       └────────┬───┴────────┬───┘          │     │   │
│  │         ┌──────▼────────────▼──────────────▼┐    │   │
│  │         │    Granite Client (Singleton)      │    │   │
│  │         │    + BOB Client (Persona Layer)    │    │   │
│  │         └──────────────┬────────────────────┘    │   │
│  └────────────────────────┼─────────────────────────┘   │
│                           │                              │
└───────────────────────────┼──────────────────────────────┘
                            │
                   ┌────────▼────────┐
                   │  IBM Watsonx.ai │
                   │  (Chat API)     │
                   └─────────────────┘
```

### Design Patterns

| Pattern | Implementation |
|:--------|:---------------|
| **App Factory** | `create_app()` in `app.py` |
| **Blueprint** | Separate route modules per feature |
| **Singleton** | Thread-safe Granite model client |
| **Service Layer** | `services/resume_service.py` for background processing |
| **Centralized Session** | `utils/session_manager.py` — single source of truth |
| **Crash-proof JSON** | `utils/json_cleaner.py` — 7-stage LLM output repair |
| **Retry with Backoff** | `tenacity` exponential retry on transient IBM errors |
| **Fallback Merge** | Every AI response merges with typed fallback defaults |

---

## 🛠️ Technology Stack

### Backend
| Technology | Purpose |
|:-----------|:--------|
| **Python 3.13** | Core runtime |
| **Flask 3.1** | Web framework |
| **Gunicorn** | Production WSGI server |
| **Flask-Session** | Server-side session (filesystem backend) |
| **Flask-WTF** | CSRF protection |
| **Flask-Limiter** | API rate limiting |
| **Tenacity** | Exponential retry logic |

### AI / ML
| Technology | Purpose |
|:-----------|:--------|
| **IBM Watsonx.ai** | Foundation model inference platform |
| **Meta Llama 3.3 70B** | Default LLM (via Watsonx) |
| **IBM Granite** | Supported model family |
| **Chat Completions API** | System/User role separation |

### Frontend
| Technology | Purpose |
|:-----------|:--------|
| **HTML5 / Jinja2** | Templating with component includes |
| **Bootstrap 5.3** | Responsive UI framework |
| **Bootstrap Icons** | Icon library |
| **Vanilla JavaScript** | Dynamic UI, AJAX, polling |
| **CSS3** | Custom design system (dark theme) |
| **Google Fonts** | Inter + Poppins typography |

### Infrastructure
| Technology | Purpose |
|:-----------|:--------|
| **Docker** | Containerized deployment |
| **GitHub Actions** | CI/CD (Lint → Test → Build) |
| **Pytest** | 36-test automated suite |
| **Flake8** | Python linting |

### Utilities
| Technology | Purpose |
|:-----------|:--------|
| **pdfplumber + PyPDF2** | PDF resume text extraction |
| **python-dotenv** | Environment variable management |

---

## 📁 Project Structure

```
AceInterview-AI/
├── app.py                      # Flask app factory + error handlers
├── config.py                   # Centralized configuration + model validation
├── extensions.py               # CSRF + Rate Limiter initialization
├── Procfile                    # Heroku/Cloud deployment
├── Dockerfile                  # Docker container definition
├── pytest.ini                  # Test runner configuration
├── requirements.txt            # Python dependencies (78 packages)
│
├── agents/                     # AI Agent Layer
│   ├── clients/                # IBM Watsonx integration
│   │   ├── granite_client.py   # Singleton model + chat API + retry logic
│   │   ├── granite_helper.py   # Centralized call-parse-fallback helper
│   │   └── bob_client.py       # IBM BOB persona wrapper
│   ├── resume/                 # Resume analysis pipeline
│   │   ├── resume_agent.py     # PDF → AI analysis orchestrator
│   │   └── resume_formatter.py # Raw text → structured JSON parser
│   ├── interview/              # Interview pipeline
│   │   ├── interview_agent.py  # Question generation agent
│   │   └── interview_evaluator.py  # Answer evaluation agent
│   ├── coding/                 # Coding challenge pipeline
│   │   ├── coding_agent.py     # Problem generation agent
│   │   └── code_review.py      # IBM BOB code review agent
│   └── roadmap/                # Career roadmap pipeline
│       └── roadmap_agent.py    # 90-day plan generation agent
│
├── prompts/                    # AI Prompt Templates (separated from agents)
│   ├── prompt_templates.py     # Resume analysis prompts
│   ├── interview_prompt.py     # Interview question + evaluation prompts
│   ├── coding_prompt.py        # Coding problem + review prompts
│   └── roadmap_prompt.py       # Roadmap generation + coach prompts
│
├── routes/                     # Flask Blueprints
│   ├── upload_routes.py        # /upload, /dashboard, /api/upload, /api/dashboard/*
│   ├── interview_routes.py     # /interview, /api/interview/*
│   ├── coding_routes.py        # /coding, /api/coding/*
│   ├── roadmap_routes.py       # /roadmap, /api/roadmap/*
│   └── report_routes.py        # /report
│
├── schemas/                    # Type definitions + fallback defaults
│   ├── types.py                # TypedDict schemas for all AI responses
│   └── fallback_defaults.py    # Guaranteed-safe default values
│
├── services/                   # Business logic layer
│   └── resume_service.py       # Background resume analysis orchestrator
│
├── utils/                      # Shared utilities
│   ├── json_cleaner.py         # 7-stage LLM JSON repair pipeline
│   ├── session_manager.py      # Centralized session state management
│   ├── job_manager.py          # Async job tracking for background tasks
│   ├── pdf_parser.py           # PDF text extraction
│   ├── file_validator.py       # Upload security validation
│   └── score_calculator.py     # Score color coding + readiness labels
│
├── templates/                  # Jinja2 HTML Templates
│   ├── base.html               # Root layout (navbar, footer, meta)
│   ├── index.html              # Landing page
│   ├── upload.html             # Resume upload with drag-and-drop
│   ├── dashboard.html          # AI analysis dashboard
│   ├── interview.html          # Live interview chat interface
│   ├── coding.html             # Coding workspace with timer
│   ├── coding_result.html      # IBM BOB review results
│   ├── roadmap.html            # 90-day roadmap + AI coach
│   ├── report.html             # Printable summary report
│   ├── components/             # Reusable UI components
│   │   ├── navbar.html         # Global navigation bar
│   │   ├── footer.html         # Social links footer
│   │   ├── hero.html           # Landing hero section
│   │   ├── features.html       # Feature cards
│   │   ├── workflow.html       # How-it-works flow
│   │   └── techstack.html      # Technology badges
│   └── errors/                 # Custom error pages
│       ├── 404.html
│       └── 500.html
│
├── static/
│   ├── css/                    # Stylesheets
│   │   ├── main.css            # Design system (variables, buttons, cards)
│   │   ├── animations.css      # Keyframe animations
│   │   ├── upload.css           # Upload page styles
│   │   ├── dashboard.css        # Dashboard styles
│   │   ├── interview.css        # Interview chat styles
│   │   ├── coding.css           # Coding workspace styles
│   │   └── roadmap.css          # Roadmap styles
│   └── js/                     # Client-side JavaScript
│       ├── main.js             # Global utilities + toast notifications
│       ├── upload.js           # Drag-drop + AJAX upload + progress bar
│       ├── dashboard.js        # Async polling + circular progress bars
│       ├── interview.js        # Chat UI + typing indicators + evaluation
│       ├── coding.js           # Timer + tab support + auto-submit
│       └── roadmap.js          # Roadmap rendering + AI coach chat
│
├── tests/                      # Pytest test suite (36 tests)
│   ├── conftest.py             # App factory fixture + test config
│   ├── test_json_cleaner.py    # JSON repair pipeline tests
│   ├── test_session_manager.py # Session state management tests
│   ├── test_routes_upload.py   # Upload endpoint tests
│   ├── test_routes_interview.py # Interview endpoint tests
│   ├── test_routes_coding.py   # Coding endpoint tests
│   ├── test_routes_roadmap.py  # Roadmap endpoint tests
│   ├── test_routes_report.py   # Report endpoint tests
│   └── test_mock.py            # Mock infrastructure tests
│
├── .github/workflows/
│   └── ci.yml                  # GitHub Actions: Lint → Test → Docker Build
│
└── docs/                       # Project documentation
    ├── SRS.md                  # Software Requirements Specification
    ├── Architecture/           # Architecture design documents
    ├── DesignSystem/           # UI/UX design specifications
    └── Requirements/           # Functional requirements
```

---

## 🚀 Getting Started

### Prerequisites

- Python 3.13+
- IBM Cloud account with [Watsonx.ai](https://www.ibm.com/products/watsonx-ai) access
- IBM Watsonx API Key and Project ID

### Installation

```bash
# Clone the repository
git clone https://github.com/Aman-Singh-07/AceInterview-AI.git
cd AceInterview-AI

# Create and activate virtual environment
python -m venv venv
source venv/bin/activate        # macOS/Linux
# venv\Scripts\activate         # Windows

# Install dependencies
pip install -r requirements.txt
```

### Environment Variables

Create a `.env` file in the project root (use `.env.example` as reference):

```env
FLASK_APP=app.py
FLASK_DEBUG=0
SECRET_KEY=your_random_secret_key_here
WATSONX_API_KEY=your_ibm_api_key_here
WATSONX_PROJECT_ID=your_project_id_here
WATSONX_URL=https://us-south.ml.cloud.ibm.com
GRANITE_MODEL_ID=<YOUR_MODEL_ID>
```

> **Supported Models:** `meta-llama/llama-3-3-70b-instruct` (recommended), `ibm/granite-13b-chat-v2`, `meta-llama/llama-3-8b-instruct`, and more. See `config.py` for the full list.

> **Tip:** Generate a secure `SECRET_KEY` with: `python -c "import secrets; print(secrets.token_hex(32))"`

### Run the Application

```bash
python app.py
```

Then open [http://127.0.0.1:5000](http://127.0.0.1:5000) in your browser.

### Run Tests

```bash
pytest tests/ -v
```

---

## 🐳 Docker

```bash
# Build the image
docker build -t aceinterview-ai .

# Run the container
docker run -p 5000:5000 \
  -e WATSONX_API_KEY=your_key \
  -e WATSONX_PROJECT_ID=your_id \
  -e SECRET_KEY=your_secret \
  aceinterview-ai
```

---

## 🔌 API Routes

### Pages

| Method | Route | Description |
|:-------|:------|:------------|
| `GET` | `/` | Landing page |
| `GET` | `/upload` | Resume upload interface |
| `GET` | `/dashboard` | AI analysis dashboard |
| `GET` | `/interview` | Interview configuration + chat |
| `GET` | `/coding` | Coding challenge workspace |
| `GET` | `/coding/result` | IBM BOB code review results |
| `GET` | `/roadmap` | Career roadmap + AI coach |
| `GET` | `/report` | Printable summary report |

### API Endpoints

| Method | Route | Description |
|:-------|:------|:------------|
| `POST` | `/api/upload` | Upload resume (PDF, max 5MB) |
| `POST` | `/api/dashboard/start` | Start async resume analysis |
| `GET` | `/api/dashboard/status/<job_id>` | Poll analysis job status |
| `POST` | `/api/interview/start` | Generate interview questions |
| `POST` | `/api/interview/answer` | Submit answer for AI evaluation |
| `POST` | `/api/coding/generate` | Generate coding problem |
| `POST` | `/api/coding/submit` | Submit code for IBM BOB review |
| `GET` | `/api/roadmap/generate` | Generate 90-day career roadmap |
| `POST` | `/api/roadmap/chat` | Chat with AI career coach |

### Security

- **CSRF Protection** — All POST endpoints require `X-CSRFToken` header
- **Rate Limiting** — Upload and analysis endpoints limited to 5 requests/minute
- **Security Headers** — CSP, X-Frame-Options, X-XSS-Protection, Referrer-Policy
- **File Validation** — PDF-only, 5MB max, secure filename generation
- **Non-root Docker** — Container runs as unprivileged user

---

## 🔮 Future Enhancements

- [ ] 🔐 User authentication and persistent profiles
- [ ] 🎙️ Voice interview mode
- [ ] 📹 Video interview simulation
- [ ] 📄 Multiple resume format support (DOCX, TXT)
- [ ] 📥 PDF report export and download
- [ ] 📊 Analytics dashboard with interview history
- [ ] 🏢 Company-specific interview modes (Google, Amazon, etc.)
- [ ] 🏆 Leaderboard and progress tracking
- [ ] 🌐 Multi-language interview support
- [ ] ⚡ WebSocket-based real-time chat (replace polling)
- [ ] 🗄️ Redis session backend for horizontal scaling

---

## 📄 License

This project is licensed under the **MIT License** — see the [LICENSE](LICENSE) file for details.

---

## 👤 Author

**Aman Singh**

- GitHub: [@Aman-Singh-07](https://github.com/Aman-Singh-07)
- LinkedIn: [Aman Singh](https://www.linkedin.com/in/aman-singh-3a4a06327/)

---

## 🙏 Acknowledgements

- [IBM SkillsBuild](https://skillsbuild.org/) — Platform and learning resources
- [IBM Watsonx.ai](https://www.ibm.com/products/watsonx-ai) — Foundation model inference
- [Meta Llama 3.3](https://ai.meta.com/llama/) — Open-source LLM
- [Flask](https://flask.palletsprojects.com/) — Python web framework
- [Bootstrap](https://getbootstrap.com/) — Frontend UI framework

---

<p align="center">
  <strong>Built with ❤️ for IBM SkillsBuild Internship</strong><br/>
  <sub>If this project helped you, please ⭐ the repository!</sub>
</p>
