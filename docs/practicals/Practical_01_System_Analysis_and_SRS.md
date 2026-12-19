# Madan Mohan Malaviya University of Technology (MMMUT), Gorakhpur
- **Department of Computer Science and Engineering**
- **Course:** BCS-355 — Software Engineering Laboratory

---

## 1. Practical Number
**Practical No. 1**

## 2. Aim
To perform system analysis, requirement analysis, and prepare a Software Requirements Specification (SRS) containing both functional and non-functional requirements for **AceInterview AI**.

## 3. Project Title
**AceInterview AI** — AI-Powered Interview Preparation & Career Readiness Platform.

## 4. Problem Statement
Students and fresh graduates preparing for technical job placements often rely on fragmented tools: static interview question lists that ignore their actual resume, standalone resume checkers with no follow-up practice, and coding websites that verify syntax without explaining code structure, algorithmic complexity, or missing career skills. There is a need for a unified web application that connects resume screening, personalized mock interviews, static coding evaluation, and structured career planning in one guided workflow.

## 5. Objectives
1. To analyze a candidate's uploaded PDF resume locally and generate an AI-assisted ATS score, detected skills list, and skill-gap summary.
2. To provide configurable HR, Technical, and Mixed mock interviews tailored to the candidate's target role and skill profile, with per-answer feedback and stronger sample answers.
3. To offer a timed algorithmic coding workspace supporting Python, Java, C++, and JavaScript, evaluated via AI-assisted static code review (IBM BOB persona) without executing untrusted user code.
4. To synthesize assessment performance into a personalized 30/60/90-day career roadmap with an interactive AI Career Coach and a printable Candidate Evaluation Report.
5. To ensure reliable scoring integrity, workflow prerequisites, responsive dark UI usability, and security controls suitable for academic demonstration.

## 6. System Analysis
### 6.1 Existing System Limitations
- Generic question banks are not personalized to a candidate's uploaded resume.
- Separate tools do not share performance context across resume screening, interviews, coding practice, and study plans.
- Early project drafts referenced RAG/LangChain/FAISS concepts that were not part of the working Flask implementation; inspecting the actual codebase ensures documentation matches implemented behavior.

### 6.2 Proposed System Overview
AceInterview AI is built as a modular Python **Flask** web application integrated with **IBM Watsonx.ai** via its official SDK (`ibm_watsonx_ai`):
- **Frontend Layer:** Jinja2 HTML templates styled with Bootstrap 5.3 dark theme, custom CSS tokens, and Vanilla JavaScript (`fetch` + CSRF protection).
- **Application Layer:** Five Flask Blueprints (`upload`, `interview`, `coding`, `roadmap`, `report`) managing page rendering and JSON APIs.
- **Background Processing & Session State:** Asynchronous resume analysis uses `JobManager` (atomic UUIDv4 JSON status tracking), while candidate state and prerequisite enforcement reside in server-side filesystem sessions (`Flask-Session` via `session_manager.py`).
- **AI Agent & Reliability Layer:** Specialized prompt modules and agents call a centralized Watsonx client with timeouts, retries (`tenacity`), 7-stage JSON repair (`json_cleaner.py`), and explicit fallback handling so malformed AI responses never crash the application or fabricate official scores.

### 6.3 Feasibility Study
- **Technical Feasibility:** Verified using Python 3.13, Flask 3.1.3, `pdfplumber`, `ibm_watsonx_ai`, and a 104-test automated `pytest` suite plus headless Chrome verification.
- **Operational Feasibility:** Requires no user login or database setup; candidates upload a PDF, complete stages sequentially via a shared progress stepper, and temporary resume files are deleted immediately after analysis.
- **Economic Feasibility:** Uses open-source web/testing frameworks, bounded token limits, rate limiting, and revision-aware roadmap caching to control external API calls.

## 7. Requirement Analysis
### Stakeholders
- **Candidates / Students:** Seek resume feedback, interview practice, coding review, and a study roadmap.
- **Faculty / Lab Evaluators:** Evaluate SRS completeness, architectural accuracy, and test evidence.
- **Developers:** Maintain modular code, security boundaries, and reliable fallback behavior.

