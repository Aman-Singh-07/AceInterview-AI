# Phase 3B–3E Engineering Checkpoint (`fix/production-regression`)

> **Status:** Local Engineering Checkpoint — **NOT** production-release approval and **NOT** pushed to remote.

## 1. Purpose and Scope

This checkpoint preserves the completed, locally verified AceInterview AI Phases 3B, 3C, 3D, and 3E (including `phase3e-v1.1` targeted remediation) on branch `fix/production-regression`. No scoring-formula redesign, live IBM watsonx.ai inference verification, remote push, or deployment is included.

## 2. Implementation Summary

- **Phase 3B — Extraction, Redaction & Profiling:** Structured PDF extraction diagnostics (`utils/pdf_parser.py`), heuristic pre-inference contact PII redaction (`utils/pii_redactor.py`), versioned Pydantic v2 candidate profiling and evidence-reference verification (`schemas/candidate_profile.py`), single-call extraction prompt/formatter separation (`prompts/prompt_templates.py`, `agents/resume/resume_agent.py`, `agents/resume/resume_formatter.py`), and versioned session-scoped cache keys.
- **Phase 3C — Deterministic Scoring, JD Matching & Evidence Integrity:** Decimal-exact 6-category scoring engine (`services/ats_scorer.py`), role catalog and transferable sibling families (`schemas/role_catalog.py`), deterministic JD parsing/AND-OR handling/conflict detection (`services/role_matcher.py`), output contract (`schemas/resume_assessment.py`), exact-line and same-section range evidence verification, strict title/summary/achievement/certification grounding, negation/aspirational/no-hands-on filtering, education-grounded `graduation_year` verification, mid/senior domain-relevant full-time experience cap (`12/25`), and evidence-backed confidence classification (`high`, `medium`, `low`, `insufficient_evidence`).
- **Phase 3D — Dashboard Transparency:** Pure presentation adapter (`services/dashboard_presenter.py`) and updated dashboard UI (`routes/upload_routes.py`, `templates/dashboard.html`, `static/css/dashboard.css`) rendering the three distinct confidence pillars (extraction quality, evidence confidence, independent authenticity), neutral verification feedback, expandable `<details>` subcriteria and verified redacted excerpts, grouped requirement alignment, unsupported JD dimensions, and self-reported credential disclaimers with Jinja autoescaping (zero `|safe`, zero new JS).
- **Phase 3E & v1.1 Remediation — Synthetic Benchmark:** Preserved historical `phase3e-v1.0` dataset (`tests/fixtures/phase3e/benchmark_dataset.json`, 47 cases; `40/47` passed, exposing real defects) alongside `phase3e-v1.1` (`tests/fixtures/phase3e/benchmark_dataset_v1_1.json`, 48 cases), CLI harness (`tools/phase3e_benchmark.py`), pytest wrapper (`tests/test_phase3e_benchmark.py`), and focused regression tests (`tests/test_phase3e_v11_remediation.py`). Fixed:
  - **P1:** `React` vs `React Native` and `C` vs `Objective-C` prefix collisions in `schemas/role_catalog.py`.
  - **P2:** Canonical alias verification (`REST APIs` matching `REST API` / `RESTful API` while keeping non-canonical `python3` literal vs `Python`).
  - **P2:** Demonstrated-vs-listed usage classification using the complete **cited** source line/range only.
  - **P2:** Narrow project-only generic structural noun allowlist in `_is_project_title_grounded()` (achievements, certifications, education, and experience remain strictly grounded).

## 3. Current Version Constants & Approved Rubric

| Constant | Value |
|---|---|
| `EXTRACTION_VERSION` | `3.4` |
| `RESUME_PROMPT_VERSION` | `resume-extract-v3.3` |
| `CANDIDATE_SCHEMA_VERSION` | `3.3` |
| `RUBRIC_VERSION` | `role-v1.3` |
| `SCORING_ENGINE_VERSION` | `deterministic-v1.3` |
| `ROLE_CATALOG_VERSION` | `roles-v1.2` |

