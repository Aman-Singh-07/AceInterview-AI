"""
services/problem_bank.py

Safe, version-controlled catalogue service for AceInterview AI's curated coding
problem bank (Phase 5E).

Guarantees:
- Explicit manifest-based registry (`data/coding_problems/manifest.json`).
  Never accepts client-controlled filesystem paths.
- Canonical path containment within authorized problem/solution directories.
- Verification gate: public listing and retrieval expose ONLY problems with
  `verification_status == "verified"`.
- Zero reference-solution leakage: public dicts omit backend solutions;
  `load_reference_solution()` is internal-only for verification harnesses/tests.
- Deterministic role/skill recommendation grounded ONLY in actual session data.
  Never fabricates skills or personalized matches when no profile evidence exists.
- Lightweight mtime-checked in-memory caching (zero LLM calls, zero DB).
"""

import json
import os
import threading
from typing import Any, Dict, List, Optional, Tuple

from schemas.coding import SUPPORTED_LANGUAGES, VALID_DIFFICULTIES
from schemas.problem_bank import (
    MAX_SERIALIZED_PROBLEM_BYTES,
    PROBLEM_BANK_CATALOGUE_VERSION,
    PROBLEM_ID_RE,
    VALID_ROLE_TAGS,
    CodingProblemSpec,
    ProblemBankManifest,
    reference_solution_filename,
    to_public_problem_dict,
    to_session_active_problem,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_PROBLEMS_DIR = os.path.join(REPO_ROOT, "data", "coding_problems")
DEFAULT_SOLUTIONS_DIR = os.path.join(REPO_ROOT, "data", "coding_solutions")
DEFAULT_VERIFICATION_DIR = os.path.join(REPO_ROOT, "data", "coding_verification")

_cache_lock = threading.Lock()
_catalogue_cache: Dict[str, Tuple[Tuple[Any, ...], ProblemBankManifest, Dict[str, CodingProblemSpec]]] = {}

# Transparent keyword mapping from candidate target_role -> canonical role tag
_ROLE_SYNONYMS: List[Tuple[Tuple[str, ...], str]] = [
    (("frontend", "front-end", "ui", "react", "angular", "vue", "web"), "Frontend Engineering"),
    (("backend", "back-end", "api", "server", "django", "flask", "spring", "node", "distributed"), "Backend Engineering"),
    (("ml", "machine learning", "ai", "data scien", "deep learning", "nlp"), "AI/ML Engineering"),
    (("competitive", "algorithm", "cp", "olympiad", "icpc"), "Competitive Programming"),
]


def _canonical_child_path(base_dir: str, relative_parts: Tuple[str, ...]) -> str:
    """Resolves a path strictly inside `base_dir`, rejecting traversal/symlink escapes."""
    real_base = os.path.realpath(base_dir)
    candidate = os.path.realpath(os.path.join(real_base, *relative_parts))
    if os.path.commonpath([real_base, candidate]) != real_base or candidate == real_base:
        raise ValueError("Resolved problem-bank path escaped authorized directory.")
    return candidate


def _dir_signature(problems_dir: str) -> Tuple[Any, ...]:
    manifest_path = os.path.join(problems_dir, "manifest.json")
    try:
        st = os.stat(manifest_path)
        sig: List[Any] = [manifest_path, st.st_mtime_ns, st.st_size]
        with open(manifest_path, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        for entry in raw.get("problems", []) if isinstance(raw, dict) else []:
            fn = entry.get("filename") if isinstance(entry, dict) else None
            if isinstance(fn, str):
                try:
                    fp = _canonical_child_path(problems_dir, (fn,))
                    fst = os.stat(fp)
                    sig.append((fn, fst.st_mtime_ns, fst.st_size))
                except (OSError, ValueError):
                    sig.append((fn, None, None))
        return tuple(sig)
    except (OSError, json.JSONDecodeError, ValueError):
        return (manifest_path, None, None)


def clear_catalogue_cache() -> None:
    with _cache_lock:
        _catalogue_cache.clear()


def load_catalogue(
    problems_dir: str = DEFAULT_PROBLEMS_DIR,
) -> Tuple[ProblemBankManifest, Dict[str, CodingProblemSpec]]:
    """
    Loads and strictly validates `manifest.json` and every registered problem spec.
    Cached per directory mtime signature.
    """
    sig = _dir_signature(problems_dir)
    with _cache_lock:
        cached = _catalogue_cache.get(problems_dir)
        if cached is not None and cached[0] == sig:
            return cached[1], cached[2]

    manifest_path = _canonical_child_path(problems_dir, ("manifest.json",))
    with open(manifest_path, "r", encoding="utf-8") as fh:
        raw_manifest = json.load(fh)
    manifest = ProblemBankManifest(**raw_manifest)

    specs: Dict[str, CodingProblemSpec] = {}
    for entry in manifest.problems:
        spec_path = _canonical_child_path(problems_dir, (entry.filename,))
        with open(spec_path, "r", encoding="utf-8") as fh:
            raw_spec = json.load(fh)
        spec = CodingProblemSpec(**raw_spec)
        if spec.problem_id != entry.problem_id:
            raise ValueError(
                f"Manifest ID '{entry.problem_id}' does not match spec ID '{spec.problem_id}'."
            )
        if spec.problem_version != entry.problem_version:
            raise ValueError(
                f"Manifest version '{entry.problem_version}' does not match spec version '{spec.problem_version}'."
            )
        if spec.verification_status != entry.verification_status:
            raise ValueError(
                f"Manifest verification_status '{entry.verification_status}' disagrees with spec "
                f"'{spec.verification_status}' for '{spec.problem_id}'."
            )
        if spec.difficulty != entry.difficulty:
            raise ValueError(
                f"Manifest difficulty '{entry.difficulty}' disagrees with spec '{spec.difficulty}' for '{spec.problem_id}'."
            )
        specs[spec.problem_id] = spec

    with _cache_lock:
        _catalogue_cache[problems_dir] = (sig, manifest, specs)
    return manifest, specs


def infer_canonical_role_tag(target_role: Optional[str]) -> Optional[str]:
    """Maps a candidate's target role string to a canonical role tag (or None if empty)."""
    if not isinstance(target_role, str) or not target_role.strip():
        return None
    low = target_role.strip().lower()
    for keywords, canonical in _ROLE_SYNONYMS:
        if any(kw in low for kw in keywords):
            return canonical
    if "engineer" in low or "developer" in low or "software" in low:
        return "General Software Engineering"
    return None


def _clean_profile_terms(values: Optional[List[str]]) -> List[str]:
    out: List[str] = []
    for item in values or []:
        if isinstance(item, str):
            cleaned = item.strip()
            if cleaned and cleaned.lower() != "not found":
                out.append(cleaned)
    return out


def compute_recommendation(
    spec: CodingProblemSpec,
    target_role: Optional[str] = None,
    technical_skills: Optional[List[str]] = None,
    missing_skills: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Deterministic, transparent role/skill match explanation using ONLY actual
    available candidate evidence. Never fabricates skills or personalized matches.
    """
    role_tag = infer_canonical_role_tag(target_role)
    known = _clean_profile_terms(technical_skills)
    gaps = _clean_profile_terms(missing_skills)

    role_matched = bool(role_tag and role_tag in spec.role_tags)
    spec_terms_lower = {t.lower(): t for t in (spec.topics + spec.skills)}

    matched_gaps: List[str] = []
    for g in gaps:
        gl = g.lower()
        for sl, original in spec_terms_lower.items():
            if gl in sl or sl in gl:
                if original not in matched_gaps:
                    matched_gaps.append(original)

    matched_known: List[str] = []
    for k in known:
        kl = k.lower()
        for sl, original in spec_terms_lower.items():
            if kl in sl or sl in kl:
                if original not in matched_known:
                    matched_known.append(original)

    score = 0
    if matched_gaps:
        score += 3 * len(matched_gaps)
    if role_matched:
        score += 2
    if matched_known:
        score += len(matched_known)

    topics_text = ", ".join(t.lower() for t in spec.topics[:2])
    reason: Optional[str] = None
    recommended = False

    if matched_gaps:
        recommended = True
        gap_text = ", ".join(matched_gaps[:2])
        reason = f"Recommended because this problem practises {gap_text}, which overlaps with listed skill gaps from your resume analysis."
    elif role_matched:
        recommended = True
        reason = f"Recommended because this problem practises {topics_text}, which relate to your selected role ({role_tag})."
    elif matched_known:
        recommended = True
        kn_text = ", ".join(matched_known[:2])
        reason = f"Related to your recorded skills ({kn_text}) through {topics_text}."

    return {
        "recommended": recommended,
        "match_score": score,
        "matched_role_tag": role_tag if role_matched else None,
        "matched_topics": list(dict.fromkeys(matched_gaps + matched_known)),
        "recommendation_reason": reason,
    }


def list_verified_problems(
    *,
    difficulty: Optional[str] = None,
    topic: Optional[str] = None,
    role: Optional[str] = None,
    query: Optional[str] = None,
    target_role: Optional[str] = None,
    technical_skills: Optional[List[str]] = None,
    missing_skills: Optional[List[str]] = None,
    problems_dir: str = DEFAULT_PROBLEMS_DIR,
) -> Dict[str, Any]:
    """
    Returns public summary metadata for VERIFIED problems only.
    Never returns draft, under_review, rejected problems, or reference solutions.
    """
    if difficulty is not None and difficulty != "" and difficulty not in VALID_DIFFICULTIES:
        raise ValueError(f"Invalid difficulty filter: must be one of {VALID_DIFFICULTIES}.")
    if role is not None and role != "" and role not in VALID_ROLE_TAGS:
        raise ValueError(f"Invalid role filter: must be one of {VALID_ROLE_TAGS}.")

    manifest, specs = load_catalogue(problems_dir)
    verified = [s for s in specs.values() if s.verification_status == "verified"]

    all_topics = sorted({t for s in verified for t in s.topics})
    all_roles = [r for r in VALID_ROLE_TAGS if any(r in s.role_tags for s in verified)]

    q_low = query.strip().lower() if isinstance(query, str) and query.strip() else None
    t_low = topic.strip().lower() if isinstance(topic, str) and topic.strip() else None

    items: List[Dict[str, Any]] = []
    for s in verified:
        if difficulty and s.difficulty != difficulty:
            continue
        if role and role not in s.role_tags:
            continue
        if t_low and not any(t.lower() == t_low for t in s.topics):
            continue
        if q_low:
            haystack = " ".join([s.title, s.problem_id, " ".join(s.topics), " ".join(s.skills)]).lower()
            if q_low not in haystack:
                continue

        rec = compute_recommendation(
            s,
            target_role=target_role,
            technical_skills=technical_skills,
            missing_skills=missing_skills,
        )
        items.append({
            "problem_id": s.problem_id,
            "problem_version": s.problem_version,
            "title": s.title,
            "difficulty": s.difficulty,
            "topics": list(s.topics),
            "role_tags": list(s.role_tags),
            "skills": list(s.skills),
            "expected_time": s.expected_time,
            "expected_time_complexity": s.expected_time_complexity,
            "expected_space_complexity": s.expected_space_complexity,
            "supported_languages": list(s.supported_languages),
            "public_test_count": len(s.public_tests),
            "test_suite_version": s.test_suite_version,
            "provenance": "curated_verified",
            "content_origin": s.content_origin,
            "verification_status": s.verification_status,
            **rec,
        })

    diff_order = {"Easy": 0, "Medium": 1, "Hard": 2}
    items.sort(key=lambda it: (diff_order.get(it["difficulty"], 9), it["problem_id"]))

    return {
        "schema_version": manifest.schema_version,
        "catalogue_version": manifest.catalogue_version or PROBLEM_BANK_CATALOGUE_VERSION,
        "content_origin": manifest.content_origin,
        "total_verified": len(verified),
        "returned_count": len(items),
        "available_difficulties": list(VALID_DIFFICULTIES),
        "available_topics": all_topics,
        "available_roles": all_roles,
        "candidate_role_tag": infer_canonical_role_tag(target_role),
        "problems": items,
    }


def get_verified_problem_spec(
    problem_id: str,
    *,
    problems_dir: str = DEFAULT_PROBLEMS_DIR,
) -> Optional[CodingProblemSpec]:
    """Looks up one verified problem spec strictly through the manifest registry."""
    if not isinstance(problem_id, str) or not PROBLEM_ID_RE.fullmatch(problem_id):
        return None
    _, specs = load_catalogue(problems_dir)
    spec = specs.get(problem_id)
    if spec is None or spec.verification_status != "verified":
        return None
    return spec


def get_verified_problem_public(
    problem_id: str,
    *,
    problems_dir: str = DEFAULT_PROBLEMS_DIR,
) -> Optional[Dict[str, Any]]:
    """Returns safe public JSON payload (zero reference solutions) for a verified problem."""
    spec = get_verified_problem_spec(problem_id, problems_dir=problems_dir)
    if spec is None:
        return None
    payload = to_public_problem_dict(spec)
    encoded_size = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    if encoded_size > MAX_SERIALIZED_PROBLEM_BYTES:
        raise ValueError(f"Serialized problem '{problem_id}' exceeds {MAX_SERIALIZED_PROBLEM_BYTES} bytes.")
    return payload


def build_session_problem_payload(
    problem_id: str,
    *,
    problems_dir: str = DEFAULT_PROBLEMS_DIR,
) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """Returns `(session_active_problem, public_problem_dict)` for a verified problem."""
    spec = get_verified_problem_spec(problem_id, problems_dir=problems_dir)
    if spec is None:
        return None
    return to_session_active_problem(spec), to_public_problem_dict(spec)


def load_reference_solution(
    problem_id: str,
    language: str,
    *,
    problems_dir: str = DEFAULT_PROBLEMS_DIR,
    solutions_dir: str = DEFAULT_SOLUTIONS_DIR,
) -> str:
    """
    INTERNAL ONLY — loads a reference solution for verification harnesses and
    integrity tests. Must NEVER be exposed from a public catalogue API endpoint.
    """
    if not isinstance(problem_id, str) or not PROBLEM_ID_RE.fullmatch(problem_id):
        raise ValueError("Invalid problem_id.")
    if language not in SUPPORTED_LANGUAGES:
        raise ValueError(f"Unsupported language: {language!r}.")
    _, specs = load_catalogue(problems_dir)
    if problem_id not in specs:
        raise KeyError(f"Unknown problem_id: '{problem_id}'.")
    filename = reference_solution_filename(language)
    sol_path = _canonical_child_path(solutions_dir, (problem_id, filename))
    with open(sol_path, "r", encoding="utf-8") as fh:
        return fh.read()


def validate_catalogue_integrity(
    *,
    problems_dir: str = DEFAULT_PROBLEMS_DIR,
    solutions_dir: str = DEFAULT_SOLUTIONS_DIR,
) -> Dict[str, Any]:
    """Runs structural, uniqueness, path-safety, and solution-presence integrity checks."""
    manifest, specs = load_catalogue(problems_dir)
    missing_solutions: List[str] = []
    verified_ids: List[str] = []
    unverified_ids: List[str] = []

    for pid, spec in specs.items():
        if spec.verification_status == "verified":
            verified_ids.append(pid)
        else:
            unverified_ids.append(pid)
        for lang in spec.supported_languages:
            try:
                content = load_reference_solution(
                    pid, lang, problems_dir=problems_dir, solutions_dir=solutions_dir
                )
                if not content.strip():
                    missing_solutions.append(f"{pid}:{lang}:empty")
            except (OSError, ValueError, KeyError):
                missing_solutions.append(f"{pid}:{lang}:missing")

    return {
        "catalogue_version": manifest.catalogue_version,
        "total_problems": len(specs),
        "verified_count": len(verified_ids),
        "unverified_count": len(unverified_ids),
        "verified_ids": sorted(verified_ids),
        "unverified_ids": sorted(unverified_ids),
        "missing_solutions": missing_solutions,
        "ok": len(missing_solutions) == 0,
    }
