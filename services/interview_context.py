"""
services/interview_context.py

Pure, zero-AI Phase 4C interview context adapter (INT-05).

Transforms verified Phase 3 `CandidateProfile` and `ResumeAssessmentResult`
session payloads into a compact, redacted, evidence-grounded `InterviewContext`
without duplicating the full resume profile, inventing experience, upgrading
`listed` skills to `demonstrated`, or calling external services.
"""

import json
import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from schemas.interview import (
    INTERVIEW_CONTEXT_VERSION,
    MAX_ROLE_LENGTH,
    InterviewContext,
    InterviewContextCompetency,
    InterviewContextExperience,
    InterviewContextJDAlignment,
    InterviewContextProject,
    InterviewContextRequirement,
    InterviewContextSkill,
    InterviewContextSnapshot,
    InterviewDifficulty,
    InterviewType,
)
from utils.pii_redactor import redact_contact_pii
from schemas.resume_review import (
    PROVENANCE_RESUME_EXTRACTED,
    PROVENANCE_USER_CORRECTED,
    SKILL_BUCKETS,
)

MAX_SKILLS_PER_GROUP = 8
MAX_PROJECTS = 4
MAX_EXPERIENCES = 4
MAX_COMPETENCIES = 6
MAX_USER_NOTES = 6
MAX_REQUIREMENTS_PER_BUCKET = 6
MAX_UNSUPPORTED_DIMENSIONS = 6
MAX_TECHS_PER_ENTRY = 8
MAX_EXCERPT_LEN = 180
MAX_SERIALIZED_CONTEXT_BYTES = 6000

_RESUME_REF_RE = re.compile(r"^L([1-9]\d*)(?:-L([1-9]\d*))?$")
_VALID_EXPERIENCE_LEVELS = frozenset({
    "entry_level", "student", "fresher", "junior", "mid", "mid_level",
    "senior", "lead", "principal", "staff", "unknown",
})
_VALID_SENIORITIES = frozenset({
    "intern", "entry_level", "junior", "mid", "mid_level", "senior", "lead", "unspecified",
})

# Used strictly to surface verified testing technologies in their own bucket
# without altering Phase 3 CandidateProfile buckets or creating duplicate entries.
_TESTING_TOOL_TERMS = frozenset({
    "pytest", "unittest", "junit", "testng", "mockito", "jest", "mocha",
    "chai", "vitest", "cypress", "playwright", "selenium", "karma", "jasmine",
    "rspec", "nunit", "xunit", "go test", "postman", "k6", "locust",
})


def _clean_text(value: Any, max_len: int = MAX_EXCERPT_LEN) -> str:
    if not isinstance(value, str):
        return ""
    stripped = re.sub(r"\s+", " ", value).strip()
    if not stripped:
        return ""
    redacted, _ = redact_contact_pii(stripped)
    redacted = redacted.strip()
    if len(redacted) <= max_len:
        return redacted
    return redacted[: max_len - 3].rstrip() + "..."


def _is_verified_resume_evidence(evidence: Any) -> Tuple[bool, Optional[str]]:
    """Accepts only Phase 3 verified resume evidence references (`L<n>` or `L<n>-L<m>`)."""
    if not isinstance(evidence, dict):
        return False, None
    if evidence.get("verification_status") != "verified":
        return False, None
    raw_ref = evidence.get("source_ref")
    if not isinstance(raw_ref, str):
        return False, None
    norm_ref = raw_ref.strip().upper()
    if not _RESUME_REF_RE.match(norm_ref):
        return False, None
    return True, norm_ref


def _is_testing_tool(skill_name: str) -> bool:
    low = skill_name.strip().lower()
    return low in _TESTING_TOOL_TERMS