### Scope Boundaries
- **Included:** PDF upload validation, local text extraction, ATS & gap analysis, mock interviews, timed coding review (static analysis), 90-day roadmap, Career Coach chat, and printable HTML report.
- **Excluded:** User accounts/authentication, relational databases, LangChain/FAISS RAG, server-side code compilation/execution, and audio/video proctoring.

## 8. Functional Requirements
- **FR-001 Landing & Navigation:** The system shall display the 5-stage workflow overview (`/`) and a global navbar reflecting stage availability.
- **FR-002 Resume Upload & Validation:** The system shall accept `.pdf` files up to `5 MB` via `POST /api/upload`, verify `%PDF-` signature and PDF structure, and assign secure filenames.
- **FR-003 Text Extraction:** The system shall extract text locally with `pdfplumber` and reject empty or scanned image-only PDFs (`< 50` characters).
- **FR-004 Resume Analysis & Dashboard:** The system shall compute AI-estimated ATS and baseline readiness scores, extract skills/gaps asynchronously (`JobManager`), delete the temporary PDF afterward, and display results on `/dashboard`.
- **FR-005 Mock Interview Setup & Evaluation:** The system shall generate tailored `HR`, `Technical`, or `Mixed` questions (`POST /api/interview/start`), evaluate answers on a `0–10` scale (`POST /api/interview/answer`), prevent duplicate concurrent submissions, and show a completion summary before moving to coding.
- **FR-006 Coding Challenge & Static Review:** The system shall generate algorithmic problems (`/coding`), support `Python`, `Java`, `C++`, and `JavaScript`, run a client countdown timer, and perform 5-axis IBM BOB static code review (`Logic 40`, `Syntax 20`, `Readability 15`, `Complexity 15`, `Edge Cases 10`) displayed on `/coding/result`.
- **FR-007 Scoring & Fallback Integrity:** The system shall enforce valid score ranges, preserve legitimate `0` scores, flag fallback/partial outputs explicitly, and exclude fallback scores from official averages.
- **FR-008 90-Day Roadmap & Career Coach:** The system shall generate and cache a 30/60/90-day plan (`POST /api/roadmap/generate`), invalidate outdated roadmaps when upstream scores change, and answer follow-up questions in AI Career Coach (`POST /api/roadmap/chat`).
- **FR-009 Candidate Report & Printing:** The system shall render a unified Candidate Evaluation Report (`/report`) separating Deterministic Stage Average from AI-Estimated Readiness and supporting CSP-safe browser Print / Save-as-PDF (`window.print()`).
- **FR-010 Prerequisite Enforcement & Error Recovery:** The system shall enforce workflow prerequisites (redirecting `/dashboard` without a resume to `/upload` and `/coding/result` without review to `/coding`) and preserve user input with retry controls on errors.

