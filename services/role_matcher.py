"""
services/role_matcher.py

Pure deterministic role resolution, untrusted Job Description sanitization,
alternative-requirement extraction, and role/seniority/JD conflict detection.

Does NOT call any LLM and NEVER exposes raw JD text in logs or cache keys.
"""

import re
from typing import Dict, List, Optional, Sequence, Tuple

from schemas.candidate_profile import (
    JDRequirement,
    _build_token_regex,
    contains_injection_phrase,
)
from schemas.role_catalog import (
    COMPETENCY_PATTERNS,
    ROLE_CATALOG,
    SKILL_ALIASES,
    canonicalize_skill,
    pattern_matches_text,
    skills_share_category,
)
from utils.pii_redactor import redact_resume_text

MAX_JD_CHARS = 6000

# Lines describing benefits, equal opportunity, or boilerplate marketing — excluded from scoring.
_BOILERPLATE_LINE_RE = re.compile(
    r"(?i)\b("
    r"equal\s+opportunity|affirmative\s+action|without\s+regard\s+to\s+(?:race|gender|religion|age|color|disability|sexual\s+orientation)|"
    r"401\s*\(?k\)?|health\s+insurance|dental\s+and\s+vision|paid\s+time\s+off|parental\s+leave|"
    r"wellness\s+stipend|free\s+lunch|gym\s+membership|stock\s+options|competitive\s+salary|"
    r"we\s+are\s+(?:proud\s+to\s+be|an\s+equal)|benefits\s+include|perks\s+include"
    r")\b"
)

_PREFERRED_HEADER_RE = re.compile(
    r"(?i)\b(?:preferred|nice\s+to\s+have|bonus(?:\s+points|\s+skills)?|plus|good\s+to\s+have|desired)\b"
)
_REQUIRED_HEADER_RE = re.compile(
    r"(?i)\b(?:required|requirements?|qualifications?|must\s+have|minimum\s+qualifications?|basic\s+qualifications?|responsibilities|what\s+you(?:'ll|\s+will)\s+(?:do|bring))\b"
)
_ALT_GROUP_RE = re.compile(
    r"(?i)(?:e\.?g\.?,?\s*)?([A-Za-z0-9+#.\- ]{1,25}(?:\s*(?:,|/|or)\s*[A-Za-z0-9+#.\- ]{1,25}){1,5})(?:\s+or\s+equivalent)?"
)
_SENIOR_JD_RE = re.compile(r"(?i)\b(?:senior|staff|principal|lead\s+engineer|[5-9]\+?\s+years|10\+?\s+years)\b")
_INTERN_JD_RE = re.compile(r"(?i)\b(?:intern(?:ship)?|co-op|summer\s+analyst|currently\s+pursuing)\b")

_SORTED_ALIAS_KEYS = sorted(SKILL_ALIASES.keys(), key=len, reverse=True)
_ALIAS_PATTERNS = [(k, SKILL_ALIASES[k], _build_token_regex(k)) for k in _SORTED_ALIAS_KEYS]


def resolve_role_spec(target_role: Optional[str]) -> dict:
    """
    Resolves a role name/alias to the data-driven ROLE_CATALOG entry.
    Unfamiliar custom roles return the explicit `custom` entry — NEVER
    silently mapping them onto Software Engineer.
    """
    raw = str(target_role or "").strip()
    norm = re.sub(r"\s+", " ", raw).lower()
    if not norm:
        return dict(ROLE_CATALOG["software_engineer"])

    # Direct role_id or display name match
    if norm in ROLE_CATALOG:
        return dict(ROLE_CATALOG[norm])
    for spec in ROLE_CATALOG.values():
        if spec["role_id"] == "custom":
            continue
        if norm == spec["display_name"].lower():
            return dict(spec)
        if norm in [a.lower() for a in spec.get("aliases", [])]:
            return dict(spec)

    # Safe alias substring match only when unambiguous and multi-word
    for spec in ROLE_CATALOG.values():
        if spec["role_id"] == "custom":
            continue
        for alias in spec.get("aliases", []):
            if len(alias) >= 6 and alias.lower() in norm:
                return dict(spec)
        if spec["display_name"].lower() in norm:
            return dict(spec)

    custom_spec = dict(ROLE_CATALOG["custom"])
    custom_spec["custom_label"] = raw[:100]
    return custom_spec


