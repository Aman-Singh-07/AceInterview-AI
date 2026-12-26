"""
services/ats_scorer.py

Pure, deterministic, Decimal-exact Phase 3C resume scoring engine.
Zero randomness, zero clock dependencies, zero LLM calls.

Rubric (`role-v1.0`, Total = 100):
  1. Technical skill alignment          25
  2. Relevant projects and experience   25
  3. Role-specific competencies         20
  4. Demonstrated impact & achievements 15
  5. Resume structure and clarity       10
  6. Machine readability                 5

Every displayed integer category mark reconciles exactly to `overall_score`
via deterministic largest-remainder rounding over exact Decimal values.
"""

from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_UP
import re
from typing import Dict, List, Optional, Sequence, Set, Tuple

from schemas.candidate_profile import (
    CANDIDATE_SCHEMA_VERSION,
    ROLE_CATALOG_VERSION,
    RUBRIC_VERSION,
    SCORING_ENGINE_VERSION,
    SCORING_MODE_JD,
    SCORING_MODE_ROLE_ONLY,
    CandidateProfile,
    JDRequirement,
    has_no_hands_on_experience,
    is_skill_negated_in_text,
    strip_negated_clauses,
)
from schemas.resume_assessment import (
    AssessmentConfidence,
    CategoryScore,
    RequirementMatch,
    ResumeAssessmentResult,
)
from schemas.role_catalog import (
    COMPETENCY_PATTERNS,
    DEFAULT_SENIORITY_EXPECTATIONS,
    SKILL_TO_FAMILIES,
    build_skill_match_regex,
    canonicalize_skill,
    pattern_matches_text,
)
from utils.score_calculator import get_readiness_label

_ZERO = Decimal("0")
_ONE = Decimal("1")
_D25 = Decimal("25")
_D20 = Decimal("20")
_D15 = Decimal("15")
_D10 = Decimal("10")
_D5 = Decimal("5")

_CORE_SHARE = Decimal("17.5")
_PREF_SHARE = Decimal("7.5")

_MULT_DEMONSTRATED = Decimal("1.00")
_MULT_TRANSFERABLE_CTX = Decimal("0.75")
_MULT_TRANSFERABLE_LISTED = Decimal("0.375")
_MULT_LISTED = Decimal("0.50")

_MATERIAL_SECTIONS = {"experience", "internships", "projects", "skills", "education"}
# Generic horizontal tools earn full Technical Skill Alignment credit (Cat 1) and
# count toward technical depth, but cannot alone establish project domain relevance.
_GENERIC_HORIZONTAL_SKILLS = {"git"}
_OWNERSHIP_RE = re.compile(
    r"(?i)\b(?:architected|led|mentored|owned|production|scaled|deployed|designed|spearheaded|on[\s-]call|reliability|sla|slo)\b"
)
_QUALITATIVE_IMPACT_RE = re.compile(
    r"(?i)\b(?:improved|reduced|automated|streamlined|launched|delivered|adopted|won|finalist|winner|open[\s-]source|published|selected|top|maintained|coordinated|mentored|organized|head|president|captain)\b"
)


def _clamp_dec(val: Decimal, max_val: Decimal) -> Decimal:
    if val < _ZERO:
        return _ZERO
    if val > max_val:
        return max_val
    return val


def _round_half_up_int(val: Decimal) -> int:
    return int(val.quantize(_ONE, rounding=ROUND_HALF_UP))