def _extract_edits_map(resume_fact_corrections: Optional[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    if not isinstance(resume_fact_corrections, dict):
        return {}
    raw_edits = resume_fact_corrections.get("edits")
    if not isinstance(raw_edits, dict):
        return {}
    return {
        str(k): dict(v)
        for k, v in raw_edits.items()
        if isinstance(k, str) and isinstance(v, dict)
    }


def _collect_verified_skills(
    raw_profile: Dict[str, Any],
    allowed_refs: Set[str],
    edits_map: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, List[InterviewContextSkill]]:
    edits = edits_map or {}
    buckets: Dict[str, List[InterviewContextSkill]] = {
        "programming_languages": [],
        "frameworks": [],
        "databases": [],
        "cloud_devops_tools": [],
        "testing_technologies": [],
        "other_tools": [],
    }
    seen_names: Set[str] = set()

    for source_key in SKILL_BUCKETS:
        raw_items = raw_profile.get(source_key) if isinstance(raw_profile, dict) else None
        verified_rows: List[Tuple[int, InterviewContextSkill]] = []
        if isinstance(raw_items, list):
            for idx, item in enumerate(raw_items):
                if not isinstance(item, dict):
                    continue
                fid = f"skill:{source_key}:{idx}"
                ov = edits.get(fid)
                if ov and ov.get("action") == "remove":
                    continue
                if ov and ov.get("action") == "edit" and isinstance(ov.get("value"), dict):
                    name = _clean_text(ov["value"].get("name"), max_len=80)
                    if not name or name.lower() in seen_names:
                        continue
                    seen_names.add(name.lower())
                    # User-corrected facts never spoof verified resume line refs.
                    skill_obj = InterviewContextSkill(
                        name=name,
                        usage="listed",
                        source_ref="USER_EDIT",
                        provenance=PROVENANCE_USER_CORRECTED,
                    )
                    verified_rows.append((1, skill_obj))
                    continue

                ok, ref = _is_verified_resume_evidence(item.get("evidence"))
                if not ok or not ref:
                    continue
                name = _clean_text(item.get("name"), max_len=80)
                if not name:
                    continue
                name_key = name.lower()
                if name_key in seen_names:
                    continue
                usage = item.get("usage")
                if usage not in ("demonstrated", "listed"):
                    usage = "listed"
                seen_names.add(name_key)
                allowed_refs.add(ref)
                priority = 0 if usage == "demonstrated" else 1
                skill_obj = InterviewContextSkill(
                    name=name,
                    usage=usage,
                    source_ref=ref,
                    provenance=PROVENANCE_RESUME_EXTRACTED,
                )
                verified_rows.append((priority, skill_obj))

        # Include user-added skills strictly tagged `user_corrected` and `listed`.
        for fid in sorted(edits.keys()):
            ov = edits[fid]
            if ov.get("section") != source_key or ov.get("action") != "add":
                continue
            val = ov.get("value")
            if not isinstance(val, dict):
                continue
            name = _clean_text(val.get("name"), max_len=80)
            if not name or name.lower() in seen_names:
                continue
            seen_names.add(name.lower())
            verified_rows.append((
                2,
                InterviewContextSkill(
                    name=name,
                    usage="listed",
                    source_ref="USER_EDIT",
                    provenance=PROVENANCE_USER_CORRECTED,
                ),
            ))

        verified_rows.sort(key=lambda pair: (pair[0], pair[1].name.lower()))
        for _, skill_obj in verified_rows:
            dest_key = "testing_technologies" if _is_testing_tool(skill_obj.name) else source_key
            if len(buckets[dest_key]) < MAX_SKILLS_PER_GROUP:
                buckets[dest_key].append(skill_obj)

    return buckets


def _clean_tech_list(raw_techs: Any) -> List[str]:
    if not isinstance(raw_techs, list):
        return []
    out: List[str] = []
    seen: Set[str] = set()
    for item in raw_techs:
        cleaned = _clean_text(item, max_len=50)
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            out.append(cleaned)
        if len(out) >= MAX_TECHS_PER_ENTRY:
            break
    return out


def _collect_verified_projects(
    raw_profile: Dict[str, Any],
    allowed_refs: Set[str],
    edits_map: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[InterviewContextProject]:
    edits = edits_map or {}
    out: List[InterviewContextProject] = []
    raw_projects = raw_profile.get("projects") if isinstance(raw_profile, dict) else None
    if isinstance(raw_projects, list):
        for idx, item in enumerate(raw_projects):
            if len(out) >= MAX_PROJECTS:
                break
            if not isinstance(item, dict):
                continue
            ov = edits.get(f"proj:{idx}")
            if ov and ov.get("action") == "remove":
                continue
            if ov and ov.get("action") == "edit" and isinstance(ov.get("value"), dict):
                val = ov["value"]
                title = _clean_text(val.get("title"), max_len=140)
                if not title:
                    continue
                out.append(InterviewContextProject(
                    title=title,
                    summary=_clean_text(val.get("summary"), max_len=MAX_EXCERPT_LEN),
                    technologies=_clean_tech_list(val.get("technologies")),
                    evidence_refs=[],
                    provenance=PROVENANCE_USER_CORRECTED,
                ))
                continue
            ok, ref = _is_verified_resume_evidence(item.get("evidence"))
            if not ok or not ref:
                continue
            title = _clean_text(item.get("title"), max_len=140)
            if not title:
                continue
            summary = ""
            if item.get("summary_verified") is True:
                summary = _clean_text(item.get("summary"), max_len=MAX_EXCERPT_LEN)
            allowed_refs.add(ref)
            out.append(InterviewContextProject(
                title=title,
                summary=summary,
                technologies=_clean_tech_list(item.get("technologies")),
                evidence_refs=[ref],
                provenance=PROVENANCE_RESUME_EXTRACTED,
            ))

    for fid in sorted(edits.keys()):
        if len(out) >= MAX_PROJECTS:
            break
        ov = edits[fid]
        if ov.get("section") != "projects" or ov.get("action") != "add":
            continue
        val = ov.get("value")
        if not isinstance(val, dict):
            continue
        title = _clean_text(val.get("title"), max_len=140)
        if not title:
            continue
        out.append(InterviewContextProject(
            title=title,
            summary=_clean_text(val.get("summary"), max_len=MAX_EXCERPT_LEN),
            technologies=_clean_tech_list(val.get("technologies")),
            evidence_refs=[],
            provenance=PROVENANCE_USER_CORRECTED,
        ))
    return out


def _collect_verified_experiences(
    raw_profile: Dict[str, Any],
    allowed_refs: Set[str],
    edits_map: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[InterviewContextExperience]:
    edits = edits_map or {}
    out: List[InterviewContextExperience] = []
    kind_prefixes = (("professional_experience", "exp", "professional_experience"), ("internships", "intern", "internship"))
    for kind, prefix, label_kind in kind_prefixes:
        raw_items = raw_profile.get(kind) if isinstance(raw_profile, dict) else None
        if isinstance(raw_items, list):
            for idx, item in enumerate(raw_items):
                if len(out) >= MAX_EXPERIENCES:
                    return out
                if not isinstance(item, dict):
                    continue
                ov = edits.get(f"{prefix}:{idx}")
                if ov and ov.get("action") == "remove":
                    continue
                if ov and ov.get("action") == "edit" and isinstance(ov.get("value"), dict):
                    val = ov["value"]
                    title = _clean_text(val.get("title"), max_len=140)
                    if not title:
                        continue
                    out.append(InterviewContextExperience(
                        kind=label_kind,
                        title=title,
                        organization=_clean_text(val.get("organization"), max_len=140),
                        duration_hint=_clean_text(val.get("duration_hint"), max_len=80),
                        summary=_clean_text(val.get("summary"), max_len=MAX_EXCERPT_LEN),
                        technologies=_clean_tech_list(val.get("technologies")),
                        evidence_refs=[],
                        provenance=PROVENANCE_USER_CORRECTED,
                    ))
                    continue
                ok, ref = _is_verified_resume_evidence(item.get("evidence"))
                if not ok or not ref:
                    continue
                title = _clean_text(item.get("title"), max_len=140)
                if not title:
                    continue
                summary = ""
                if item.get("summary_verified") is True:
                    summary = _clean_text(item.get("summary"), max_len=MAX_EXCERPT_LEN)
                allowed_refs.add(ref)
                out.append(InterviewContextExperience(
                    kind=label_kind,
                    title=title,
                    organization=_clean_text(item.get("organization"), max_len=140),
                    duration_hint=_clean_text(item.get("duration_hint"), max_len=80),
                    summary=summary,
                    technologies=_clean_tech_list(item.get("technologies")),
                    evidence_refs=[ref],
                    provenance=PROVENANCE_RESUME_EXTRACTED,
                ))

        for fid in sorted(edits.keys()):
            if len(out) >= MAX_EXPERIENCES:
                return out
            ov = edits[fid]
            if ov.get("section") != kind or ov.get("action") != "add":
                continue
            val = ov.get("value")
            if not isinstance(val, dict):
                continue
            title = _clean_text(val.get("title"), max_len=140)
            if not title:
                continue
            out.append(InterviewContextExperience(
                kind=label_kind,
                title=title,
                organization=_clean_text(val.get("organization"), max_len=140),
                duration_hint=_clean_text(val.get("duration_hint"), max_len=80),
                summary=_clean_text(val.get("summary"), max_len=MAX_EXCERPT_LEN),
                technologies=_clean_tech_list(val.get("technologies")),
                evidence_refs=[],
                provenance=PROVENANCE_USER_CORRECTED,
            ))
    return out


def _collect_user_corrected_notes(edits_map: Dict[str, Dict[str, Any]]) -> Tuple[List[str], List[str]]:
    edu_notes: List[str] = []
    ach_notes: List[str] = []
    for fid in sorted(edits_map.keys()):
        ov = edits_map[fid]
        sec = ov.get("section")
        action = ov.get("action")
        val = ov.get("value")
        if action not in ("edit", "add") or not isinstance(val, dict):
            continue
        if sec == "education" and len(edu_notes) < MAX_USER_NOTES:
            deg = _clean_text(val.get("degree"), max_len=80)
            fld = _clean_text(val.get("field"), max_len=80)
            if deg:
                label = f"{deg} in {fld}" if fld else deg
                if val.get("graduation_year"):
                    label += f" ({val['graduation_year']})"
                edu_notes.append(label)
        elif sec in ("certifications", "achievements", "competitive_programming", "leadership") and len(ach_notes) < MAX_USER_NOTES:
            desc = _clean_text(val.get("description"), max_len=140)
            if desc:
                ach_notes.append(desc)
    return edu_notes, ach_notes


def _collect_verified_competencies(
    raw_profile: Dict[str, Any],
    allowed_refs: Set[str],
) -> List[InterviewContextCompetency]:
    raw_comps = raw_profile.get("demonstrated_competencies")
    if not isinstance(raw_comps, list):
        return []
    out: List[InterviewContextCompetency] = []
    seen: Set[str] = set()
    for item in raw_comps:
        if not isinstance(item, dict):
            continue
        ok, ref = _is_verified_resume_evidence(item.get("evidence"))
        if not ok or not ref:
            continue
        label = _clean_text(item.get("competency"), max_len=80)
        if not label or label.lower() in seen:
            continue
        seen.add(label.lower())
        allowed_refs.add(ref)
        out.append(InterviewContextCompetency(competency=label, source_ref=ref))
        if len(out) >= MAX_COMPETENCIES:
            break
    return out


def _safe_req_refs(raw_refs: Any, allowed_refs: Set[str]) -> List[str]:
    if not isinstance(raw_refs, list):
        return []
    out: List[str] = []
    for ref in raw_refs:
        if not isinstance(ref, str):
            continue
        norm = ref.strip().upper()
        if _RESUME_REF_RE.match(norm):
            out.append(norm)
            allowed_refs.add(norm)
        if len(out) >= 6:
            break
    return out


def _collect_jd_alignment(
    raw_assessment: Any,
    allowed_refs: Set[str],
) -> InterviewContextJDAlignment:
    if not isinstance(raw_assessment, dict):
        return InterviewContextJDAlignment()

    jd_provided = bool(raw_assessment.get("jd_provided", False))
    all_raw_reqs: List[Dict[str, Any]] = []
    for key in ("matched_requirements", "unsupported_requirements"):
        bucket = raw_assessment.get(key)
        if isinstance(bucket, list):
            all_raw_reqs.extend(r for r in bucket if isinstance(r, dict))

    core: List[InterviewContextRequirement] = []
    preferred: List[InterviewContextRequirement] = []
    demonstrated: List[InterviewContextRequirement] = []
    partially_demo: List[InterviewContextRequirement] = []
    listed_only: List[InterviewContextRequirement] = []
    not_demo: List[InterviewContextRequirement] = []
    seen_labels: Set[str] = set()

    for raw_req in all_raw_reqs:
        label = _clean_text(raw_req.get("label"), max_len=120)
        if not label:
            continue
        dedupe_key = f"{raw_req.get('tier', 'core')}:{label.lower()}"
        if dedupe_key in seen_labels:
            continue
        seen_labels.add(dedupe_key)

        tier = raw_req.get("tier")
        if tier not in ("core", "preferred", "required"):
            tier = "core"
        status = raw_req.get("status")
        if status not in (
            "demonstrated",
            "listed",
            "transferable",
            "inferred",
            "not_demonstrated",
            "negated",
        ):
            status = "not_demonstrated"

        req_obj = InterviewContextRequirement(
            label=label,
            tier=tier,
            status=status,
            evidence_refs=_safe_req_refs(raw_req.get("evidence_refs"), allowed_refs),
        )
        if tier in ("core", "required") and len(core) < MAX_REQUIREMENTS_PER_BUCKET:
            core.append(req_obj)
        elif tier == "preferred" and len(preferred) < MAX_REQUIREMENTS_PER_BUCKET:
            preferred.append(req_obj)

        if status == "demonstrated" and len(demonstrated) < MAX_REQUIREMENTS_PER_BUCKET:
            demonstrated.append(req_obj)
        elif status in ("transferable", "inferred") and len(partially_demo) < MAX_REQUIREMENTS_PER_BUCKET:
            partially_demo.append(req_obj)
        elif status == "listed" and len(listed_only) < MAX_REQUIREMENTS_PER_BUCKET:
            listed_only.append(req_obj)
        elif status in ("not_demonstrated", "negated") and len(not_demo) < MAX_REQUIREMENTS_PER_BUCKET:
            not_demo.append(req_obj)

    unsupported_dims: List[str] = []
    raw_dims = raw_assessment.get("unsupported_jd_dimensions")
    if isinstance(raw_dims, list):
        for dim in raw_dims:
            cleaned = _clean_text(dim, max_len=120)
            if cleaned:
                unsupported_dims.append(cleaned)
            if len(unsupported_dims) >= MAX_UNSUPPORTED_DIMENSIONS:
                break

    return InterviewContextJDAlignment(
        jd_provided=jd_provided,
        core_requirements=core,
        preferred_requirements=preferred,
        demonstrated_requirements=demonstrated,
        partially_demonstrated_requirements=partially_demo,
        listed_not_demonstrated_requirements=listed_only,
        not_demonstrated_requirements=not_demo,
        unsupported_jd_dimensions=unsupported_dims,
    )


def _trim_context_to_byte_budget(context: InterviewContext, max_bytes: int = MAX_SERIALIZED_CONTEXT_BYTES) -> InterviewContext:
    """Deterministically trims lowest-priority details if serialized payload exceeds budget."""
    data = context.model_dump()
    if len(json.dumps(data, ensure_ascii=False).encode("utf-8")) <= max_bytes:
        return context

    truncated = False
    trim_order = [
        ("jd_alignment", "unsupported_jd_dimensions"),
        ("jd_alignment", "preferred_requirements"),
        ("jd_alignment", "demonstrated_requirements"),
        ("other_tools", None),
        ("jd_alignment", "listed_not_demonstrated_requirements"),
        ("jd_alignment", "partially_demonstrated_requirements"),
        ("user_corrected_achievements", None),
        ("user_corrected_education", None),
        ("experiences", None),
        ("projects", None),
        ("competencies", None),
        ("jd_alignment", "core_requirements"),
        ("jd_alignment", "not_demonstrated_requirements"),
        ("cloud_devops_tools", None),
        ("testing_technologies", None),
        ("databases", None),
        ("frameworks", None),
        ("programming_languages", None),
    ]
    for parent, child in trim_order:
        container = data[parent] if child is None else data[parent][child]
        while container and len(json.dumps(data, ensure_ascii=False).encode("utf-8")) > max_bytes:
            container.pop()
            truncated = True
        if len(json.dumps(data, ensure_ascii=False).encode("utf-8")) <= max_bytes:
            break

    if truncated:
        data["context_truncated"] = True
        # Recompute allowed_evidence_refs conservatively? Keep only verified refs already extracted.
    return InterviewContext(**data)


def build_interview_context(
    *,
    target_role: str,
    interview_role: Optional[str] = None,
    interview_type: InterviewType = "Technical",
    difficulty: InterviewDifficulty = "Medium",
    candidate_profile: Optional[Dict[str, Any]] = None,
    resume_assessment: Optional[Dict[str, Any]] = None,
    target_seniority: Optional[str] = None,
    resume_fact_corrections: Optional[Dict[str, Any]] = None,
) -> InterviewContext:
    """
    Builds a compact, redacted, provenance-preserving `InterviewContext`.
    Never calls AI, never invents candidate claims, never converts user-edited
    facts into verified resume line references, and degrades cleanly to
    `role_only` when no structured Phase 3 profile or user edits exist.
    """
    clean_target = _clean_text(target_role, max_len=MAX_ROLE_LENGTH) or "Software Engineer"
    clean_interview_role = _clean_text(interview_role or clean_target, max_len=MAX_ROLE_LENGTH) or clean_target

    raw_seniority = (target_seniority or "").strip().lower() if isinstance(target_seniority, str) else ""
    seniority = raw_seniority if raw_seniority in _VALID_SENIORITIES else "unspecified"
    edits_map = _extract_edits_map(resume_fact_corrections)
    has_profile = isinstance(candidate_profile, dict) and bool(candidate_profile)

    if not has_profile and not edits_map:
        ctx = InterviewContext(
            context_version=INTERVIEW_CONTEXT_VERSION,
            context_mode="role_only",
            personalization_available=False,
            target_role=clean_target,
            interview_role=clean_interview_role,
            interview_type=interview_type,
            difficulty=difficulty,
            experience_level="unknown",
            target_seniority=seniority,
        )
        return ctx

    safe_profile = candidate_profile if has_profile else {}
    raw_exp_level = str(safe_profile.get("experience_level") or "unknown").strip().lower()
    experience_level = raw_exp_level if raw_exp_level in _VALID_EXPERIENCE_LEVELS else "unknown"

    if seniority == "unspecified":
        prof_sen = str(safe_profile.get("target_seniority") or "unspecified").strip().lower()
        if prof_sen in _VALID_SENIORITIES:
            seniority = prof_sen

    allowed_refs: Set[str] = set()
    skills = _collect_verified_skills(safe_profile, allowed_refs, edits_map)
    projects = _collect_verified_projects(safe_profile, allowed_refs, edits_map)
    experiences = _collect_verified_experiences(safe_profile, allowed_refs, edits_map)
    competencies = _collect_verified_competencies(safe_profile, allowed_refs) if has_profile else []
    user_edu, user_ach = _collect_user_corrected_notes(edits_map)
    jd_alignment = _collect_jd_alignment(resume_assessment, allowed_refs)

    has_any_jd = jd_alignment.jd_provided or bool(
        jd_alignment.core_requirements
        or jd_alignment.preferred_requirements
        or jd_alignment.not_demonstrated_requirements
        or jd_alignment.unsupported_jd_dimensions
    )
    has_profile_evidence = bool(
        any(skills.values()) or projects or experiences or competencies or user_edu or user_ach
    )
    if has_profile_evidence and has_any_jd:
        mode = "profile_and_jd"
    elif has_profile_evidence:
        mode = "profile_grounded"
    else:
        mode = "role_only"

    context = InterviewContext(
        context_version=INTERVIEW_CONTEXT_VERSION,
        context_mode=mode,
        personalization_available=has_profile_evidence,
        target_role=clean_target,
        interview_role=clean_interview_role,
        interview_type=interview_type,
        difficulty=difficulty,
        experience_level=experience_level,
        target_seniority=seniority,
        programming_languages=skills["programming_languages"],
        frameworks=skills["frameworks"],
        databases=skills["databases"],
        cloud_devops_tools=skills["cloud_devops_tools"],
        testing_technologies=skills["testing_technologies"],
        other_tools=skills["other_tools"],
        projects=projects,
        experiences=experiences,
        competencies=competencies,
        user_corrected_education=user_edu,
        user_corrected_achievements=user_ach,
        resume_facts_edited=bool(edits_map),
        jd_alignment=jd_alignment,
        allowed_evidence_refs=sorted(allowed_refs),
    )
    return _trim_context_to_byte_budget(context)


def build_context_snapshot(context: InterviewContext) -> Dict[str, Any]:
    """Produces a compact, non-PII metadata snapshot safe for Flask session storage."""
    all_skills: Sequence[InterviewContextSkill] = (
        list(context.programming_languages)
        + list(context.frameworks)
        + list(context.databases)
        + list(context.cloud_devops_tools)
        + list(context.testing_technologies)
        + list(context.other_tools)
    )
    demo_count = sum(1 for s in all_skills if s.usage == "demonstrated")
    listed_count = sum(1 for s in all_skills if s.usage == "listed")
    user_corrected_count = (
        sum(1 for s in all_skills if s.provenance == PROVENANCE_USER_CORRECTED)
        + sum(1 for p in context.projects if p.provenance == PROVENANCE_USER_CORRECTED)
        + sum(1 for e in context.experiences if e.provenance == PROVENANCE_USER_CORRECTED)
        + len(context.user_corrected_education)
        + len(context.user_corrected_achievements)
    )
    snap = InterviewContextSnapshot(
        context_version=context.context_version,
        context_mode=context.context_mode,
        personalization_available=context.personalization_available,
        jd_context_present=bool(
            context.jd_alignment.jd_provided
            or context.jd_alignment.core_requirements
            or context.jd_alignment.preferred_requirements
        ),
        experience_level=context.experience_level,
        target_seniority=context.target_seniority,
        demonstrated_skill_count=demo_count,
        listed_skill_count=listed_count,
        project_count=len(context.projects),
        experience_count=len(context.experiences),
        competency_count=len(context.competencies),
        jd_gap_count=len(context.jd_alignment.not_demonstrated_requirements),
        user_corrected_count=user_corrected_count,
    )
    return snap.model_dump()


def build_interview_context_from_session(
    session_data: Dict[str, Any],
    *,
    interview_role: str,
    interview_type: InterviewType,
    difficulty: InterviewDifficulty,
) -> InterviewContext:
    """Adapter helper reading accepted Phase 3 + Phase 9C-C review session keys safely."""
    target_role = session_data.get("target_role") or interview_role
    return build_interview_context(
        target_role=str(target_role),
        interview_role=interview_role,
        interview_type=interview_type,
        difficulty=difficulty,
        candidate_profile=session_data.get("candidate_profile"),
        resume_assessment=session_data.get("resume_assessment"),
        target_seniority=session_data.get("target_seniority"),
        resume_fact_corrections=session_data.get("resume_fact_corrections"),
    )