def normalize_job_description(raw_jd: Optional[str]) -> Tuple[str, Optional[str]]:
    """Validates and normalizes optional JD text without modifying technical syntax."""
    if raw_jd is None:
        return "", None
    if not isinstance(raw_jd, str):
        return "", "Job description must be plain text."
    # Strip control characters except newline/tab
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", raw_jd).strip()
    if not cleaned:
        return "", None
    if len(cleaned) > MAX_JD_CHARS:
        return "", f"Job description exceeds the {MAX_JD_CHARS} character limit."
    return cleaned, None


def prepare_jd_lines(raw_jd: Optional[str]) -> List[Tuple[str, str]]:
    """
    Redacts contact PII, drops EEO/benefits/marketing boilerplate and prompt
    injection lines, and numbers lines in the isolated `JD_L<n>` namespace.
    """
    cleaned, err = normalize_job_description(raw_jd)
    if err or not cleaned:
        return []
    redacted, _ = redact_resume_text(cleaned)
    out: List[Tuple[str, str]] = []
    line_num = 0
    for ln in redacted.splitlines():
        s = re.sub(r"\s+", " ", ln).strip()
        if not s or len(s) < 3:
            continue
        if _BOILERPLATE_LINE_RE.search(s):
            continue
        if contains_injection_phrase(s):
            continue
        line_num += 1
        out.append((f"JD_L{line_num}", s))
    return out


_QUALIFICATION_RE = re.compile(
    r"(?i)\b(?:b\.?s\.?|b\.?tech|m\.?s\.?|m\.?tech|bachelor'?s?|master'?s?|phd|degree\s+in|computer\s+science|equivalent\s+experience)\b"
)
_EXPERIENCE_DIM_RE = re.compile(
    r"(?i)\b(?:\d+\+?\s*(?:-\s*\d+)?\s*years?\s+(?:of\s+)?experience|minimum\s+\d+\s+years?)\b"
)


def _skill_spans_in_text(text: str) -> List[Tuple[int, int, str]]:
    """
    Finds non-overlapping canonical skill spans (longest alias first) in text
    order so 'JavaScript' never matches 'Java' and 'React Native' never matches 'React'.
    """
    spans: List[Tuple[int, int, str]] = []
    occupied: List[Tuple[int, int]] = []
    for _, canonical, rx in _ALIAS_PATTERNS:
        for m in rx.finditer(text):
            s, e = m.span()
            if any(not (e <= os_ or s >= oe_) for os_, oe_ in occupied):
                continue
            occupied.append((s, e))
            spans.append((s, e, canonical))
    spans.sort(key=lambda x: x[0])
    # Collapse consecutive identical canonical skills within same clause span
    return spans


def _skills_in_text(text: str) -> List[str]:
    found: List[str] = []
    seen = set()
    for _, _, canonical in _skill_spans_in_text(text):
        if canonical not in seen:
            seen.add(canonical)
            found.append(canonical)
    return found