## 9. Non-Functional Requirements
- **NFR-001 Security:** All POST APIs shall require CSRF tokens; uploads shall reject path traversal and symlinks; responses shall enforce security headers (`CSP`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`); frontend JS shall avoid `.innerHTML` and inline `onclick` handlers.
- **NFR-002 Reliability & Concurrency:** Watsonx requests shall enforce `45s` timeouts with a bounded 4-worker thread pool and `tenacity` retries; background job updates shall use per-job locks and atomic file replacement (`os.replace`).
- **NFR-003 Privacy:** Temporary resume PDFs shall be deleted immediately after analysis completes, and server-side sessions (`HttpOnly`, `SameSite=Lax`) shall expire after 24 hours of inactivity.
- **NFR-004 Usability & Accessibility:** Primary text, semantic status colors, and report text shall meet WCAG 2.2 AA `>= 4.5:1` contrast, provide skip links, `:focus-visible` outlines, ARIA progressbars/live regions, and respect `prefers-reduced-motion`.
- **NFR-005 Responsiveness & Compatibility:** All pages shall render cleanly without horizontal overflow across `320px`, `375px`, `768px`, `1024px`, and `1440px` viewports in modern browsers.
- **NFR-006 Scalability & Maintainability:** Code shall remain modular across Blueprints, agents, prompts, and schemas; single-worker Gunicorn (`--workers 1`) is currently required due to local filesystem sessions and in-memory rate limits.
- **NFR-007 Testability:** Core modules and workflows shall be testable offline using isolated temporary directories and mocked AI inference (`104` automated pytest cases).

## 10. Hardware and Software Requirements
| Category | Specification |
|---|---|
| **Operating System** | Windows 10/11 (with WSL2/Linux), Linux, or macOS |
| **Programming Runtime** | Python 3.13 |
| **Backend & AI Stack** | Flask 3.1.3, Gunicorn 26.0.0, Flask-Session 0.8.0, Flask-WTF 1.2.1, Flask-Limiter 3.8.0, `ibm_watsonx_ai` 1.5.14, `pdfplumber` 0.11.10, `tenacity` 9.1.4, `pydantic` 2.13.4 |
| **Frontend Stack** | HTML5, CSS3, Bootstrap 5.3.2, Bootstrap Icons, Vanilla JavaScript (ES6 Fetch) |
| **Testing & Dev Tools** | `pytest` 8.0.2, `pytest-flask` 1.3.0, Git, Docker (`python:3.13-slim`), Modern Web Browser |
| **Minimum Client/Server Hardware** | 2+ Core CPU, 2 GB RAM, 500 MB free disk space, Internet connection for live Watsonx API |

## 11. Input, Process, and Output
| Stage | Input | Process | Output |
|---|---|---|---|
| **1. Resume Upload & Analysis** | PDF resume (`<= 5 MB`) + Target Role | Validate PDF, extract text (`pdfplumber`), run async Watsonx analysis, repair JSON, delete temp PDF | ATS score, baseline score, detected/missing skills, recommendations |
| **2. Mock Interview** | Interview type, difficulty, count, candidate answers | Generate questions, acquire session lock, evaluate each answer (`0–10`), average official scores | Per-question feedback, sample answer, overall interview score (`0–100%`) |
| **3. Coding Challenge** | Target role, difficulty, language, submitted source code | Generate algorithmic problem, countdown timer, run IBM BOB static code prompt, clamp 5 axes | 5-axis static breakdown (`0–100`), complexity, bugs, improvements |
| **4. Roadmap & Coach** | Session assessment summary + follow-up questions | Generate cached 30/60/90-day plan, invalidate on upstream edits, reply via Career Coach | Phased learning plan, readiness estimate, coach guidance |
| **5. Final Report** | Aggregated session summary | Render stage scores, statuses, deterministic stage average vs. AI readiness, print CSS | Web and printable PDF evaluation report |

## 12. System Architecture and Workflow Diagram
```mermaid
flowchart LR
    User["Candidate Browser"] --> Flask["Flask Blueprints + Security"]
    Flask --> Session["session_manager.py & JobManager"]
    Flask --> Service["Resume Service & Domain Agents"]
    Service --> Cleaner["7-Stage JSON Repair & Fallbacks"]
    Cleaner --> Watsonx["IBM Watsonx.ai (Granite / Llama / IBM BOB)"]
```

```mermaid
flowchart TD
    A["1. Upload PDF Resume"] --> B["2. Async ATS & Skill Analysis"]
    B --> C["3. Personalized Mock Interview"]
    C --> D["4. Timed Coding & IBM BOB Static Review"]
    D --> E["5. 90-Day Roadmap & Career Coach"]
    E --> F["6. Printable Candidate Report"]
```

## 13. Result
The system analysis, requirement analysis, and complete Software Requirements Specification (`docs/SRS.md`) for **AceInterview AI** were successfully prepared, reconciled against the actual source code (`104` passing automated pytest checks and isolated browser verification), and documented with verifiable functional and non-functional requirements.

## 14. Conclusion
Performing code-grounded requirement engineering eliminated legacy documentation discrepancies (such as unimplemented RAG/FAISS claims) and established clear, measurable functional (`FR-001`–`FR-022`) and non-functional (`NFR-001`–`NFR-017`) requirements with full traceability for both academic evaluation under **BCS-355** and ongoing software maintenance.