Approved six-category weights (total **100**; partial custom JDs normalize over **80** skill-only or **75** competency-only applicable points):
- Technical Skill Alignment: **25**
- Relevant Projects & Experience: **25**
- Role-Specific Competencies: **20**
- Demonstrated Impact & Achievements: **15**
- Resume Structure & Clarity: **10**
- Machine Readability: **5**

## 4. Validation Summary

- **Phase 3E `v1.1` benchmark:** `48 / 48` cases passed, `8 / 8` relative invariants passed, `0` cross-role dominance failures, `1.0000` P/R/F1 across all 9 independently annotated dimensions, and bit-for-bit determinism across `PYTHONHASHSEED` values `[7, 42, 2026, 54321, 31415926]`.
- **Historical `v1.0` benchmark (`benchmark_dataset.json`):** Preserved unmodified (`40 / 47` passed, documenting the defects resolved in `v1.1`).
- **Full pytest suite:** `236 passed, 540 warnings` (pre-existing `flask_session` ×3 and `flask_limiter` ×1 warnings only; `0` `WatsonxAPIWarning`).
- **Security / privacy scan:** Zero secrets, runtime sessions, uploads, or unwanted artifacts in checkpoint files.
- **Note on baseline diff-stat:** `static/css/dashboard.css` showed `+136 / -35` vs `HEAD` (from IDE formatting between Phase 3D and Phase 3E, zero semantic CSS edits), explaining the tracked diff change from `2277/391` (Phase 3D) to `2324/424` (Phase 3E/3F).

## 5. Outstanding Non-Blocking P2 Issue (Deliberately Deferred)

**P2 — Cross-role project relevance inflation (`C01_role_backend`):**
A pure Backend synthetic profile (`Python`, `FastAPI`, `PostgreSQL`, `SQL`, `Redis`, `Docker`, `CI/CD`, `Git`) received:
- Backend Developer: **72** (`skills 17/25`, `projects 24/25`, `comps 12/20`)
- DevOps Engineer: **64** (`skills 18/25`, `projects 24/25`, `comps 3/20`)
- Machine Learning Engineer: **61** (`skills 16/25`, `projects 23/25`, `comps 3/20`) — zero ML frameworks
- Data Analyst: **61** (`skills 14/25`, `projects 24/25`, `comps 4/20`) — zero BI/analytics tools

Root cause: `_score_projects_and_experience()` flattens all core skill groups into one set, allowing horizontal foundation skills (`Python`, `SQL`/`PostgreSQL`, `Docker`, `CI/CD`) plus one broadly applicable competency (`testing_quality` / `query_optimization`) to earn `rel_ratio = 0.70–1.00`. No scoring-formula change was authorized during Phase 3E v1.1. **Proposed future design (requires separate approval):** designate defining domain core skill groups in `ROLE_CATALOG` and require at least one defining domain hit for `rel_ratio = 1.00`.

**Preserved diagnostic score-range notices (ranges not widened):**
- `C02_role_frontend`: **60** (diagnostic `[70, 96]`)
- `C05_role_devops`: **63** (diagnostic `[70, 96]`)
- `C07_role_full_stack`: **67** (diagnostic `[74, 98]`, recovered from `10` in `v1.0`)

## 6. Known Limitations

- **No live IBM watsonx.ai extraction-prompt verification** has been executed against `resume-extract-v3.3`.
- **Synthetic benchmark is not production ATS validation** and does not establish real-world accuracy across messy PDFs or live LLM variance.
- **Demographic fairness** has not been assessed by this synthetic benchmark.
- **Per-claim rejection reasons** are not stored structurally in `CandidateProfile` (only aggregate `rejected_claims_count` and `profile_warnings`).
- **Catalog prefix notes:** `SQL`/`SQL Server` and `CSS`/`Tailwind CSS` remain intentional overlaps; single-letter `C`/`R` are excluded from bare `No <skill>.` regexes.
- **Remote CI** (`.github/workflows/ci.yml`: `flake8`, `pytest tests/ -v`, `docker build`) remains **pending** until this commit is authorized for push to GitHub.