def _split_clause_skill_groups(clause: str) -> List[List[str]]:
    """
    Distinguishes conjunctions (AND / independent comma items) from true
    alternative (OR) groups deterministically:
      - 'Python or Java'                     -> [['Python', 'Java']]
      - 'PostgreSQL, MySQL or equivalent'    -> [['PostgreSQL', 'MySQL']]
      - 'Python, Flask or Django'            -> [['Python'], ['Flask', 'Django']]
      - 'Python, PostgreSQL, and Docker'     -> [['Python'], ['PostgreSQL'], ['Docker']]
    """
    spans = _skill_spans_in_text(clause)
    if not spans:
        return []
    if len(spans) == 1:
        return [[spans[0][2]]]

    has_equiv_tail = bool(
        re.search(r"(?i)\b(?:or\s+equivalent|or\s+similar|or\s+related|or\s+comparable)\b", clause[spans[-1][1]:])
    )
    groups: List[List[str]] = [[spans[0][2]]]
    seps: List[str] = []

    for i in range(1, len(spans)):
        prev_end = spans[i - 1][1]
        cur_start = spans[i][0]
        cur_skill = spans[i][2]
        sep = clause[prev_end:cur_start]
        sep_low = sep.lower()
        seps.append(sep_low)

        is_explicit_or = bool(re.search(r"\bor\b|\beither\b|\bvs\.?\b|/", sep_low))
        is_explicit_and = bool(re.search(r"\band\b|\bplus\b|\bas\s+well\s+as\b|&", sep_low))

        if is_explicit_or and not is_explicit_and:
            if cur_skill not in groups[-1]:
                groups[-1].append(cur_skill)
        elif is_explicit_and:
            groups.append([cur_skill])
        else:
            # Comma/whitespace separator: hold as independent unless merged below
            groups.append([cur_skill])

    # Merge comma-preceding skills into an adjacent OR group ONLY when they share
    # the same transferable family or programming-language class!
    # E.g. 'PostgreSQL, MySQL or equivalent' -> [['PostgreSQL', 'MySQL']]
    #      'Java, Python, or Go'             -> [['Java', 'Python', 'Go']]
    #      'Python, Flask or Django'         -> [['Python'], ['Flask', 'Django']]
    merged: List[List[str]] = []
    if has_equiv_tail:
        # Check trailing group chain sharing category
        chain = [spans[-1][2]]
        idx = len(spans) - 2
        while idx >= 0:
            sep_low = seps[idx]
            if re.search(r"\band\b|\bplus\b|&", sep_low):
                break
            if skills_share_category(spans[idx][2], chain[0]):
                if spans[idx][2] not in chain:
                    chain.insert(0, spans[idx][2])
                idx -= 1
            else:
                break
        if idx >= 0:
            # Recursively preserve earlier independent skills
            prefix_text = clause[:spans[idx][1]]
            merged.extend(_split_clause_skill_groups(prefix_text))
        merged.append(chain)
        return merged

    # General backward fold: if a group has >= 2 alternatives (came from explicit 'or')
    # and the immediately preceding comma-separated singleton shares category (NOT joined by explicit 'and'), fold it in.
    grp_start_idx = 0
    for grp in groups:
        orig_len = len(grp)
        sep_before = seps[grp_start_idx - 1] if grp_start_idx > 0 and (grp_start_idx - 1) < len(seps) else ""
        explicit_and_before = bool(re.search(r"\band\b|\bplus\b|\bas\s+well\s+as\b|&", sep_before))
        if (
            merged
            and not explicit_and_before
            and len(merged[-1]) == 1
            and orig_len >= 2
            and all(skills_share_category(merged[-1][0], alt) for alt in grp)
        ):
            prev_cand = merged[-1][0]
            if prev_cand not in grp:
                grp.insert(0, prev_cand)
            merged[-1] = grp
        else:
            merged.append(grp)
        grp_start_idx += orig_len

    # Deduplicate singletons preserving order
    final: List[List[str]] = []
    seen_sigs = set()
    for g in merged:
        uniq = list(dict.fromkeys(g))
        sig = tuple(sorted(uniq))
        if sig not in seen_sigs:
            seen_sigs.add(sig)
            final.append(uniq)
    return final


