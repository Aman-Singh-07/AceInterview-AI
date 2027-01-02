"""
services/progress_report.py

Deterministic, read-only, zero-cost Evidence-Based Progress Review builder
for AceInterview AI (Phase 7).

Core guarantees:
- Pure read-only aggregation: NEVER mutates session state, official scores,
  problem verification statuses, or roadmap provenance.
- ZERO LLM / external API calls — works completely offline from AI providers.
- NEVER invents composite readiness scores, percentiles, peer rankings,
  historical trends, or zero-filled missing assessments.
- NEVER exposes raw resume text, contact details, session tokens, internal
  file paths, raw source code, hidden tests, or reference solutions.
- Preserves exact provenance for every section and every field:
    * `user_provided` / `self_reported`
    * `resume_derived` (parsed, unauthenticated)
    * `ai_evaluated` (AI ratings + Python rubric math)
    * `ai_static_review` (static analysis ONLY, NOT hidden-test execution)
    * `browser_local_untrusted` (client-side overlay only)
    * `server_verified` (only genuinely validated backend logic;
      explicitly reports server-verified DSA grading as unavailable)
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from schemas.resume_review import (
    PROVENANCE_USER_CORRECTED,
    build_reviewed_facts_snapshot,
    _format_single_fact_line,
)
from services.problem_bank import list_verified_problems
from services.roadmap_planner import build_planner_state, normalize_stored_state
from utils.pii_redactor import redact_coach_pii

REPORT_SCHEMA_VERSION = "1.1"

# Exact allowed statuses for cross-module skill-gap analysis (Workstream 3.7)
GAP_EVIDENCE_AVAILABLE = "Evidence available"
GAP_SELF_REPORTED_STRENGTH = "Self-reported strength"
GAP_IMPROVEMENT_RECOMMENDED = "Improvement recommended"
GAP_NEEDS_FURTHER_ASSESSMENT = "Needs further assessment"
GAP_NOT_ASSESSED = "Not assessed"


def _fmt_epoch_iso(raw_ts: Any) -> Optional[str]:
    if isinstance(raw_ts, bool) or not isinstance(raw_ts, (int, float)) or raw_ts <= 0:
        return None
    try:
        return datetime.fromtimestamp(raw_ts, tz=timezone.utc).isoformat()
    except (OSError, OverflowError, ValueError):
        return None


def _safe_str(raw: Any, limit: int = 240) -> str:
    if not isinstance(raw, str):
        return ""
    cleaned = " ".join(raw.strip().split())
    if not cleaned:
        return ""
    redacted, _ = redact_coach_pii(cleaned)
    return redacted[:limit]


def _clean_str_list(items: Any, limit: int = 12) -> List[str]:
    if not isinstance(items, list):
        return []
    out: List[str] = []
    seen = set()
    for raw in items:
        if not isinstance(raw, str):
            continue
        cleaned = _safe_str(raw, 180)
        if not cleaned or cleaned.lower() == "not found":
            continue
        key = cleaned.lower()
        if key not in seen:
            seen.add(key)
            out.append(cleaned)
        if len(out) >= limit:
            break
    return out


def _extract_skill_categories(candidate_profile: Any) -> Dict[str, List[str]]:
    """Extracts structured skill names ONLY — omits contact details, raw quotes, and PII."""
    if not isinstance(candidate_profile, dict):
        return {}
    buckets = {
        "Programming Languages": "programming_languages",
        "Frameworks & Libraries": "frameworks",
        "Databases": "databases",
        "Cloud & DevOps Tools": "cloud_devops_tools",
    }
    out: Dict[str, List[str]] = {}
    for label, key in buckets.items():
        entries = candidate_profile.get(key)
        if not isinstance(entries, list):
            continue
        names: List[str] = []
        seen = set()
        for entry in entries:
            if isinstance(entry, dict) and isinstance(entry.get("name"), str):
                name = entry["name"].strip()
            elif isinstance(entry, str):
                name = entry.strip()
            else:
                continue
            if name and name.lower() not in seen:
                seen.add(name.lower())
                names.append(name[:60])
        if names:
            out[label] = names[:20]
    return out


def _build_resume_section(summary: Dict[str, Any]) -> Dict[str, Any]:
    status = summary.get("resume_status") or "not_attempted"
    assessment = summary.get("resume_assessment") if isinstance(summary.get("resume_assessment"), dict) else None
    profile = summary.get("candidate_profile") if isinstance(summary.get("candidate_profile"), dict) else None
    has_score = (
        status == "completed"
        and not summary.get("resume_is_fallback")
        and not summary.get("resume_score_is_fallback")
        and summary.get("ats_score") is not None
    )
    has_any_resume = status != "not_attempted" or bool(profile) or bool(summary.get("technical_skills"))

    skill_categories = _extract_skill_categories(profile)
    projects_count = len(profile.get("projects")) if profile and isinstance(profile.get("projects"), list) else None
    if profile and (isinstance(profile.get("professional_experience"), list) or isinstance(profile.get("internships"), list)):
        prof_exp = profile.get("professional_experience") if isinstance(profile.get("professional_experience"), list) else []
        intern_exp = profile.get("internships") if isinstance(profile.get("internships"), list) else []
        experience_count = len(prof_exp) + len(intern_exp)
    elif profile and isinstance(profile.get("experience"), list):
        experience_count = len(profile.get("experience"))
    else:
        experience_count = None
    education_count = len(profile.get("education")) if profile and isinstance(profile.get("education"), list) else None
    certifications_count = len(profile.get("certifications")) if profile and isinstance(profile.get("certifications"), list) else None

    if not has_any_resume:
        return {
            "available": False,
            "status": "not_assessed",
            "status_label": "Not yet uploaded or evaluated",
            "score": None,
            "score_label": None,
            "score_provenance": None,
            "rubric_version": None,
            "scoring_engine_version": None,
            "assessment_mode": None,
            "assessment_confidence": None,
            "authenticity_note": "Resume content is never independently authenticated by the parser.",
            "parsed_skill_categories": {},
            "technical_skills": [],
            "missing_skills": [],
            "strengths": [],
            "improvements": [],
            "coverage_counts": {},
            "limitations": [
                "No resume has been uploaded or analyzed in this session. Missing data is shown as unavailable rather than 0."
            ],
            "last_updated": None,
        }

    limitations: List[str] = [
        "Parsed skills, projects, education, and certifications are resume-reported and not independently authenticated."
    ]
    if assessment:
        limitations.append(
            "Match score is computed by deterministic Python rubric rules over AI-extracted, source-line-verified claims."
        )
    else:
        limitations.append(
            "Structured deterministic assessment breakdown is unavailable for this session entry (legacy or fallback result)."
        )
    if summary.get("resume_is_partial"):
        limitations.append("Resume analysis was partial; some fields may be incomplete.")
    if summary.get("resume_is_fallback") or not has_score:
        limitations.append("No official resume match score is recorded because analysis was incomplete, failed, or used fallback defaults.")

    coverage_counts: Dict[str, int] = {}
    for label, count in (
        ("Projects", projects_count),
        ("Experience Entries", experience_count),
        ("Education Entries", education_count),
        ("Certifications", certifications_count),
    ):
        if count is not None:
            coverage_counts[label] = count

    return {
        "available": True,
        "status": status,
        "status_label": "Completed" if has_score else ("Fallback / Not Scored" if status == "fallback" else status.replace("_", " ").title()),
        "score": summary.get("ats_score") if has_score else None,
        "score_label": "Deterministic Resume Match (0–100)" if has_score else None,
        "score_provenance": "deterministic_over_ai_extraction" if has_score else "not_scored",
        "rubric_version": summary.get("rubric_version"),
        "scoring_engine_version": summary.get("scoring_engine_version"),
        "assessment_mode": assessment.get("assessment_mode") if assessment else None,
        "assessment_confidence": summary.get("assessment_confidence"),
        "authenticity_note": (
            assessment.get("credential_disclaimer")
            if assessment and isinstance(assessment.get("credential_disclaimer"), str)
            else "Certifications, degrees, and achievements are resume-reported and not independently authenticated."
        ),
        "parsed_skill_categories": skill_categories,
        "technical_skills": _clean_str_list(summary.get("technical_skills"), 20),
        "missing_skills": _clean_str_list(summary.get("missing_skills"), 20),
        "strengths": _clean_str_list(summary.get("strengths"), 8),
        "improvements": _clean_str_list(summary.get("improvements"), 8),
        "coverage_counts": coverage_counts,
        "limitations": limitations,
        "last_updated": None,
    }


def _build_interview_section(
    summary: Dict[str, Any],
    interview_results: Optional[List[Any]],
    interview_questions: Optional[List[Any]],
) -> Dict[str, Any]:
    status = summary.get("interview_status") or "not_attempted"
    meta = summary.get("interview_metadata") if isinstance(summary.get("interview_metadata"), dict) else {}
    raw_results = interview_results if isinstance(interview_results, list) else []
    raw_questions = interview_questions if isinstance(interview_questions, list) else []

    has_official_score = (
        status == "completed"
        and not summary.get("interview_is_provisional")
        and summary.get("interview_score") is not None
    )
    attempts_count = len(raw_results)

    categories: List[str] = []
    seen_cat = set()
    for q in raw_questions:
        if isinstance(q, dict) and isinstance(q.get("category"), str):
            c = q["category"].strip()
            if c and c.lower() not in seen_cat:
                seen_cat.add(c.lower())
                categories.append(c)

    strengths: List[str] = []
    weaknesses: List[str] = []
    tips: List[str] = []
    valid_eval_count = 0
    fallback_eval_count = 0

    for entry in raw_results:
        if not isinstance(entry, dict):
            continue
        if entry.get("is_fallback") or entry.get("score_is_fallback"):
            fallback_eval_count += 1
            continue
        valid_eval_count += 1
        fb = entry.get("feedback") if isinstance(entry.get("feedback"), dict) else {}
        strengths.extend(_clean_str_list(fb.get("strengths"), 4))
        weaknesses.extend(_clean_str_list(fb.get("weaknesses"), 4))
        if isinstance(fb.get("interview_tip"), str) and fb["interview_tip"].strip():
            tips.append(" ".join(fb["interview_tip"].strip().split())[:220])

    # Deduplicate while preserving order
    strengths = _clean_str_list(strengths, 8)
    weaknesses = _clean_str_list(weaknesses, 8)
    tips = _clean_str_list(tips, 6)

    has_any = has_official_score or attempts_count > 0 or status != "not_attempted"
    if not has_any:
        return {
            "available": False,
            "status": "not_assessed",
            "status_label": "Not yet attempted",
            "score": None,
            "score_label": None,
            "score_provenance": None,
            "rubric_version": None,
            "attempts_recorded": 0,
            "valid_evaluations": 0,
            "fallback_evaluations": 0,
            "categories_assessed": [],
            "strengths": [],
            "weaknesses": [],
            "communication_tips": [],
            "limitations": [
                "No mock interview has been attempted in this session. Missing data is shown as unavailable rather than 0."
            ],
            "last_updated": None,
        }

    limitations = [
        "Mock interview scores are derived from AI-generated per-dimension rubric ratings aggregated deterministically by Python (interview-rubric-v1.0). They are advisory, not an employer-verified assessment."
    ]
    if summary.get("interview_is_provisional"):
        limitations.append("This session used fallback/partial generated questions and is provisional — not an official score.")
    if fallback_eval_count > 0:
        limitations.append(f"{fallback_eval_count} answer evaluation(s) fell back or could not be scored and are excluded from strengths/weaknesses.")
    if not raw_results and has_official_score:
        limitations.append("Detailed per-answer transcript feedback is not present in this session record.")

    return {
        "available": True,
        "status": status,
        "status_label": "Completed" if has_official_score else ("Provisional (Practice Only)" if summary.get("interview_is_provisional") else status.replace("_", " ").title()),
        "score": summary.get("interview_score") if has_official_score else None,
        "score_label": "AI-Evaluated Rubric Average (0–100)" if has_official_score else None,
        "score_provenance": "ai_evaluated" if has_official_score else "not_scored",
        "rubric_version": "interview-rubric-v1.0",
        "attempts_recorded": attempts_count,
        "valid_evaluations": valid_eval_count,
        "fallback_evaluations": fallback_eval_count,
        "categories_assessed": categories,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "communication_tips": tips,
        "limitations": limitations,
        "last_updated": _fmt_epoch_iso(meta.get("completed_at") or meta.get("started_at")),
    }


def _build_coding_section(
    summary: Dict[str, Any],
    active_problem: Optional[Dict[str, Any]],
    last_review: Optional[Dict[str, Any]],
    last_language: Optional[str],
    verified_problems: List[Dict[str, Any]],
) -> Dict[str, Any]:
    status = summary.get("coding_status") or "not_attempted"
    meta = summary.get("coding_metadata") if isinstance(summary.get("coding_metadata"), dict) else {}
    has_score = (
        status == "completed"
        and not summary.get("coding_is_provisional")
        and summary.get("coding_score") is not None
    )
    prob = active_problem if isinstance(active_problem, dict) else {}
    rev = last_review if isinstance(last_review, dict) else {}

    axis_scores: Dict[str, int] = {}
    if has_score and rev and not rev.get("is_fallback") and not rev.get("score_is_fallback"):
        for label, key in (
            ("Logic (0–40)", "logic_score"),
            ("Syntax (0–20)", "syntax_score"),
            ("Readability (0–15)", "readability_score"),
            ("Complexity (0–15)", "complexity_score"),
            ("Edge Cases (0–10)", "edge_cases_score"),
        ):
            val = rev.get(key)
            if isinstance(val, int) and not isinstance(val, bool) and 0 <= val <= 40:
                axis_scores[label] = val

    prob_provenance = meta.get("provenance") or prob.get("provenance")
    prob_title = prob.get("title") if isinstance(prob.get("title"), str) else None
    has_review = bool(prob_title or has_score or status != "not_attempted")

    return {
        "problem_bank_coverage": {
            "total_verified_problems": len(verified_problems),
            "topics_covered": sorted({t for p in verified_problems for t in p.get("topics", [])}),
            "uncovered_future_topics": ["Trees & Recursion", "Heaps & Priority Queues", "Greedy & Backtracking"],
            "note": "Problem bank verification certifies original specifications and curated public tests — not tamper-proof grading of submissions.",
        },
        "server_verified_dsa_assessment": {
            "available": False,
            "label": "Server-verified DSA assessment: Not available",
            "note": "No server-side hidden-test sandbox execution is implemented in this version.",
        },
        "ai_static_review": {
            "available": has_review,
            "status": status,
            "status_label": "Completed (Static Review)" if has_score else ("Provisional (Fallback Problem)" if summary.get("coding_is_provisional") else status.replace("_", " ").title()),
            "score": summary.get("coding_score") if has_score else None,
            "score_label": "AI Static Code Review (0–100, NOT executed)" if has_score else None,
            "score_provenance": "ai_static_review" if has_score else "not_scored",
            "problem_title": prob_title,
            "problem_provenance": prob_provenance,
            "language": last_language if isinstance(last_language, str) else None,
            "axis_scores": axis_scores,
            "time_complexity_note": rev.get("time_complexity") if has_score and isinstance(rev.get("time_complexity"), str) else None,
            "space_complexity_note": rev.get("space_complexity") if has_score and isinstance(rev.get("space_complexity"), str) else None,
            "improvements": _clean_str_list(rev.get("improvements"), 6) if has_score else [],
            "last_updated": _fmt_epoch_iso(meta.get("submitted_at") or meta.get("started_at")),
        },
        "browser_local_practice": {
            "provenance": "browser_local_untrusted",
            "label": "Browser-local practice — untrusted",
            "note": (
                "Client-side execution results (e.g., 7/7 in JS/Python/C++/Java) are populated in the browser from local storage for personal review only. "
                "They are untrusted, never indicate mastery, and never modify server-side scores."
            ),
            "server_trusted": False,
        },
        "limitations": [
            "AI static code review inspects source code text without executing it against hidden tests.",
            "Raw submitted source code is intentionally omitted from this report to minimize sensitive data exposure.",
            "Curated reference solutions and hidden test cases are never exposed.",
        ],
    }


def _build_skill_gap_analysis(
    resume_sec: Dict[str, Any],
    interview_sec: Dict[str, Any],
    planner_state: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """
    Deterministic cross-module skill-gap table.
    Never treats missing assessment evidence as proof that a candidate lacks a skill.
    """
    rows: List[Dict[str, Any]] = []
    seen = set()

    dsa_by_topic = {it["title"].lower(): it for it in planner_state["dsa_roadmap"]}
    profile = planner_state["profile"]
    track_label = profile["target_track_label"]

    def find_problem(skill_name: str) -> Optional[str]:
        low = skill_name.lower()
        for it in planner_state["dsa_roadmap"]:
            if low in it["search_text"].lower() and it.get("recommended_problems"):
                p = it["recommended_problems"][0]
                return f"{p['title']} ({p['problem_id']})"
        return None

    def add_row(skill: str, status: str, evidence: str, source: str, why: str, activity: str, problem: Optional[str]):
        key = skill.strip().lower()
        if not key or key in seen:
            return
        seen.add(key)
        rows.append({
            "skill": skill.strip(),
            "status": status,
            "evidence": evidence,
            "source": source,
            "why_it_matters": why,
            "suggested_activity": activity,
            "verified_problem": problem,
        })

    # 1. Resume-reported missing skills -> Improvement recommended
    for gap in resume_sec.get("missing_skills", [])[:6]:
        prob = find_problem(gap)
        add_row(
            gap,
            GAP_IMPROVEMENT_RECOMMENDED,
            f"Listed as missing or underrepresented in analyzed resume for {track_label}.",
            "Resume analysis (deterministic over AI extraction)",
            f"Relevant to the active {track_label} preparation focus.",
            f"Review core concepts and practice concrete examples related to {gap}.",
            prob,
        )

    # 2. User-declared weak topics -> Improvement recommended (user-provided)
    for weak in profile.get("user_weak_topics", [])[:6]:
        prob = find_problem(weak)
        add_row(
            weak,
            GAP_IMPROVEMENT_RECOMMENDED,
            "Flagged directly by the user as a difficult topic.",
            "User-provided planner preference",
            f"Targeted focus area chosen for {track_label}.",
            f"Work through prerequisite topics first, then mark progress manually in Study Plan.",
            prob,
        )

    # 3. Roadmap topics explicitly marked needs_revision
    for it in planner_state["dsa_roadmap"]:
        if it["status"] == "needs_revision":
            prob = f"{it['recommended_problems'][0]['title']} ({it['recommended_problems'][0]['problem_id']})" if it.get("recommended_problems") else None
            add_row(
                it["title"],
                GAP_IMPROVEMENT_RECOMMENDED,
                "Marked 'Needs revision' in your Study Plan.",
                "Self-reported roadmap progress",
                it["why_it_matters"],
                it["recommended_next_action"],
                prob,
            )

    # 4. User-declared strengths -> Self-reported strength
    for st in profile.get("user_strengths", [])[:4]:
        add_row(
            st,
            GAP_SELF_REPORTED_STRENGTH,
            "Declared as a strength in your preparation profile (not independently verified).",
            "User-provided planner preference",
            f"Supports readiness discussions in {track_label}.",
            "Keep sharp with occasional revision problems.",
            find_problem(st),
        )

    # 5. Resume-derived technical skills -> Evidence available (parsed, unauthenticated)
    for sk in resume_sec.get("technical_skills", [])[:5]:
        add_row(
            sk,
            GAP_EVIDENCE_AVAILABLE,
            "Extracted from uploaded resume (resume-reported, not independently authenticated).",
            "Resume analysis (parsed)",
            f"Provides baseline background relevant to {track_label}.",
            "Validate with timed explanation practice or interview walkthroughs.",
            find_problem(sk),
        )

    # 6. Missing assessments -> Needs further assessment / Not assessed (NEVER claimed weak!)
    if not interview_sec["available"]:
        add_row(
            "Technical & Behavioral Explanation",
            GAP_NOT_ASSESSED,
            "No mock interview completed in this session — absence of evidence does not indicate weakness.",
            "Not assessed",
            f"Clear explanation of trade-offs matters across {track_label} interviews.",
            "Complete a mock interview session when ready to collect AI-evaluated rubric feedback.",
            None,
        )
    if not resume_sec["available"]:
        add_row(
            "Resume Alignment",
            GAP_NOT_ASSESSED,
            "No resume uploaded or evaluated in this session.",
            "Not assessed",
            "Aligning projects and skills to your target role helps guide focused preparation.",
            "Upload a PDF resume on /upload to generate deterministic role-match feedback.",
            None,
        )
    for future_key in ("trees & recursion", "heaps & priority queues", "greedy & backtracking"):
        node = dsa_by_topic.get(future_key)
        if node and node["status"] == "not_started":
            add_row(
                node["title"],
                GAP_NEEDS_FURTHER_ASSESSMENT,
                "0 curated verified exercises exist in the current 12-problem bank for this topic.",
                "Problem bank coverage",
                node["why_it_matters"],
                "Practice externally and update self-reported status manually in the Preparation Workspace (/roadmap#study-planner).",
                None,
            )

    return rows[:16]


def _build_provenance_matrix() -> List[Dict[str, str]]:
    """Explicit code-grounded provenance reference table (Workstream 1 & 2)."""
    return [
        {"field": "Target track, language, level, hours, strengths/weaknesses", "source": "session['planner_state'].profile", "generation": "Direct user input", "trust": "User-provided", "limitation": "Session-scoped (24 h absolute lifetime from creation/reset; activity does not extend this deadline)."},
        {"field": "Parsed skills, project/education/experience counts", "source": "session['candidate_profile'] / technical_skills", "generation": "AI extraction + source-line checks", "trust": "Resume-derived (unauthenticated)", "limitation": "Not independently verified credentials."},
        {"field": "Resume Match (0–100)", "source": "session['ats_score'] / resume_assessment", "generation": "Deterministic Python rubric over verified claims", "trust": "Server-validated formula", "limitation": "Depends on resume text and extraction completeness."},
        {"field": "Mock Interview (0–100) & feedback", "source": "session['interview_score'] / interview_results", "generation": "AI dimension ratings + Python rubric math", "trust": "AI-generated evaluation", "limitation": "Advisory only; not employer-verified."},
        {"field": "Coding Static Review (0–100) & axes", "source": "session['coding_score'] / last_review", "generation": "LLM static code review", "trust": "AI static review", "limitation": "Code is NOT executed against hidden tests."},
        {"field": "Browser-local practice runs (e.g., 7/7)", "source": "localStorage['ace_practice_history_v1']", "generation": "Browser Web Worker execution", "trust": "Browser-local practice — untrusted", "limitation": "Client-side; never modifies official scores."},
        {"field": "Server-verified DSA assessment", "source": "None", "generation": "Not implemented", "trust": "Not available", "limitation": "No server-side sandboxed execution."},
        {"field": "DSA roadmap & career-track completion", "source": "session['planner_state'].progress", "generation": "Manual user status update", "trust": "Self-reported", "limitation": "Not demonstrated proficiency; expires after 24 h absolute session lifetime."},
    ]


def _build_resume_fact_review_summary(
    summary: Dict[str, Any],
    resume_fact_corrections: Optional[Dict[str, Any]],
    resume_facts_confirmed: bool,
) -> Dict[str, Any]:
    """Summarizes Phase 9C-C fact-review provenance without marking user edits verified."""
    profile = summary.get("candidate_profile") if isinstance(summary.get("candidate_profile"), dict) else None
    snap = build_reviewed_facts_snapshot(
        profile,
        resume_fact_corrections if isinstance(resume_fact_corrections, dict) else None,
        confirmed=bool(resume_facts_confirmed),
    )
    extracted_items: List[str] = []
    corrected_items: List[str] = []
    for sec, items in (snap.get("sections") or {}).items():
        sec_label = (snap.get("section_labels") or {}).get(sec, sec)
        for item in items:
            if item.get("is_removed"):
                orig = item.get("original") or {}
                line = _safe_str(_format_single_fact_line(sec, orig), 140)
                if line and len(corrected_items) < 12:
                    corrected_items.append(f"{sec_label}: {line} (excluded)")
                continue
            cur = item.get("current") or {}
            line = _safe_str(_format_single_fact_line(sec, cur), 140)
            if not line:
                continue
            if item.get("provenance") == PROVENANCE_USER_CORRECTED:
                tag = "added" if item.get("is_added") else "edited"
                if len(corrected_items) < 12:
                    corrected_items.append(f"{sec_label}: {line} ({tag})")
            else:
                if len(extracted_items) < 12:
                    extracted_items.append(f"{sec_label}: {line}")

    return {
        "has_profile": bool(snap.get("has_profile")),
        "has_corrections": bool(snap.get("has_corrections")),
        "confirmed": bool(resume_facts_confirmed),
        "counts": dict(snap.get("counts") or {}),
        "extracted_items": extracted_items,
        "user_corrected_items": corrected_items,
        "score_recalculated": False,
        "note": (
            "User-corrected facts are labeled 'Edited by you' and are not independently verified. "
            "Edits do not recalculate the deterministic ATS score."
        ),
    }


def _build_split_interview_sections(
    interview_results: Optional[List[Any]],
    interview_questions: Optional[List[Any]],
) -> Dict[str, Dict[str, Any]]:
    """Splits answered interview results cleanly into HR and Technical evaluations (no raw transcripts)."""
    raw_results = interview_results if isinstance(interview_results, list) else []
    raw_questions = interview_questions if isinstance(interview_questions, list) else []
    q_lookup: Dict[int, Dict[str, Any]] = {}
    for idx, q in enumerate(raw_questions):
        if isinstance(q, dict):
            q_lookup[idx] = q

    buckets: Dict[str, List[Dict[str, Any]]] = {"HR": [], "Technical": []}
    valid_counts = {"HR": 0, "Technical": 0}
    fallback_counts = {"HR": 0, "Technical": 0}

    for pos, entry in enumerate(raw_results):
        if not isinstance(entry, dict):
            continue
        raw_idx = entry.get("question_index")
        q_idx = raw_idx if isinstance(raw_idx, int) and not isinstance(raw_idx, bool) and raw_idx >= 0 else pos
        q_meta = q_lookup.get(q_idx, {})
        fb = entry.get("feedback") if isinstance(entry.get("feedback"), dict) else {}

        cat_raw = str(q_meta.get("category") or fb.get("rubric_type") or "Technical").strip()
        cat = "HR" if cat_raw.upper() == "HR" else "Technical"
        is_fb = bool(entry.get("is_fallback") or entry.get("score_is_fallback") or fb.get("is_fallback") or fb.get("score_is_fallback"))
        if is_fb:
            fallback_counts[cat] += 1
        else:
            valid_counts[cat] += 1

        dims_out: List[Dict[str, Any]] = []
        for d in (fb.get("dimensions") or []):
            if not isinstance(d, dict):
                continue
            dims_out.append({
                "key": str(d.get("key") or ""),
                "label": _safe_str(d.get("label") or d.get("key") or "", 80),
                "weight": d.get("weight"),
                "applicable": bool(d.get("applicable", True)),
                "rating": d.get("rating") if isinstance(d.get("rating"), int) and not isinstance(d.get("rating"), bool) else None,
                "rationale": _safe_str(d.get("rationale") or d.get("non_applicable_reason") or "", 200),
            })

        study_out: List[Dict[str, str]] = []
        for st in (fb.get("study_next") or [])[:3]:
            if not isinstance(st, dict):
                continue
            topic = _safe_str(st.get("topic") or "", 120)
            if not topic:
                continue
            study_out.append({
                "topic": topic,
                "reason": _safe_str(st.get("reason") or "", 200),
                "kind": str(st.get("kind") or "additional_practice"),
                "source": str(st.get("source") or "ai_evaluation"),
            })

        score_val = fb.get("score")
        safe_score = (
            score_val
            if (not is_fb and isinstance(score_val, (int, float)) and not isinstance(score_val, bool))
            else None
        )
        buckets[cat].append({
            "question_index": q_idx,
            "question": _safe_str(entry.get("question") or q_meta.get("question") or "", 300),
            "difficulty": _safe_str(q_meta.get("difficulty") or "", 20) or None,
            "score": safe_score,
            "is_fallback": is_fb,
            "evaluation_status": str(fb.get("evaluation_status") or ("fallback" if is_fb else "valid")),
            "dimensions": dims_out,
            "strengths": _clean_str_list(fb.get("strengths"), 4),
            "weaknesses": _clean_str_list(fb.get("weaknesses"), 4),
            "interview_tip": _safe_str(fb.get("interview_tip") or "", 220) or None,
            "study_next": study_out,
            "study_next_status": str(fb.get("study_next_status") or ("unavailable" if is_fb else ("available" if study_out else "not_needed"))),
        })

    def _pack(cat: str) -> Dict[str, Any]:
        qs = sorted(buckets[cat], key=lambda item: item["question_index"])
        total_configured = sum(
            1 for q in raw_questions
            if isinstance(q, dict) and ("HR" if str(q.get("category") or "").strip().upper() == "HR" else "Technical") == cat
        )
        unanswered = max(0, total_configured - len(qs)) if total_configured else 0
        return {
            "category": cat,
            "available": len(qs) > 0,
            "answered_count": len(qs),
            "unanswered_count": unanswered,
            "valid_count": valid_counts[cat],
            "fallback_count": fallback_counts[cat],
            "questions": qs,
        }

    return {"hr_interview": _pack("HR"), "technical_interview": _pack("Technical")}


def _build_unassessed_and_skipped(
    official_stages: Dict[str, Any],
    hr_interview: Dict[str, Any],
    technical_interview: Dict[str, Any],
) -> List[Dict[str, str]]:
    """Explicitly lists not-started, skipped, incomplete, fallback, provisional, and unavailable areas."""
    items: List[Dict[str, str]] = []
    stage_notes = (
        ("Resume Analysis", official_stages["resume_status"], official_stages["ats_score"], "No resume score recorded; unassessed content is never scored as zero."),
        ("Mock Interview", official_stages["interview_status"], official_stages["interview_score"], "No official interview score recorded; unanswered or skipped questions are not failures."),
        ("Coding Assessment (AI Static Review)", official_stages["coding_status"], official_stages["coding_score"], "No official static-review score recorded."),
    )
    for label, st, score, note in stage_notes:
        if score is not None:
            continue
        items.append({
            "stage": label,
            "status": st,
            "status_label": (
                "Fallback / Not Scored" if st == "fallback"
                else ("Provisional (Practice Only)" if st == "provisional"
                      else ("Skipped / Not Started" if st == "not_attempted" else st.replace("_", " ").title()))
            ),
            "note": note,
        })

    if official_stages["readiness"] is None:
        rm_st = official_stages["roadmap_status"]
        rm_label = (
            "Outdated (Re-generate Roadmap)" if official_stages["roadmap_stale"]
            else ("Fallback / Not Scored" if (rm_st == "fallback" or official_stages["roadmap_is_fallback"])
                  else ("Not Generated" if rm_st == "not_attempted" else rm_st.replace("_", " ").title()))
        )
        items.append({
            "stage": "AI 90-Day Roadmap",
            "status": "stale" if official_stages["roadmap_stale"] else rm_st,
            "status_label": rm_label,
            "note": "An up-to-date AI 90-day roadmap has not been generated yet.",
        })

    if not hr_interview["available"]:
        items.append({
            "stage": "HR & Behavioral Interview Questions",
            "status": "not_attempted",
            "status_label": "Not Attempted",
            "note": "No HR interview questions were answered in this session.",
        })
    if not technical_interview["available"]:
        items.append({
            "stage": "Technical Interview Questions",
            "status": "not_attempted",
            "status_label": "Not Attempted",
            "note": "No Technical interview questions were answered in this session.",
        })
    items.append({
        "stage": "Server-Verified DSA Grading",
        "status": "unavailable",
        "status_label": "Unavailable",
        "note": "Server-side hidden-test sandbox execution is not implemented in this version.",
    })
    return items


def build_progress_report(
    assessment_summary: Optional[Dict[str, Any]],
    raw_planner_state: Optional[Dict[str, Any]],
    *,
    interview_results: Optional[List[Any]] = None,
    interview_questions: Optional[List[Any]] = None,
    active_problem: Optional[Dict[str, Any]] = None,
    last_review: Optional[Dict[str, Any]] = None,
    last_language: Optional[str] = None,
    resume_fact_corrections: Optional[Dict[str, Any]] = None,
    resume_facts_confirmed: bool = False,
    roadmap_data: Optional[Dict[str, Any]] = None,
    has_resume: Optional[bool] = None,
    problems_dir: Optional[str] = None,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Pure, deterministic, read-only assembly of the Phase 7 Progress Review report.
    """
    summary = dict(assessment_summary) if isinstance(assessment_summary, dict) else {}
    stored_planner = normalize_stored_state(raw_planner_state)
    ts_now = now_utc or datetime.now(timezone.utc)

    planner_state = build_planner_state(
        stored_planner,
        summary,
        today=ts_now.date(),
        problems_dir=problems_dir,
    )
    listing = (
        list_verified_problems(problems_dir=problems_dir)
        if problems_dir is not None
        else list_verified_problems()
    )
    verified_problems = listing.get("problems", [])

    resume_sec = _build_resume_section(summary)
    interview_sec = _build_interview_section(summary, interview_results, interview_questions)
    coding_sec = _build_coding_section(summary, active_problem, last_review, last_language, verified_problems)

    prof = planner_state["profile"]
    dsa_items = planner_state["dsa_roadmap"]
    track = planner_state["career_track"]
    wp = planner_state["weekly_plan"]

    unassessed_areas: List[str] = []
    if not resume_sec["available"]:
        unassessed_areas.append("Resume evaluation")
    if not interview_sec["available"]:
        unassessed_areas.append("Mock interview evaluation")
    if not coding_sec["ai_static_review"]["available"]:
        unassessed_areas.append("AI static code review")
    unassessed_areas.append("Server-verified DSA grading (unavailable in this version)")

    evidence_coverage = {
        "resume_evaluated": resume_sec["available"] and resume_sec["score"] is not None,
        "interview_evaluated": interview_sec["available"] and interview_sec["score"] is not None,
        "coding_static_reviewed": coding_sec["ai_static_review"]["available"] and coding_sec["ai_static_review"]["score"] is not None,
        "server_verified_dsa": False,
        "planner_customized": bool(stored_planner.get("profile") or stored_planner.get("progress")),
        "unassessed_areas": unassessed_areas,
    }

    # Executive summary — every bullet traceable to a concrete source (no fluff / no guarantees)
    exec_strengths: List[Dict[str, str]] = []
    if resume_sec["strengths"]:
        exec_strengths.append({"text": "; ".join(resume_sec["strengths"][:3]), "source": "Resume analysis (parsed/AI summary)"})
    if interview_sec["strengths"]:
        exec_strengths.append({"text": "; ".join(interview_sec["strengths"][:3]), "source": "Mock interview (AI-evaluated rubric)"})
    if prof["user_strengths"]:
        exec_strengths.append({"text": ", ".join(prof["user_strengths"][:4]), "source": "User-provided self-declared strengths"})

    exec_gaps: List[Dict[str, str]] = []
    if resume_sec["missing_skills"]:
        exec_gaps.append({"text": ", ".join(resume_sec["missing_skills"][:4]), "source": "Resume analysis missing/underrepresented skills"})
    if interview_sec["weaknesses"]:
        exec_gaps.append({"text": "; ".join(interview_sec["weaknesses"][:3]), "source": "Mock interview (AI-evaluated rubric)"})
    if prof["user_weak_topics"]:
        exec_gaps.append({"text": ", ".join(prof["user_weak_topics"][:4]), "source": "User-provided difficult topics"})

    completed_activities: List[Dict[str, str]] = []
    if resume_sec["score"] is not None:
        completed_activities.append({"text": f"Resume match analysis completed ({resume_sec['score']}/100)", "source": "Deterministic over AI extraction"})
    if interview_sec["score"] is not None:
        completed_activities.append({"text": f"Mock interview completed ({interview_sec['score']}/100)", "source": "AI-evaluated rubric"})
    if coding_sec["ai_static_review"]["score"] is not None:
        completed_activities.append({"text": f"Coding static review completed ({coding_sec['ai_static_review']['score']}/100, not executed)", "source": "AI static review"})
    dsa_done = planner_state["progress_summary"]["dsa_self_reported_complete"]
    track_done = planner_state["progress_summary"]["track_self_reported_complete"]
    if dsa_done or track_done:
        completed_activities.append({"text": f"Study Plan self-reported completions: {dsa_done} DSA, {track_done} career-track", "source": "Self-reported"})

    skill_gaps = _build_skill_gap_analysis(resume_sec, interview_sec, planner_state)
    action_plan = [
        {
            "title": rec["title"],
            "what_to_do": rec["recommended_next_action"],
            "why": rec["reason"],
            "signals": rec["signals"],
            "estimated_hours": rec["estimated_hours"],
            "problems": rec.get("recommended_problems", []),
            "blocked_by_prerequisites": rec["blocked_by_prerequisites"],
        }
        for rec in planner_state["recommendations"]["top_next_actions"]
    ]

    roadmap_status = summary.get("roadmap_status") or "not_attempted"
    roadmap_stale = bool(summary.get("roadmap_stale", False))
    roadmap_is_fallback = bool(summary.get("roadmap_is_fallback", False))
    valid_readiness = (
        summary.get("overall_readiness")
        if (
            roadmap_status == "completed"
            and not roadmap_stale
            and not roadmap_is_fallback
            and summary.get("overall_readiness") is not None
        )
        else None
    )
    unassessed_stages: List[str] = []
    if summary.get("ats_score") is None:
        unassessed_stages.append("Resume Analysis")
    if summary.get("interview_score") is None:
        unassessed_stages.append("Mock Interview")
    if summary.get("coding_score") is None:
        unassessed_stages.append("Coding Assessment")
    completed_stage_count = 3 - len(unassessed_stages)

    has_resume_flag = (
        bool(has_resume)
        if has_resume is not None
        else (summary.get("resume_status") not in (None, "not_attempted"))
    )
    display_role = (
        summary.get("target_role")
        if has_resume_flag and summary.get("target_role")
        else ((summary.get("interview_metadata") or {}).get("interview_role") or "Not specified yet")
    )
    valid_rm_dict = roadmap_data if (valid_readiness is not None and isinstance(roadmap_data, dict)) else None
    official_stages = {
        "role": display_role,
        "has_any_assessment": completed_stage_count > 0,
        "completed_stage_count": completed_stage_count,
        "unassessed_stages": unassessed_stages,
        "is_partial_report": bool(unassessed_stages or valid_readiness is None),
        "ats_score": summary.get("ats_score"),
        "resume_status": summary.get("resume_status") or "not_attempted",
        "resume_is_partial": bool(summary.get("resume_is_partial", False)),
        "resume_predicted_interview_score": summary.get("resume_predicted_interview_score"),
        "interview_score": summary.get("interview_score"),
        "interview_status": summary.get("interview_status") or "not_attempted",
        "interview_is_partial": bool(summary.get("interview_is_partial", False)),
        "coding_score": summary.get("coding_score"),
        "coding_status": summary.get("coding_status") or "not_attempted",
        "coding_is_partial": bool(summary.get("coding_is_partial", False)),
        "deterministic_aggregate_score": summary.get("deterministic_aggregate_score"),
        "readiness": valid_readiness,
        "roadmap_status": roadmap_status,
        "roadmap_stale": roadmap_stale,
        "roadmap_is_fallback": roadmap_is_fallback,
        "roadmap_summary": _safe_str(valid_rm_dict.get("summary") or "", 420) if valid_rm_dict else None,
        "roadmap_priority_skills": _clean_str_list(valid_rm_dict.get("priority_skills"), 10) if valid_rm_dict else [],
    }

    split_interviews = _build_split_interview_sections(interview_results, interview_questions)
    resume_fact_review = _build_resume_fact_review_summary(
        summary, resume_fact_corrections, resume_facts_confirmed,
    )
    unassessed_and_skipped = _build_unassessed_and_skipped(
        official_stages,
        split_interviews["hr_interview"],
        split_interviews["technical_interview"],
    )

    roadmap_sec = {
        "track_label": track["label"],
        "track_id": track["id"],
        "dsa_total": planner_state["progress_summary"]["dsa_total"],
        "dsa_self_reported_complete": dsa_done,
        "dsa_in_progress": [x["title"] for x in dsa_items if x["status"] == "in_progress"],
        "dsa_needs_revision": [x["title"] for x in dsa_items if x["status"] == "needs_revision"],
        "dsa_completed": [x["title"] for x in dsa_items if x["status"] == "self_reported_complete"],
        "topics_without_verified_exercises": [
            x["title"] for x in dsa_items if x["coverage_status"] == "insufficient_bank_coverage"
        ],
        "track_total": planner_state["progress_summary"]["track_total"],
        "track_self_reported_complete": track_done,
        "weekly_hours_configured": wp["weekly_hours_configured"],
        "weekly_allocated_minutes": wp["allocated_minutes"],
        "weekly_budget_minutes": wp["budget_minutes"],
        "intensity": wp["intensity"],
        "upcoming_milestones": wp["upcoming_milestones"],
        "has_valid_ai_roadmap": valid_readiness is not None,
        "ai_summary": official_stages["roadmap_summary"],
        "ai_priority_skills": official_stages["roadmap_priority_skills"],
        "provenance": "self_reported",
        "expiration_disclosure": (
            "Planner state is stored in your server session (absolute 24-hour lifetime from creation or reset; activity does not extend this deadline) "
            "and does not synchronize across devices or retain permanent historical snapshots."
        ),
        "last_updated": stored_planner.get("updated_at"),
    }

    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "report_title": "AceInterview AI — Evidence-Based Preparation Progress Review",
        "generated_at": ts_now.isoformat(),
        "generated_by": "deterministic_report_builder_v1",
        "ai_provider_called": False,
        "zero_cost": True,
        "is_certified": False,
        "is_digitally_signed": False,
        "composite_readiness_score": None,
        "percentile_ranking": None,
        "freshness": {
            "is_live_snapshot": True,
            "persists_historical_trends": False,
            "note": (
                "This report reflects the currently available session state and is NOT an immutable historical snapshot. "
                "Previous session runs are not retained for trend comparisons."
            ),
            "section_last_updated": {
                "resume": resume_sec["last_updated"],
                "interview": interview_sec["last_updated"],
                "coding_static_review": coding_sec["ai_static_review"]["last_updated"],
                "planner": roadmap_sec["last_updated"],
            },
        },
        "overview": {
            "target_track": prof["target_track_label"],
            "target_track_source": prof["field_provenance"]["target_track"],
            "primary_language": prof["primary_language"],
            "experience_level": prof["experience_level"],
            "evidence_coverage": evidence_coverage,
        },
        "official_stages": official_stages,
        "resume_fact_review": resume_fact_review,
        "executive_summary": {
            "strengths": exec_strengths,
            "gaps": exec_gaps,
            "completed_activities": completed_activities,
            "limitations": [
                "No arbitrary composite readiness score is calculated from disparate assessment scales.",
                "Server-verified DSA code execution is not available in this version.",
                "AI-generated evaluations and resume-parsed credentials are advisory, not employer-verified assessments.",
            ],
            "top_next_steps": [a["title"] for a in action_plan],
            "guarantees_disclaimer": "This preparation review makes no placement, salary, or job-readiness guarantees.",
        },
        "resume_evaluation": resume_sec,
        "interview_evaluation": interview_sec,
        "hr_interview": split_interviews["hr_interview"],
        "technical_interview": split_interviews["technical_interview"],
        "coding_and_dsa": coding_sec,
        "roadmap_progress": roadmap_sec,
        "skill_gap_analysis": skill_gaps,
        "unassessed_and_skipped": unassessed_and_skipped,
        "action_plan": action_plan,
        "provenance_matrix": _build_provenance_matrix(),
    }