def _reconcile_categories(
    raw_entries: List[dict],
) -> Tuple[List[CategoryScore], int, str, int, Optional[str], bool]:
    """
    Reconciles exact Decimal marks across APPLICABLE categories using
    deterministic largest-remainder rounding.

    - When all 6 approved categories apply (`applicable_max == 100`): integer
      awarded_points sum strictly to `overall_score`.
    - When a custom-role JD omits an entire rubric dimension (e.g. skill-only
      or competency-only JD): unevaluable categories are marked
      `applicable=False` (never silently zeroed!) and the overall score is
      transparently normalized from `raw_sum / applicable_max * 100`.
    """
    applicable_indices = [i for i, e in enumerate(raw_entries) if e.get("applicable", True)]
    applicable_max = sum(raw_entries[i]["max_points"] for i in applicable_indices)
    raw_sum = sum((raw_entries[i]["exact"] for i in applicable_indices), _ZERO)
    raw_sum = _clamp_dec(raw_sum, Decimal(applicable_max))
    raw_target = _round_half_up_int(raw_sum)

    floors = {i: int(raw_entries[i]["exact"].to_integral_value(rounding=ROUND_FLOOR)) for i in applicable_indices}
    remainders = {i: raw_entries[i]["exact"] - Decimal(floors[i]) for i in applicable_indices}
    deficit = raw_target - sum(floors.values())

    order = sorted(applicable_indices, key=lambda i: (-remainders[i], i))
    awarded_map = dict(floors)
    idx_ptr = 0
    while deficit > 0 and idx_ptr < len(order):
        i = order[idx_ptr]
        if awarded_map[i] < raw_entries[i]["max_points"]:
            awarded_map[i] += 1
            deficit -= 1
        idx_ptr += 1

    categories: List[CategoryScore] = []
    for i, e in enumerate(raw_entries):
        max_p = e["max_points"]
        if not e.get("applicable", True):
            categories.append(CategoryScore(
                key=e["key"],
                label=e["label"],
                max_points=max_p,
                applicable=False,
                awarded_points=None,
                unawarded_points=None,
                exact_decimal="N/A",
                subcriteria=e["subcriteria"],
                evidence_refs=[],
                explanation=e["explanation"],
            ))
            continue
        aw = max(0, min(max_p, awarded_map[i]))
        categories.append(CategoryScore(
            key=e["key"],
            label=e["label"],
            max_points=max_p,
            applicable=True,
            awarded_points=aw,
            unawarded_points=max_p - aw,
            exact_decimal=str(e["exact"].quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
            subcriteria=e["subcriteria"],
            evidence_refs=sorted(set(e["evidence_refs"]))[:20],
            explanation=e["explanation"],
        ))

    raw_dec_str = str(raw_sum.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    if applicable_max == 100 or applicable_max <= 0:
        return categories, raw_target, raw_dec_str, applicable_max, raw_dec_str, False

    scaled = _clamp_dec((raw_sum / Decimal(applicable_max)) * Decimal("100"), Decimal("100"))
    scaled_int = _round_half_up_int(scaled)
    scaled_str = str(scaled.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    return categories, scaled_int, scaled_str, applicable_max, raw_dec_str, True


def _build_candidate_skill_index(profile: CandidateProfile) -> Dict[str, Tuple[str, str, List[str]]]:
    """
    Maps canonical skill name -> (best_usage, display_name, evidence_refs).
    Candidate skills ONLY come from verified CandidateProfile entries —
    NEVER from job description text.
    """
    index: Dict[str, Tuple[str, str, List[str]]] = {}

    def _upsert(raw_name: str, usage: str, ref: Optional[str]):
        canon = canonicalize_skill(raw_name)
        if not canon:
            return
        key = canon.lower()
        existing = index.get(key)
        if existing is None:
            index[key] = (usage, canon, [ref] if ref else [])
        else:
            prev_usage, disp, refs = existing
            best_usage = "demonstrated" if (prev_usage == "demonstrated" or usage == "demonstrated") else "listed"
            if ref and ref not in refs:
                refs.append(ref)
            index[key] = (best_usage, disp, refs)

    for sk in profile.all_verified_skills():
        ref = sk.evidence.source_ref if sk.evidence else None
        _upsert(sk.name, sk.usage, ref)

    # Also capture technologies explicitly verified inside non-negated project/internship/experience excerpts
    for entry in (*profile.internships, *profile.professional_experience, *profile.projects):
        ev = getattr(entry, "evidence", None)
        ref = ev.source_ref if ev else None
        raw_ex = ev.excerpt if ev else ""
        if not raw_ex:
            continue
        pos_ex = strip_negated_clauses(raw_ex)
        is_no_hands_on = has_no_hands_on_experience(raw_ex)
        for tech in entry.technologies:
            if is_skill_negated_in_text(tech, raw_ex) or not build_skill_match_regex(tech).search(pos_ex):
                continue
            usage_t = "listed" if is_no_hands_on else "demonstrated"
            _upsert(tech, usage_t, ref)

    # Also sort candidates deterministically before matching transferable families
    for key in sorted(index.keys()):
        usage, disp, refs = index[key]
        index[key] = (usage, disp, sorted(set(refs)))
    return index


def _match_skill_group(
    alt_skills: Sequence[str],
    cand_index: Dict[str, Tuple[str, str, List[str]]],
) -> Tuple[Decimal, str, Optional[str], List[str], Optional[str]]:
    """
    Evaluates one skill requirement group (single skill or alternatives like
    'Java or Python'). Never equates Java/JavaScript, React/React Native, or
    C/C++/C#/Objective-C. Deterministic across all PYTHONHASHSEED values.
    """
    best_credit = _ZERO
    best_status = "not_demonstrated"
    best_skill: Optional[str] = None
    best_refs: List[str] = []
    best_note: Optional[str] = None

    sorted_cand_items = sorted(cand_index.items(), key=lambda kv: kv[0])

    for req_raw in alt_skills:
        req_canon = canonicalize_skill(req_raw)
        if not req_canon:
            continue
        req_key = req_canon.lower()
        direct = cand_index.get(req_key)
        if direct is not None:
            usage, disp, refs = direct
            credit = _MULT_DEMONSTRATED if usage == "demonstrated" else _MULT_LISTED
            if credit > best_credit or (credit == best_credit and (best_skill is None or disp < best_skill)):
                best_credit = credit
                best_status = usage
                best_skill = disp
                best_refs = sorted(set(refs))
                best_note = None
            continue

        # Bounded transferable credit within explicitly approved sibling families ONLY
        req_families = SKILL_TO_FAMILIES.get(req_canon, set())
        if req_families:
            for _, (c_usage, c_disp, c_refs) in sorted_cand_items:
                cand_fams = SKILL_TO_FAMILIES.get(c_disp, set())
                shared = sorted(req_families & cand_fams)
                if shared:
                    credit = _MULT_TRANSFERABLE_CTX if c_usage == "demonstrated" else _MULT_TRANSFERABLE_LISTED
                    if credit > best_credit or (credit == best_credit and (best_skill is None or c_disp < best_skill)):
                        best_credit = credit
                        best_status = "transferable"
                        best_skill = c_disp
                        best_refs = sorted(set(c_refs))
                        fam_label = shared[0].replace("_", " ")
                        best_note = f"{c_disp} provides transferable {fam_label} evidence for {req_canon} (not exact match)."

    return best_credit, best_status, best_skill, best_refs, best_note


def _score_technical_skills(
    profile: CandidateProfile,
    role_spec: dict,
    jd_reqs: Sequence[JDRequirement],
    mode: str,
) -> Tuple[dict, List[RequirementMatch], List[RequirementMatch], List[str], bool]:
    cand_index = _build_candidate_skill_index(profile)
    matched: List[RequirementMatch] = []
    unsupported: List[RequirementMatch] = []
    transferable_notes: List[str] = []
    refs_used: List[str] = []
    preferred_only_jd = False
    core_fallback_note = ""

    core_groups: List[Tuple[str, List[str]]] = []
    pref_groups: List[Tuple[str, List[str]]] = []

    if mode == SCORING_MODE_JD:
        for req in jd_reqs:
            if req.kind != "skill_group" or not req.alternatives:
                continue
            if req.tier == "preferred":
                pref_groups.append((req.label, list(req.alternatives)))
            else:
                core_groups.append((req.label, list(req.alternatives)))

        # Never let optional preferred-only JD skills become the entire 25-pt rubric silently.
        if not core_groups and pref_groups:
            preferred_only_jd = True
            if role_spec.get("core_skill_groups"):
                for g in role_spec.get("core_skill_groups", []):
                    core_groups.append((g["label"], list(g["skills"])))
                core_fallback_note = " JD listed only preferred skills; role catalog core groups filled the required tier."

    if not core_groups and not pref_groups:
        # Custom-role competency-only JD: mark Technical Skill Alignment Not Applicable
        # instead of silently awarding 0/25 as if the candidate failed unrequested skills.
        if mode == SCORING_MODE_JD and role_spec.get("role_id") == "custom":
            return {
                "key": "technical_skills",
                "label": "Technical Skill Alignment",
                "max_points": 25,
                "applicable": False,
                "exact": _ZERO,
                "subcriteria": {"status": "not_applicable", "reason": "no_jd_skills"},
                "evidence_refs": [],
                "explanation": "Not Applicable — supplied custom-role JD listed no recognized technical skill requirements; overall score is normalized across applicable categories.",
            }, matched, unsupported, transferable_notes, False
        for g in role_spec.get("core_skill_groups", []):
            core_groups.append((g["label"], list(g["skills"])))
        for p_sk in role_spec.get("preferred_skills", []):
            pref_groups.append((p_sk, [p_sk]))

    def _eval_tier(groups: List[Tuple[str, List[str]]], tier_name: str) -> Decimal:
        if not groups:
            return _ZERO
        sum_ratios = _ZERO
        for label, alts in groups:
            credit, status, sk_name, ev_refs, t_note = _match_skill_group(alts, cand_index)
            sum_ratios += credit
            item = RequirementMatch(
                label=label,
                tier=tier_name,
                status=status,
                credit_ratio=str(credit.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
                matched_skill=sk_name,
                evidence_refs=ev_refs[:4],
                note=t_note or (
                    "Demonstrated in project/experience." if status == "demonstrated"
                    else "Listed in skills section without project/experience proof." if status == "listed"
                    else "Not demonstrated in resume."
                ),
            )
            if credit > _ZERO:
                matched.append(item)
                refs_used.extend(ev_refs[:3])
                if t_note:
                    transferable_notes.append(t_note)
            else:
                unsupported.append(item)
        return sum_ratios / Decimal(len(groups))

    core_ratio = _eval_tier(core_groups, "required" if (mode == SCORING_MODE_JD and not core_fallback_note) else "core")
    pref_ratio = _eval_tier(pref_groups, "preferred")

    if core_groups and pref_groups:
        core_pts = core_ratio * _CORE_SHARE
        pref_pts = pref_ratio * _PREF_SHARE
    elif core_groups:
        core_pts = core_ratio * _D25
        pref_pts = _ZERO
    elif pref_groups:
        # Custom role with preferred-only JD: cap at preferred share (7.5 pts), do not inflate to 25.
        core_pts = _ZERO
        pref_pts = pref_ratio * _PREF_SHARE
        core_fallback_note = " Only preferred skills were present in the JD; capped at the 7.5-pt preferred share."
    else:
        core_pts = _ZERO
        pref_pts = _ZERO

    exact = _clamp_dec(core_pts + pref_pts, _D25)
    entry = {
        "key": "technical_skills",
        "label": "Technical Skill Alignment",
        "max_points": 25,
        "exact": exact,
        "subcriteria": {
            "core_groups_evaluated": str(len(core_groups)),
            "preferred_groups_evaluated": str(len(pref_groups)),
            "core_score": str(core_pts.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
            "preferred_score": str(pref_pts.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
        },
        "evidence_refs": sorted(set(refs_used)),
        "explanation": (
            f"Matched {len(matched)} of {len(core_groups) + len(pref_groups)} requirement group(s); "
            "demonstrated usage earns full credit, transferable skills 0.75x (contextual), bare list mentions 0.5x."
            + core_fallback_note
        ),
    }
    return entry, matched, unsupported, transferable_notes, preferred_only_jd


def _collect_relevant_skill_tiers(
    role_spec: dict,
    jd_reqs: Sequence[JDRequirement],
    mode: str,
) -> Tuple[List[str], List[str]]:
    """
    Returns deterministically SORTED `(core_skills, preferred_skills)` separately
    so auxiliary preferred tools (e.g. REST APIs, CI/CD, Testing) cannot mimic
    core domain relevance on unrelated projects (e.g. Backend -> Frontend).
    """
    core: Set[str] = set()
    pref: Set[str] = set()
    if mode == SCORING_MODE_JD:
        for req in jd_reqs:
            if req.kind == "skill_group":
                for a in req.alternatives:
                    canon = canonicalize_skill(a)
                    if not canon:
                        continue
                    if req.tier == "preferred":
                        pref.add(canon)
                    else:
                        core.add(canon)
        if core or pref:
            pref_clean = {s for s in pref if s.lower() not in {c.lower() for c in core}}
            return (
                sorted(core, key=lambda s: (s.lower(), s)),
                sorted(pref_clean, key=lambda s: (s.lower(), s)),
            )

    for g in role_spec.get("core_skill_groups", []):
        for s in g["skills"]:
            canon = canonicalize_skill(s)
            if canon:
                core.add(canon)
    core_low = {c.lower() for c in core}
    for s in role_spec.get("preferred_skills", []):
        canon = canonicalize_skill(s)
        if canon and canon.lower() not in core_low:
            pref.add(canon)
    return (
        sorted(core, key=lambda s: (s.lower(), s)),
        sorted(pref, key=lambda s: (s.lower(), s)),
    )


def _norm_fp(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def _token_set(text: str) -> Set[str]:
    return {t for t in re.findall(r"[a-z0-9+#]{2,}", (text or "").lower())}


def _dedupe_evidence_entries(
    work_entries,
    internship_entries,
    project_entries,
) -> Tuple[List[Tuple[str, object]], int]:
    """
    Cross-category evidence-aware deduplication (`work > internship > project`).
    Collapses duplicate entries citing the same source_ref/excerpt or highly
    overlapping excerpt text (>=0.75 Jaccard) even when LLM titles/summaries differ.
    """
    ordered = (
        [("work", e) for e in work_entries]
        + [("internship", e) for e in internship_entries]
        + [("project", e) for e in project_entries]
    )
    kept: List[Tuple[str, object]] = []
    seen_title_fps: Set[str] = set()
    seen_ref_fps: Set[Tuple[str, str]] = set()
    seen_excerpt_fps: Set[str] = set()
    seen_ref_tokens: List[Tuple[str, Set[str]]] = []
    duplicates = 0

    for kind, e in ordered:
        ev = getattr(e, "evidence", None)
        ref = (ev.source_ref.upper() if ev and ev.source_ref else "")
        excerpt = (ev.excerpt if ev and ev.excerpt else "")
        ex_fp = _norm_fp(excerpt)
        title_fp = _norm_fp(e.title)
        toks = _token_set(excerpt)

        is_dup = False
        if ex_fp and ex_fp in seen_excerpt_fps:
            is_dup = True
        elif ref and ex_fp and (ref, ex_fp[:48]) in seen_ref_fps:
            is_dup = True
        elif title_fp and len(title_fp) >= 6 and title_fp in seen_title_fps and (not ref or any(r == ref for r, _ in seen_ref_tokens)):
            is_dup = True
        elif ref and toks:
            for prev_ref, prev_toks in seen_ref_tokens:
                if prev_ref == ref and prev_toks:
                    inter = len(toks & prev_toks)
                    union = len(toks | prev_toks)
                    if union > 0 and (inter / union) >= 0.70:
                        is_dup = True
                        break

        if is_dup:
            duplicates += 1
            continue

        if ex_fp:
            seen_excerpt_fps.add(ex_fp)
        if ref and ex_fp:
            seen_ref_fps.add((ref, ex_fp[:48]))
        if title_fp and len(title_fp) >= 6:
            seen_title_fps.add(title_fp)
        if toks:
            seen_ref_tokens.append((ref, toks))
        kept.append((kind, e))

    return kept, duplicates


def _score_projects_and_experience(
    profile: CandidateProfile,
    role_spec: dict,
    jd_reqs: Sequence[JDRequirement],
    mode: str,
    target_seniority: str,
    deduped_entries: List[Tuple[str, object]],
) -> dict:
    exp_cfg = DEFAULT_SENIORITY_EXPECTATIONS.get(target_seniority, DEFAULT_SENIORITY_EXPECTATIONS["unspecified"])
    core_skills, pref_skills = _collect_relevant_skill_tiers(role_spec, jd_reqs, mode)
    domain_core_skills = [s for s in core_skills if s.lower() not in _GENERIC_HORIZONTAL_SKILLS]
    domain_core_low = {s.lower() for s in domain_core_skills}
    pref_low = {s.lower() for s in pref_skills if s.lower() not in _GENERIC_HORIZONTAL_SKILLS}
    core_regexes = [(s, build_skill_match_regex(s)) for s in domain_core_skills]
    pref_regexes = [(s, build_skill_match_regex(s)) for s in pref_skills if s.lower() not in _GENERIC_HORIZONTAL_SKILLS]

    # Target competencies for project-purpose alignment
    target_comps: List[str] = []
    if mode == SCORING_MODE_JD:
        for req in jd_reqs:
            if req.kind == "competency":
                for ck in req.alternatives:
                    if ck in COMPETENCY_PATTERNS and ck not in target_comps:
                        target_comps.append(ck)
    if not target_comps:
        target_comps = list(role_spec.get("core_competencies", []))

    if not deduped_entries:
        return {
            "key": "projects_experience",
            "label": "Relevant Projects & Experience",
            "max_points": 25,
            "exact": _ZERO,
            "subcriteria": {"eligible_entries": "0", "relevance": "0.00", "depth": "0.00", "breadth_or_ownership": "0.00"},
            "evidence_refs": [],
            "explanation": "No verified project, internship, or work entries extracted from the resume.",
        }

    # Explicit seniority handling:
    # - intern/entry/junior/unspecified accept academic projects & internships equally.
    # - mid/senior prioritize domain-RELEVANT full-time work and enforce the 12/25 cap
    #   whenever `relevant_work_count == 0` (unrelated employment CANNOT lift the cap!).
    accepts_academic = bool(exp_cfg["accepts_academic_projects"])
    item_scores: List[Tuple[Decimal, Decimal, bool, str, str, Decimal]] = []

    for kind, e in deduped_entries:
        ev = getattr(e, "evidence", None)
        raw_excerpt = ev.excerpt if (ev and ev.excerpt) else ""
        ref = ev.source_ref if (ev and ev.source_ref) else ""
        if not raw_excerpt or not ref:
            continue

        # Strip negated/aspirational/no-hands-on clauses before matching skills or competencies!
        pos_excerpt = strip_negated_clauses(raw_excerpt)
        if not pos_excerpt:
            item_scores.append((_ZERO, _ZERO, False, kind, ref, _ZERO))
            continue

        # Verified positive excerpt only — NEVER use LLM summary or negated clauses!
        verified_techs = {
            canonicalize_skill(t).lower()
            for t in e.technologies
            if not is_skill_negated_in_text(t, raw_excerpt)
            and build_skill_match_regex(t).search(pos_excerpt)
        }
        core_matched_set = {t for t in verified_techs if t in domain_core_low}
        for s_name, rx in core_regexes:
            if rx.search(pos_excerpt):
                core_matched_set.add(s_name.lower())

        pref_matched_set = {t for t in verified_techs if t in pref_low}
        for s_name, rx in pref_regexes:
            if rx.search(pos_excerpt):
                pref_matched_set.add(s_name.lower())

        comp_hits = sum(
            1 for ck in target_comps
            if any(pattern_matches_text(p, pos_excerpt) for p in COMPETENCY_PATTERNS.get(ck, ()))
        )

        core_hits = len(core_matched_set)
        pref_hits = len(pref_matched_set)

        is_competency_only_context = (not domain_core_skills and not pref_skills and bool(target_comps))
        if is_competency_only_context:
            if comp_hits >= 2:
                rel_ratio = _ONE
                breadth_w = _ONE
                depth_mult = _ONE
            elif comp_hits == 1:
                rel_ratio = Decimal("0.7")
                breadth_w = _ONE
                depth_mult = _ONE
            else:
                rel_ratio = _ZERO
                breadth_w = _ZERO
                depth_mult = _ZERO
        elif core_hits >= 2 or (core_hits >= 1 and comp_hits >= 1):
            rel_ratio = _ONE
            breadth_w = _ONE
            depth_mult = _ONE
        elif core_hits == 1:
            rel_ratio = Decimal("0.7")
            breadth_w = _ONE
            depth_mult = _ONE
        elif pref_hits >= 2 or (pref_hits >= 1 and comp_hits >= 1):
            rel_ratio = Decimal("0.30")
            breadth_w = Decimal("0.35")
            depth_mult = Decimal("0.45")
        elif pref_hits == 1:
            rel_ratio = Decimal("0.20")
            breadth_w = Decimal("0.35")
            depth_mult = Decimal("0.45")
        else:
            rel_ratio = _ZERO
            breadth_w = _ZERO
            depth_mult = _ZERO

        if rel_ratio == _ZERO:
            depth = _ZERO
        else:
            ex_words = len(pos_excerpt.split())
            raw_depth = Decimal("0.2")
            if ex_words >= 6:
                raw_depth += Decimal("0.3")
            if len(verified_techs) >= 2:
                raw_depth += Decimal("0.3")
            elif len(verified_techs) == 1:
                raw_depth += Decimal("0.15")
            if getattr(e, "has_quantified_impact", False):
                raw_depth += Decimal("0.2")
            depth = _clamp_dec(raw_depth * depth_mult, _ONE)

        has_ownership = bool(_OWNERSHIP_RE.search(pos_excerpt))
        item_scores.append((rel_ratio, depth, has_ownership, kind, ref, breadth_w))

    if not item_scores:
        return {
            "key": "projects_experience",
            "label": "Relevant Projects & Experience",
            "max_points": 25,
            "exact": _ZERO,
            "subcriteria": {"eligible_entries": "0", "relevance": "0.00", "depth": "0.00", "breadth_or_ownership": "0.00"},
            "evidence_refs": [],
            "explanation": "Entries lacked verified source excerpts.",
        }

    # For mid/senior, prioritize domain-RELEVANT full-time work over projects/internships in top-N selection.
    if accepts_academic:
        item_scores.sort(key=lambda x: (-(x[0] + x[1]), -x[0], x[4]))
    else:
        item_scores.sort(key=lambda x: (
            0 if (x[3] == "work" and x[5] >= _ONE) else 1,
            -(x[0] + x[1]),
            -x[0],
            x[4],
        ))

    top_n = max(1, int(exp_cfg["target_items"]))
    selected = item_scores[:top_n]
    avg_rel = sum((x[0] for x in selected), _ZERO) / Decimal(len(selected))
    avg_depth = sum((x[1] for x in selected), _ZERO) / Decimal(len(selected))

    relevance_pts = avg_rel * _D10
    depth_pts = avg_depth * _D10
    # Count ONLY domain-relevant full-time employment (unrelated work CANNOT lift the mid/senior cap!).
    relevant_work_count = sum(1 for x in item_scores if x[3] == "work" and x[5] >= _ONE)
    selected_ownership_hits = sum(1 for x in selected if x[2] and x[5] >= _ONE)
    weighted_coverage = sum((x[5] for x in item_scores), _ZERO)
    has_core_relevant = any(x[5] >= _ONE for x in item_scores)

    if exp_cfg["values_architecture_leadership"]:
        own_ratio = Decimal(min(1, selected_ownership_hits)) * Decimal("0.5") + (Decimal(min(relevant_work_count, top_n)) / Decimal(top_n)) * Decimal("0.5")
        breadth_pts = own_ratio * _D5 if has_core_relevant else min(Decimal("1.75"), weighted_coverage * Decimal("1.25"))
        if relevant_work_count == 0:
            total = _clamp_dec(relevance_pts + depth_pts + breadth_pts, Decimal("12"))
            note = "Mid/senior target expects verified domain-relevant full-time engineering ownership; lacking relevant employment, score is capped at 12/25."
        else:
            total = _clamp_dec(relevance_pts + depth_pts + breadth_pts, _D25)
            note = f"Evaluated top {len(selected)} deduplicated entries ({relevant_work_count} relevant full-time role(s)); unrelated jobs do not remove the seniority cap."
    else:
        coverage_ratio = min(_ONE, weighted_coverage / Decimal(top_n))
        breadth_pts = coverage_ratio * _D5
        total = _clamp_dec(relevance_pts + depth_pts + breadth_pts, _D25)
        note = f"Evaluated top {len(selected)} deduplicated verified entries (core domain match required for full credit; auxiliary tool overlap earns proportionate transferable credit)."

    return {
        "key": "projects_experience",
        "label": "Relevant Projects & Experience",
        "max_points": 25,
        "exact": total,
        "subcriteria": {
            "relevance": str(relevance_pts.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
            "technical_depth": str(depth_pts.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
            "breadth_or_ownership": str(breadth_pts.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
            "eligible_entries": str(len(item_scores)),
            "relevant_fulltime_roles": str(relevant_work_count),
        },
        "evidence_refs": sorted({x[4] for x in selected if x[4] and (x[0] > _ZERO or x[1] > _ZERO)}),
        "explanation": note,
    }


def _score_role_competencies(
    profile: CandidateProfile,
    role_spec: dict,
    jd_reqs: Sequence[JDRequirement],
    mode: str,
    deduped_entries: List[Tuple[str, object]],
) -> Tuple[dict, List[RequirementMatch]]:
    target_comps: List[str] = []
    if mode == SCORING_MODE_JD:
        for req in jd_reqs:
            if req.kind == "competency":
                for ck in req.alternatives:
                    if ck in COMPETENCY_PATTERNS and ck not in target_comps:
                        target_comps.append(ck)
    if not target_comps:
        target_comps = list(role_spec.get("core_competencies", []))

    if not target_comps:
        # Custom-role skill-only JD: mark Not Applicable instead of silently awarding 0/20.
        return {
            "key": "role_competencies",
            "label": "Role-Specific Competencies",
            "max_points": 20,
            "applicable": False,
            "exact": _ZERO,
            "subcriteria": {"status": "not_applicable", "reason": "no_jd_competencies"},
            "evidence_refs": [],
            "explanation": "Not Applicable — supplied custom-role JD listed no recognized competency requirements; overall score is normalized across applicable categories.",
        }, []

    # Strictly verified POSITIVE source excerpts ONLY (negated/aspirational/no-hands-on stripped!).
    evidence_blobs: List[Tuple[str, str]] = []
    for c_claim in profile.demonstrated_competencies:
        if c_claim.evidence and c_claim.evidence.verification_status == "verified" and c_claim.evidence.excerpt:
            pos = strip_negated_clauses(c_claim.evidence.excerpt)
            if pos:
                evidence_blobs.append((c_claim.evidence.source_ref, pos))
    for _, entry in deduped_entries:
        ev = getattr(entry, "evidence", None)
        if ev and ev.verification_status == "verified" and ev.excerpt:
            pos = strip_negated_clauses(ev.excerpt)
            if pos:
                evidence_blobs.append((ev.source_ref, pos))
    for ach in (*profile.achievements, *profile.competitive_programming, *profile.leadership):
        if ach.evidence and ach.evidence.verification_status == "verified" and ach.evidence.excerpt:
            pos = strip_negated_clauses(ach.evidence.excerpt)
            if pos:
                evidence_blobs.append((ach.evidence.source_ref, pos))
    evidence_blobs.sort(key=lambda pair: (pair[0], pair[1]))

    matched_count = 0
    refs: List[str] = []
    missing_comps: List[RequirementMatch] = []

    for ck in target_comps:
        patterns = COMPETENCY_PATTERNS.get(ck, ())
        hit_ref = None
        for ref, blob in evidence_blobs:
            if any(pattern_matches_text(p, blob) for p in patterns):
                hit_ref = ref
                break
        if hit_ref is not None:
            matched_count += 1
            refs.append(hit_ref)
        else:
            missing_comps.append(RequirementMatch(
                label=ck.replace("_", " ").title(),
                tier="core",
                status="not_demonstrated",
                credit_ratio="0.00",
                note="Competency not demonstrated in verified resume excerpts.",
            ))

    ratio = Decimal(matched_count) / Decimal(len(target_comps))
    exact = _clamp_dec(ratio * _D20, _D20)
    return {
        "key": "role_competencies",
        "label": "Role-Specific Competencies",
        "max_points": 20,
        "exact": exact,
        "subcriteria": {
            "matched": str(matched_count),
            "evaluated": str(len(target_comps)),
        },
        "evidence_refs": sorted(set(refs)),
        "explanation": (
            f"Demonstrated {matched_count} of {len(target_comps)} non-tool competencies "
            "strictly inside verified resume source excerpts (unquoted strings and LLM summaries excluded)."
        ),
    }, missing_comps


def _score_impact_and_achievements(deduped_entries: List[Tuple[str, object]], profile: CandidateProfile) -> dict:
    seen_metrics: Set[str] = set()
    seen_qualitative: Set[str] = set()
    seen_certs: Set[str] = set()
    refs: List[str] = []

    # 1. Verified quantified impact metrics ONLY from deduplicated entries (up to 8 pts; 4 pts each)
    for _, entry in deduped_entries:
        if entry.has_quantified_impact and entry.verified_metric and entry.evidence:
            sig = _norm_fp(entry.verified_metric)
            if sig and sig not in seen_metrics:
                seen_metrics.add(sig)
                refs.append(entry.evidence.source_ref)

    quant_pts = min(Decimal("8"), Decimal(len(seen_metrics)) * Decimal("4"))

    # 2. Qualitative impact strictly from verified POSITIVE excerpts (never LLM summary or negated clauses!) + awards/CP/leadership (2.0 pts each)
    for _, entry in deduped_entries:
        ev = getattr(entry, "evidence", None)
        if ev and ev.excerpt:
            pos_ex = strip_negated_clauses(ev.excerpt)
            if pos_ex and _QUALITATIVE_IMPACT_RE.search(pos_ex):
                sig = _norm_fp(pos_ex[:60])
                if sig and sig not in seen_qualitative:
                    seen_qualitative.add(sig)
                    refs.append(ev.source_ref)

    for ach in (*profile.achievements, *profile.competitive_programming, *profile.leadership):
        if not ach.evidence or not ach.evidence.excerpt:
            continue
        pos_ex = strip_negated_clauses(ach.evidence.excerpt)
        if not pos_ex:
            continue
        sig = _norm_fp(pos_ex[:60])
        if sig and sig not in seen_qualitative:
            seen_qualitative.add(sig)
            refs.append(ach.evidence.source_ref)

    # 3. Self-reported certifications: bounded minor credit (0.5 pts each, capped at 1.0 pt total)
    for cert in profile.certifications:
        if not cert.evidence or not cert.evidence.excerpt:
            continue
        sig = _norm_fp(cert.evidence.excerpt[:60])
        if sig and sig not in seen_certs:
            seen_certs.add(sig)
            refs.append(cert.evidence.source_ref)

    cert_pts = min(Decimal("1"), Decimal(len(seen_certs)) * Decimal("0.5"))
    qual_pts = min(Decimal("7"), Decimal(len(seen_qualitative)) * Decimal("2") + cert_pts)
    exact = _clamp_dec(quant_pts + qual_pts, _D15)
    return {
        "key": "impact_achievements",
        "label": "Demonstrated Impact & Achievements",
        "max_points": 15,
        "exact": exact,
        "subcriteria": {
            "verified_quantified_metrics": str(len(seen_metrics)),
            "quantified_score": str(quant_pts.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
            "qualitative_items": str(len(seen_qualitative)),
            "certifications_self_reported": str(len(seen_certs)),
            "certifications_score": str(cert_pts.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
            "qualitative_score": str(qual_pts.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
        },
        "evidence_refs": sorted(set(refs)),
        "explanation": (
            f"Verified {len(seen_metrics)} quantified metric(s), {len(seen_qualitative)} qualitative/award/CP/leadership item(s), "
            f"and {len(seen_certs)} self-reported certification(s) (0.5 pt each, max 1.0 pt; not independently authenticated). "
            "Academic GPAs, graduation years, versions, and duplicate entries are excluded."
        ),
    }


def _collect_profile_refs(profile: CandidateProfile) -> List[str]:
    refs: Set[str] = set()
    for ev in profile.evidence_references:
        if ev.source_ref:
            refs.add(ev.source_ref)
    for sk in profile.all_verified_skills():
        if sk.evidence and sk.evidence.source_ref:
            refs.add(sk.evidence.source_ref)
    for entry in (*profile.education, *profile.internships, *profile.professional_experience, *profile.projects):
        if entry.evidence and entry.evidence.source_ref:
            refs.add(entry.evidence.source_ref)
    return sorted(refs)[:20]


def _score_structure_and_clarity(profile: CandidateProfile, deduped_entries: List[Tuple[str, object]]) -> dict:
    eq = profile.extraction_quality
    headers = set(eq.section_headers_found or [])

    # 1. Core section organization (any order, alternate names accepted; max 4 pts)
    org = _ZERO
    if "education" in headers or profile.education:
        org += _ONE
    if "skills" in headers or profile.all_verified_skills():
        org += _ONE
    if ({"experience", "internships"} & headers) or profile.professional_experience or profile.internships:
        org += _ONE
    if "projects" in headers or profile.projects:
        org += _ONE

    # 2. Identifiable qualifications & structured entries (max 3 pts)
    ident = _ZERO
    if profile.education:
        ident += Decimal("1.5")
    if deduped_entries:
        ident += Decimal("1.5")

    # 3. Concise, readable description density measured from VERIFIED excerpts only (max 3 pts)
    excerpt_lengths = [
        len(e.evidence.excerpt.split())
        for _, e in deduped_entries
        if getattr(e, "evidence", None) and e.evidence.excerpt and e.evidence.excerpt.strip()
    ]
    if excerpt_lengths:
        avg_words = sum(excerpt_lengths) / len(excerpt_lengths)
        if 6 <= avg_words <= 55:
            clarity = Decimal("3")
        elif avg_words < 6:
            clarity = Decimal("1.5")
        else:
            clarity = Decimal("2")
    elif eq.word_count >= 50:
        clarity = Decimal("1")
    else:
        clarity = _ZERO

    exact = _clamp_dec(org + ident + clarity, _D10)
    return {
        "key": "structure_clarity",
        "label": "Resume Structure & Clarity",
        "max_points": 10,
        "exact": exact,
        "subcriteria": {
            "section_organization": str(org.quantize(Decimal("0.01"))),
            "identifiable_entries": str(ident.quantize(Decimal("0.01"))),
            "description_clarity": str(clarity.quantize(Decimal("0.01"))),
        },
        "evidence_refs": _collect_profile_refs(profile),
        "explanation": "Objective check of section organization, identifiable entries, and verified excerpt readability (no 1-page or PII bonus).",
    }


def _score_machine_readability(profile: CandidateProfile) -> dict:
    eq = profile.extraction_quality

    # 1. Extractable text (max 2 pts)
    text_pts = Decimal("2") if eq.word_count >= 50 else (_ONE if eq.word_count >= 20 else _ZERO)

    # 2. Encoding / CID integrity (max 2 pts)
    if eq.suspected_encoding_issues or eq.cid_artifact_ratio >= 0.02 or eq.non_printable_ratio >= 0.02:
        enc_pts = Decimal("0.5")
    elif eq.cid_artifact_count > 0:
        enc_pts = Decimal("1.5")
    else:
        enc_pts = Decimal("2")

    # 3. Usable section boundaries (max 1 pt).
    # Intentionally NO penalty for multi-column layouts or app-side truncation!
    sec_pts = _ONE if len(eq.section_headers_found or []) >= 2 else Decimal("0.5") if eq.section_headers_found else _ZERO

    exact = _clamp_dec(text_pts + enc_pts + sec_pts, _D5)
    return {
        "key": "machine_readability",
        "label": "Machine Readability",
        "max_points": 5,
        "exact": exact,
        "subcriteria": {
            "text_extractability": str(text_pts.quantize(Decimal("0.01"))),
            "encoding_integrity": str(enc_pts.quantize(Decimal("0.01"))),
            "section_boundaries": str(sec_pts.quantize(Decimal("0.01"))),
        },
        "evidence_refs": _collect_profile_refs(profile),
        "explanation": "Based on PDF text extractability, encoding integrity, and section boundaries. Multi-column layouts and app-side truncation are not penalized.",
    }


def _classify_confidence(
    profile: CandidateProfile,
    role_spec: dict,
    jd_reqs: Sequence[JDRequirement],
    mode: str,
    preferred_only_jd: bool = False,
    deduped_entries_count: int = 0,
) -> Tuple[AssessmentConfidence, List[str]]:
    eq = profile.extraction_quality
    reasons: List[str] = []
    downgrades = 0
    cap_level = "high"

    def _cap(level: str):
        nonlocal cap_level
        rank = {"high": 3, "medium": 2, "low": 1, "insufficient_evidence": 0}
        if rank[level] < rank[cap_level]:
            cap_level = level

    verified_skills_count = len(profile.all_verified_skills())
    verified_claims_total = (
        verified_skills_count
        + deduped_entries_count
        + len(profile.education)
        + len(profile.demonstrated_competencies)
        + len(profile.achievements)
        + len(profile.competitive_programming)
        + len(profile.leadership)
    )

    if verified_claims_total == 0:
        reasons.append("No verified candidate evidence items were extracted; readable PDF text alone does not establish evidence confidence.")
        reasons.append("Note: extraction quality reflects readable PDF text, evidence confidence reflects verified evidence coverage, and claims are not independently authenticated.")
        return "insufficient_evidence", reasons

    if verified_claims_total == 1 or deduped_entries_count == 0:
        reasons.append(f"Limited verified evidence coverage ({verified_claims_total} claim(s), {deduped_entries_count} project/experience entry/entries).")
        downgrades += 1
        _cap("medium")

    if eq.extraction_quality == "low" or profile.extraction_confidence == "low":
        reasons.append("Low PDF extraction quality or low extraction confidence limits reliability.")
        downgrades += 3
        _cap("low")
    elif eq.extraction_quality == "partial" or profile.extraction_confidence == "medium":
        reasons.append("Partial extraction quality or medium extraction confidence.")
        downgrades += 1
        _cap("medium")

    if eq.content_omitted:
        reasons.append("Material resume text exceeded the single-request input budget.")
        downgrades += 2
        _cap("low")
    if eq.suspected_encoding_issues:
        reasons.append("Possible PDF font encoding issues detected.")
        downgrades += 2
        _cap("low")
    if eq.suspected_reading_order_issues:
        reasons.append("Possible PDF reading-order distortion detected.")
        downgrades += 1
        _cap("medium")
    if eq.suspected_multicolumn:
        reasons.append("Multi-column layout detected; reading order may be imperfect.")
        downgrades += 1
        _cap("medium")
    if profile.rejected_claims_count >= 4:
        reasons.append(f"{profile.rejected_claims_count} unsupported or unverified claim(s) excluded from scoring.")
        downgrades += 2
        _cap("low")
    elif profile.rejected_claims_count >= 1:
        reasons.append(f"{profile.rejected_claims_count} unsupported or unverified claim(s) excluded from scoring.")
        downgrades += 1
        _cap("medium")
    if profile.contradictions:
        reasons.append("Contradictory statements were flagged in the resume.")
        downgrades += 1
        _cap("medium")
    if mode == SCORING_MODE_JD and len(jd_reqs) < 2:
        reasons.append("Provided job description contained few concrete technical requirements.")
        downgrades += 1
        _cap("medium")
    if preferred_only_jd:
        reasons.append("Job description listed only preferred skills without explicit required skills.")
        downgrades += 1
        _cap("medium")
    if role_spec.get("role_id") == "custom" and mode == SCORING_MODE_ROLE_ONLY:
        return "insufficient_evidence", ["Custom role lacks catalog requirements without a job description."]

    if downgrades >= 3 or cap_level == "low":
        level: AssessmentConfidence = "low"
    elif downgrades >= 1 or cap_level == "medium":
        level = "medium"
    else:
        level = "high"
        reasons.append("Clean text extraction with verified supporting evidence references.")

    reasons.append("Note: extraction confidence reflects readable PDF text, not independent authentication of resume claims.")
    return level, reasons


def score_resume_assessment(
    profile: CandidateProfile,
    role_spec: dict,
    *,
    target_seniority: str = "unspecified",
    jd_requirements: Optional[Sequence[JDRequirement]] = None,
    jd_provided: bool = False,
    conflicts: Optional[Sequence[str]] = None,
    unsupported_jd_dimensions: Optional[Sequence[str]] = None,
    rubric_version: str = RUBRIC_VERSION,
) -> ResumeAssessmentResult:
    """
    Computes an official, reproducible, Decimal-exact ResumeAssessmentResult.
    Withholds the numerical score honestly when extraction failed, material
    content was omitted, or a custom role lacks job-description context.
    """
    jd_reqs = list(jd_requirements or [])
    mode = SCORING_MODE_JD if (jd_provided and jd_reqs) else SCORING_MODE_ROLE_ONLY
    role_id = role_spec.get("role_id", "custom")
    role_display = role_spec.get("custom_label") or role_spec.get("display_name") or profile.target_role
    eq = profile.extraction_quality

    # Partial extraction fairness: withhold score instead of penalizing lost content.
    omitted_material = bool(eq.content_omitted and (set(eq.omitted_sections or []) & _MATERIAL_SECTIONS))
    severe_encoding = bool(eq.suspected_encoding_issues and eq.extraction_quality == "low")
    if omitted_material or severe_encoding or (eq.word_count == 0 and not profile.all_verified_skills() and not profile.projects):
        reason = (
            "Material sections could not be evaluated within the single-request input budget. Upload a more concise text-readable PDF for a reliable score."
            if omitted_material
            else "PDF text extraction quality was too low for a fair numerical score. Upload a standard text-readable PDF."
        )
        return ResumeAssessmentResult(
            assessment_status="incomplete",
            assessment_mode=mode,
            overall_score=None,
            overall_score_decimal=None,
            score_label="Incomplete",
            role_id=role_id,
            role_display_name=role_display,
            target_role=profile.target_role,
            target_seniority=target_seniority,
            jd_provided=jd_provided,
            extraction_confidence=profile.extraction_confidence,
            assessment_confidence="insufficient_evidence",
            confidence_reasons=[reason],
            rubric_version=rubric_version,
            scoring_engine_version=SCORING_ENGINE_VERSION,
            role_catalog_version=ROLE_CATALOG_VERSION,
            withheld_reason=reason,
            conflicts=list(conflicts or []),
            rejected_claims_count=profile.rejected_claims_count,
            unsupported_jd_dimensions=list(unsupported_jd_dimensions or []),
            explanations=[reason],
            actionable_improvements=["Upload a standard text-readable PDF without font encoding errors or excessive length."],
        )

    # Custom role without JD: never silently score against Software Engineer!
    if role_id == "custom" and not jd_reqs:
        reason = "No rubric profile exists for this custom role. Paste a job description to run an accurate Job Description Match."
        return ResumeAssessmentResult(
            assessment_status="insufficient_context",
            assessment_mode=SCORING_MODE_ROLE_ONLY,
            overall_score=None,
            overall_score_decimal=None,
            score_label="Needs JD",
            role_id="custom",
            role_display_name=role_display,
            target_role=profile.target_role,
            target_seniority=target_seniority,
            jd_provided=jd_provided,
            extraction_confidence=profile.extraction_confidence,
            assessment_confidence="insufficient_evidence",
            confidence_reasons=[reason],
            rubric_version=rubric_version,
            scoring_engine_version=SCORING_ENGINE_VERSION,
            role_catalog_version=ROLE_CATALOG_VERSION,
            withheld_reason=reason,
            conflicts=list(conflicts or []),
            rejected_claims_count=profile.rejected_claims_count,
            unsupported_jd_dimensions=list(unsupported_jd_dimensions or []),
            explanations=[reason],
            actionable_improvements=["Paste the target job description on the Upload page so requirements can be matched directly."],
        )

    deduped_entries, duplicates_removed = _dedupe_evidence_entries(
        profile.professional_experience,
        profile.internships,
        profile.projects,
    )

    c1, matched, unsupported_skills, transferable_notes, pref_only_jd = _score_technical_skills(profile, role_spec, jd_reqs, mode)
    c2 = _score_projects_and_experience(profile, role_spec, jd_reqs, mode, target_seniority, deduped_entries)
    c3, missing_comps = _score_role_competencies(profile, role_spec, jd_reqs, mode, deduped_entries)
    c4 = _score_impact_and_achievements(deduped_entries, profile)
    c5 = _score_structure_and_clarity(profile, deduped_entries)
    c6 = _score_machine_readability(profile)

    categories, overall_score, overall_decimal, applicable_max, raw_dec_str, normalized_partial = _reconcile_categories([c1, c2, c3, c4, c5, c6])
    confidence, conf_reasons = _classify_confidence(
        profile,
        role_spec,
        jd_reqs,
        mode,
        preferred_only_jd=pref_only_jd,
        deduped_entries_count=len(deduped_entries),
    )

    conf_summary = (
        f"Extraction quality: {eq.extraction_quality.title()} | "
        f"Evidence verification confidence: {confidence.replace('_', ' ').title()} | "
        "Authenticity: Resume-reported (not independently authenticated)."
    )

    explanations = [
        f"{c.label}: {'Not Applicable' if not c.applicable else f'{c.awarded_points}/{c.max_points}'} — {c.explanation}"
        for c in categories
    ]
    if normalized_partial:
        explanations.append(
            f"Normalized score: {raw_dec_str} / {applicable_max} applicable points scaled transparently to {overall_score} / 100."
        )
    if unsupported_jd_dimensions:
        explanations.extend(unsupported_jd_dimensions)

    actionable: List[str] = []
    for req in unsupported_skills[:3]:
        actionable.append(f"If you have hands-on experience with {req.label}, demonstrate it inside a project or experience bullet.")
    for comp in missing_comps[:2]:
        actionable.append(f"Add concrete project or internship evidence illustrating {comp.label}.")
    if c4["exact"] < Decimal("8"):
        actionable.append("Where applicable, add measurable outcomes using your real metrics (e.g., latency, throughput, users, or completion results).")

    return ResumeAssessmentResult(
        assessment_status="completed",
        assessment_mode=mode,
        overall_score=overall_score,
        overall_score_decimal=overall_decimal,
        applicable_max_points=applicable_max,
        raw_applicable_score_decimal=raw_dec_str,
        normalized_from_partial_rubric=normalized_partial,
        score_label=get_readiness_label(overall_score),
        categories=categories,
        matched_requirements=matched,
        unsupported_requirements=unsupported_skills + missing_comps,
        transferable_competencies=transferable_notes,
        role_id=role_id,
        role_display_name=role_display,
        target_role=profile.target_role,
        target_seniority=target_seniority,
        jd_provided=jd_provided,
        extraction_confidence=profile.extraction_confidence,
        assessment_confidence=confidence,
        confidence_summary=conf_summary,
        confidence_reasons=conf_reasons,
        rubric_version=rubric_version,
        scoring_engine_version=SCORING_ENGINE_VERSION,
        role_catalog_version=ROLE_CATALOG_VERSION,
        conflicts=list(conflicts or []),
        rejected_claims_count=profile.rejected_claims_count,
        duplicate_entries_removed=duplicates_removed,
        unsupported_jd_dimensions=list(unsupported_jd_dimensions or []),
        explanations=explanations,
        actionable_improvements=actionable,
    )