def extract_deterministic_jd_requirements(
    jd_lines: Sequence[Tuple[str, str]],
) -> List[JDRequirement]:
    """
    Extracts structured required/preferred skill groups (preserving explicit
    alternative clauses like 'Java or Python' and 'PostgreSQL, MySQL or
    equivalent' while keeping 'Python, Flask or Django' as Python AND
    (Flask OR Django)) and non-tool competencies strictly from `JD_L<n>` lines.
    """
    if not jd_lines:
        return []

    reqs: List[JDRequirement] = []
    seen_skill_groups = set()
    seen_comps = set()
    current_tier = "required"

    for ref, text in jd_lines:
        has_inline_skills = bool(_skills_in_text(text))
        if len(text) <= 65 and _PREFERRED_HEADER_RE.search(text) and not _REQUIRED_HEADER_RE.search(text):
            current_tier = "preferred"
            if not has_inline_skills:
                continue
        elif len(text) <= 65 and _REQUIRED_HEADER_RE.search(text):
            current_tier = "required"
            if not has_inline_skills:
                continue

        line_tier = current_tier
        if _PREFERRED_HEADER_RE.search(text):
            line_tier = "preferred"

        clauses = re.split(r"[;.]|\band\b(?=\s+(?:experience|proficiency|knowledge|strong|[A-Z]))", text)
        for cl in clauses:
            cl_str = cl.strip()
            if not cl_str:
                continue
            for grp in _split_clause_skill_groups(cl_str):
                sig = (line_tier, tuple(sorted(grp)))
                if sig in seen_skill_groups:
                    continue
                seen_skill_groups.add(sig)
                label = " / ".join(grp[:4]) if len(grp) > 1 else grp[0]
                reqs.append(JDRequirement(
                    label=label,
                    tier=line_tier,
                    kind="skill_group",
                    alternatives=grp[:8],
                    source_ref=ref,
                    excerpt=text[:240],
                ))

        for comp_key, kw_tuple in COMPETENCY_PATTERNS.items():
            if comp_key in seen_comps:
                continue
            if any(pattern_matches_text(kw, text) for kw in kw_tuple):
                seen_comps.add(comp_key)
                reqs.append(JDRequirement(
                    label=comp_key.replace("_", " ").title(),
                    tier=line_tier,
                    kind="competency",
                    alternatives=[comp_key],
                    source_ref=ref,
                    excerpt=text[:240],
                ))

    return reqs[:40]


def extract_unsupported_jd_dimensions(jd_lines: Sequence[Tuple[str, str]]) -> List[str]:
    """Discloses JD qualification/experience constraints that are not auto-scored numerically."""
    if not jd_lines:
        return []
    combined = " ".join(t for _, t in jd_lines)
    notes: List[str] = []
    if _QUALIFICATION_RE.search(combined):
        notes.append("Degree/academic qualification requirements mentioned in the JD are not automatically scored.")
    if _EXPERIENCE_DIM_RE.search(combined):
        notes.append("Explicit years-of-experience thresholds in the JD are not auto-verified or scored numerically.")
    return notes


def detect_role_seniority_jd_conflicts(
    role_spec: dict,
    target_seniority: str,
    jd_lines: Sequence[Tuple[str, str]],
) -> List[str]:
    """
    Flags explicit conflicts between selected role/seniority and supplied JD
    without silently overriding the user's selected role.
    """
    if not jd_lines:
        return []
    combined = " ".join(t for _, t in jd_lines)
    conflicts: List[str] = []

    if target_seniority in ("intern", "entry_level") and _SENIOR_JD_RE.search(combined) and not _INTERN_JD_RE.search(combined):
        conflicts.append(
            "Selected target seniority is internship/entry-level, while the job description references senior or 5+ years of experience."
        )
    elif target_seniority == "senior" and _INTERN_JD_RE.search(combined) and not _SENIOR_JD_RE.search(combined):
        conflicts.append(
            "Selected target seniority is senior, while the job description appears to describe an internship role."
        )

    role_id = role_spec.get("role_id")
    if role_id == "frontend_developer":
        jd_lower = combined.lower()
        if ("backend engineer" in jd_lower or "backend developer" in jd_lower) and "frontend" not in jd_lower:
            conflicts.append("Selected role is Frontend Developer, while the job description describes a Backend role.")
    elif role_id == "backend_developer":
        jd_lower = combined.lower()
        if ("frontend engineer" in jd_lower or "frontend developer" in jd_lower) and "backend" not in jd_lower:
            conflicts.append("Selected role is Backend Developer, while the job description describes a Frontend role.")

    return conflicts


def merge_jd_requirements(
    det_reqs: Sequence[JDRequirement],
    ai_reqs: Sequence[JDRequirement],
) -> List[JDRequirement]:
    """Combines deterministic and strictly verified AI-extracted JD requirements without duplicates."""
    merged: List[JDRequirement] = list(det_reqs)
    seen = {
        (r.kind, r.tier, tuple(sorted(canonicalize_skill(a) for a in r.alternatives)))
        for r in merged
    }
    for req in ai_reqs:
        key = (req.kind, req.tier, tuple(sorted(canonicalize_skill(a) for a in req.alternatives)))
        if key not in seen:
            seen.add(key)
            merged.append(req)
    return merged[:40]
