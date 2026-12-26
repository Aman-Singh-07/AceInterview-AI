"""
tools/phase3e_benchmark.py

Reproducible, zero-dependency, offline synthetic benchmark harness evaluating
AceInterview AI Phase 3B extraction/evidence verification, Phase 3C deterministic
scoring/JD matching, and Phase 3D dashboard presenter compatibility.

Does NOT modify scoring logic or call any external/live LLM service.
"""

import argparse
from collections import Counter
from decimal import Decimal
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from typing import Dict, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import pydantic  # noqa: E402
from schemas.candidate_profile import (  # noqa: E402
    CANDIDATE_SCHEMA_VERSION,
    EXTRACTION_VERSION,
    RESUME_PROMPT_VERSION,
    ROLE_CATALOG_VERSION,
    RUBRIC_VERSION,
    SCORING_ENGINE_VERSION,
    verify_and_build_candidate_profile,
    verify_and_build_jd_requirements,
)
from services.ats_scorer import score_resume_assessment  # noqa: E402
from services.dashboard_presenter import build_dashboard_evidence_view  # noqa: E402
from services.role_matcher import (  # noqa: E402
    detect_role_seniority_jd_conflicts,
    extract_deterministic_jd_requirements,
    extract_unsupported_jd_dimensions,
    merge_jd_requirements,
    prepare_jd_lines,
    resolve_role_spec,
)

DEFAULT_DATASET = REPO_ROOT / "tests" / "fixtures" / "phase3e" / "benchmark_dataset_v1_1.json"
DEFAULT_SEEDS = (7, 42, 2026, 54321, 31415926)
APPROVED_WEIGHTS = [
    ("technical_skills", 25),
    ("projects_experience", 25),
    ("role_competencies", 20),
    ("impact_achievements", 15),
    ("structure_clarity", 10),
    ("machine_readability", 5),
]
CROSS_ROLE_MATRIX_TARGETS = (
    "Backend Developer",
    "Frontend Developer",
    "Machine Learning Engineer",
    "Data Analyst",
    "DevOps Engineer",
    "Mobile Developer",
    "Full Stack Developer",
)


def _prf(tp: int, fp: int, fn: int) -> dict:
    prec = (tp / (tp + fp)) if (tp + fp) > 0 else None
    rec = (tp / (tp + fn)) if (tp + fn) > 0 else None
    f1 = (2 * prec * rec / (prec + rec)) if (prec is not None and rec is not None and (prec + rec) > 0) else None
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(prec, 4) if prec is not None else None,
        "recall": round(rec, 4) if rec is not None else None,
        "f1": round(f1, 4) if f1 is not None else None,
    }


def _set_counts(expected_items: Sequence[str], actual_items: Sequence[str]) -> Tuple[int, int, int]:
    exp_s = {s.strip().lower() for s in expected_items if isinstance(s, str) and s.strip()}
    act_s = {s.strip().lower() for s in actual_items if isinstance(s, str) and s.strip()}
    return len(exp_s & act_s), len(act_s - exp_s), len(exp_s - act_s)


def _distribution(values: Sequence[float]) -> dict:
    if not values:
        return {"count": 0, "min": None, "max": None, "mean": None, "median": None}
    sv = sorted(values)
    n = len(sv)
    med = sv[n // 2] if n % 2 == 1 else (sv[n // 2 - 1] + sv[n // 2]) / 2.0
    return {
        "count": n,
        "min": round(float(sv[0]), 2),
        "max": round(float(sv[-1]), 2),
        "mean": round(sum(sv) / n, 2),
        "median": round(float(med), 2),
    }


def evaluate_case(case: dict) -> dict:
    source_lines = [(r, s, t) for r, s, t in case["source_lines"]]
    jd_text = case.get("jd_text") or ""
    jd_lines = prepare_jd_lines(jd_text) if jd_text else []
    jd_provided = bool(jd_text.strip())
    role_spec = resolve_role_spec(case["target_role"])

    profile, rejected_count, profile_warnings = verify_and_build_candidate_profile(
        case["raw_profile"],
        target_role=case["target_role"],
        source_lines=source_lines,
        extraction_metadata=case.get("extraction_metadata"),
        target_seniority=case.get("target_seniority", "unspecified"),
        jd_provided=jd_provided,
    )
    det_jd = extract_deterministic_jd_requirements(jd_lines)
    ai_jd = verify_and_build_jd_requirements(case.get("raw_jd_requirements"), jd_lines)
    combined_jd = merge_jd_requirements(det_jd, ai_jd)
    conflicts = detect_role_seniority_jd_conflicts(role_spec, case.get("target_seniority", "unspecified"), jd_lines)
    unsup_dims = extract_unsupported_jd_dimensions(jd_lines)

    assessment = score_resume_assessment(
        profile,
        role_spec,
        target_seniority=case.get("target_seniority", "unspecified"),
        jd_requirements=combined_jd,
        jd_provided=jd_provided,
        conflicts=conflicts,
        unsupported_jd_dimensions=unsup_dims,
    )

    # Verify Phase 3D presenter compatibility on every benchmark output without exception.
    view_data = {
        "target_role": case["target_role"],
        "target_seniority": case.get("target_seniority", "unspecified"),
        "jd_provided": jd_provided,
        "ats_score": assessment.overall_score,
        "candidate_profile": profile.model_dump(mode="json"),
        "extraction_quality": profile.extraction_quality.model_dump(mode="json"),
        "resume_assessment": assessment.model_dump(mode="json"),
        "assessment_status": assessment.assessment_status,
        "assessment_confidence": assessment.assessment_confidence,
        "rejected_claims_count": rejected_count,
        "profile_warnings": profile_warnings,
    }
    dash_view = build_dashboard_evidence_view(view_data)

    # Collect assertions (mandatory vs diagnostic score-range checks).
    expected = case.get("expected") or {}
    mandatory_failures: List[str] = []
    diagnostic_notes: List[str] = []

    if "assessment_status" in expected and assessment.assessment_status != expected["assessment_status"]:
        mandatory_failures.append(f"assessment_status: expected={expected['assessment_status']} actual={assessment.assessment_status}")
    if expected.get("overall_score_is_none") and assessment.overall_score is not None:
        mandatory_failures.append(f"overall_score: expected=None actual={assessment.overall_score}")
    if "applicable_max_points" in expected and assessment.applicable_max_points != expected["applicable_max_points"]:
        mandatory_failures.append(f"applicable_max_points: expected={expected['applicable_max_points']} actual={assessment.applicable_max_points}")
    if "normalized_from_partial_rubric" in expected and assessment.normalized_from_partial_rubric != expected["normalized_from_partial_rubric"]:
        mandatory_failures.append(f"normalized_from_partial_rubric: expected={expected['normalized_from_partial_rubric']} actual={assessment.normalized_from_partial_rubric}")
    if "confidence_in" in expected and assessment.assessment_confidence not in expected["confidence_in"]:
        mandatory_failures.append(f"assessment_confidence: expected in {expected['confidence_in']} actual={assessment.assessment_confidence}")

    cat_map = {c.key: c for c in assessment.categories}
    if assessment.categories:
        weights = [(c.key, c.max_points) for c in assessment.categories]
        if weights != APPROVED_WEIGHTS:
            mandatory_failures.append(f"rubric_weights changed: {weights}")

    for na_key in expected.get("na_categories") or []:
        if na_key not in cat_map or cat_map[na_key].applicable is not False or cat_map[na_key].awarded_points is not None:
            mandatory_failures.append(f"category {na_key} expected N/A, got {cat_map.get(na_key)}")

    for c_key, exact_val in (expected.get("category_exact") or {}).items():
        if c_key not in cat_map or cat_map[c_key].awarded_points != exact_val:
            mandatory_failures.append(f"category {c_key}: expected=={exact_val} actual={cat_map.get(c_key).awarded_points if c_key in cat_map else 'missing'}")

    for c_key, min_val in (expected.get("category_min") or {}).items():
        if c_key not in cat_map or (cat_map[c_key].awarded_points or 0) < min_val:
            mandatory_failures.append(f"category {c_key}: expected>={min_val} actual={cat_map.get(c_key).awarded_points if c_key in cat_map else 'missing'}")

    for c_key, max_val in (expected.get("category_max") or {}).items():
        if c_key not in cat_map or (cat_map[c_key].awarded_points or 0) > max_val:
            mandatory_failures.append(f"category {c_key}: expected<={max_val} actual={cat_map.get(c_key).awarded_points if c_key in cat_map else 'missing'}")

    for c_key, sc_exp in (expected.get("subcriteria_eq") or {}).items():
        for sk, sv in sc_exp.items():
            actual_sv = cat_map[c_key].subcriteria.get(sk) if c_key in cat_map else None
            if actual_sv != sv:
                mandatory_failures.append(f"subcriteria {c_key}.{sk}: expected={sv} actual={actual_sv}")

    if "valid_graduation_year" in expected and profile.graduation_year != expected["valid_graduation_year"]:
        mandatory_failures.append(f"graduation_year: expected={expected['valid_graduation_year']} actual={profile.graduation_year}")

    if "expected_rejected_count" in expected and rejected_count != expected["expected_rejected_count"]:
        mandatory_failures.append(f"rejected_claims_count: expected={expected['expected_rejected_count']} actual={rejected_count}")

    for w in expected.get("expect_warnings_include") or []:
        if w not in profile_warnings:
            mandatory_failures.append(f"missing expected profile warning: {w} (actual={profile_warnings})")

    if expected.get("expect_conflicts") and not assessment.conflicts:
        mandatory_failures.append("expected role/seniority/JD conflict flag, got none")

    if "expect_unsupported_jd_dims_min" in expected and len(assessment.unsupported_jd_dimensions) < expected["expect_unsupported_jd_dims_min"]:
        mandatory_failures.append(f"unsupported_jd_dimensions: expected>={expected['expect_unsupported_jd_dims_min']} actual={len(assessment.unsupported_jd_dimensions)}")

    if "expect_duplicates_removed_min" in expected and assessment.duplicate_entries_removed < expected["expect_duplicates_removed_min"]:
        mandatory_failures.append(f"duplicate_entries_removed: expected>={expected['expect_duplicates_removed_min']} actual={assessment.duplicate_entries_removed}")

    if "experience_level_not" in expected and profile.experience_level in expected["experience_level_not"]:
        mandatory_failures.append(f"experience_level {profile.experience_level} should not be in {expected['experience_level_not']}")

    actual_skills = profile.all_verified_skill_names()
    actual_usage = {s.name: s.usage for s in profile.all_verified_skills()}
    actual_projects = [p.title for p in profile.projects]
    actual_experiences = [e.title for e in (*profile.internships, *profile.professional_experience)]
    actual_certs = [c.description for c in profile.certifications]
    actual_achs = [a.description for a in profile.achievements]
    actual_comps = [c.competency for c in profile.demonstrated_competencies]

    if "valid_skills" in expected:
        tp, fp, fn = _set_counts(expected["valid_skills"], actual_skills)
        if fp or fn:
            mandatory_failures.append(f"valid_skills mismatch: expected={expected['valid_skills']} actual={actual_skills}")

    if "skill_usage" in expected:
        for sk_name, exp_u in expected["skill_usage"].items():
            act_u = next((v for k, v in actual_usage.items() if k.lower() == sk_name.lower()), None)
            if act_u != exp_u:
                mandatory_failures.append(f"skill_usage[{sk_name}]: expected={exp_u} actual={act_u}")

    for field_name, actual_list in (
        ("valid_projects", actual_projects),
        ("valid_experiences", actual_experiences),
        ("valid_certifications", actual_certs),
        ("valid_achievements", actual_achs),
        ("valid_competencies", actual_comps),
    ):
        if field_name in expected:
            _, fp, fn = _set_counts(expected[field_name], actual_list)
            if fp or fn:
                mandatory_failures.append(f"{field_name} mismatch: expected={expected[field_name]} actual={actual_list}")

    matched_labels = {r.label.lower() for r in assessment.matched_requirements}
    unsup_labels = {r.label.lower() for r in assessment.unsupported_requirements}
    for ml in expected.get("expected_matched_labels") or []:
        if ml.lower() not in matched_labels:
            mandatory_failures.append(f"expected matched requirement '{ml}' missing (matched={sorted(matched_labels)})")
    for ul in expected.get("expected_unsupported_labels") or []:
        if ul.lower() not in unsup_labels:
            mandatory_failures.append(f"expected unsupported requirement '{ul}' missing (unsupported={sorted(unsup_labels)})")

    # Never allow unverified evidence objects inside Phase 3D presenter output.
    for cat_v in dash_view["categories"]:
        if not cat_v["applicable"] and cat_v["evidence_items"]:
            mandatory_failures.append(f"presenter leaked evidence on N/A category {cat_v['key']}")

    # Diagnostic score-range check (reported transparently without hiding actual score).
    if "score_range" in expected and assessment.overall_score is not None:
        lo, hi = expected["score_range"]
        if not (lo <= assessment.overall_score <= hi):
            diagnostic_notes.append(f"score_range diagnostic: expected [{lo}, {hi}], actual={assessment.overall_score}")

    # Collect per-dimension annotated extraction counts where expected ground truth exists.
    extraction_counts = {}
    if "valid_skills" in expected:
        extraction_counts["skills"] = _set_counts(expected["valid_skills"], actual_skills)
    if "skill_usage" in expected:
        tp = fp = fn = 0
        for sk_name, exp_u in expected["skill_usage"].items():
            act_u = next((v for k, v in actual_usage.items() if k.lower() == sk_name.lower()), None)
            if exp_u == "demonstrated":
                if act_u == "demonstrated":
                    tp += 1
                else:
                    fn += 1
            elif act_u == "demonstrated":
                fp += 1
        extraction_counts["usage_demonstrated"] = (tp, fp, fn)
    if "valid_projects" in expected:
        extraction_counts["projects"] = _set_counts(expected["valid_projects"], actual_projects)
    if "valid_experiences" in expected:
        extraction_counts["experiences"] = _set_counts(expected["valid_experiences"], actual_experiences)
    if "valid_graduation_year" in expected:
        eg = expected["valid_graduation_year"]
        ag = profile.graduation_year
        if eg is None and ag is None:
            extraction_counts["graduation_year"] = (0, 0, 0)
        elif eg is None and ag is not None:
            extraction_counts["graduation_year"] = (0, 1, 0)
        elif eg is not None and ag == eg:
            extraction_counts["graduation_year"] = (1, 0, 0)
        else:
            extraction_counts["graduation_year"] = (0, 1 if ag is not None else 0, 1)
    if "valid_certifications" in expected:
        extraction_counts["certifications"] = _set_counts(expected["valid_certifications"], actual_certs)
    if "valid_achievements" in expected:
        extraction_counts["achievements"] = _set_counts(expected["valid_achievements"], actual_achs)
    if "valid_competencies" in expected:
        extraction_counts["competencies"] = _set_counts(expected["valid_competencies"], actual_comps)
    if "expected_rejected_count" in expected:
        er = expected["expected_rejected_count"]
        tp_rej = min(er, rejected_count)
        fp_rej = max(0, rejected_count - er)
        fn_rej = max(0, er - rejected_count)
        extraction_counts["adversarial_rejections"] = (tp_rej, fp_rej, fn_rej)

    # Confirm exact Decimal reconciliation when applicable_max == 100.
    if assessment.assessment_status == "completed" and assessment.applicable_max_points == 100:
        cat_sum = sum(c.awarded_points for c in assessment.categories if c.applicable and c.awarded_points is not None)
        if cat_sum != assessment.overall_score:
            mandatory_failures.append(f"category sum {cat_sum} != overall_score {assessment.overall_score}")

    return {
        "id": case["id"],
        "group": case["group"],
        "label": case["label"],
        "role": case["target_role"],
        "seniority": case.get("target_seniority", "unspecified"),
        "jd_mode": assessment.assessment_mode,
        "assessment_status": assessment.assessment_status,
        "overall_score": assessment.overall_score,
        "overall_score_decimal": assessment.overall_score_decimal,
        "raw_applicable_score_decimal": assessment.raw_applicable_score_decimal,
        "applicable_max_points": assessment.applicable_max_points,
        "normalized_from_partial_rubric": assessment.normalized_from_partial_rubric,
        "assessment_confidence": assessment.assessment_confidence,
        "extraction_quality": profile.extraction_quality.extraction_quality,
        "experience_level": profile.experience_level,
        "graduation_year": profile.graduation_year,
        "rejected_claims_count": rejected_count,
        "duplicate_entries_removed": assessment.duplicate_entries_removed,
        "profile_warnings": list(profile_warnings),
        "conflicts_count": len(assessment.conflicts),
        "unsupported_jd_dimensions_count": len(assessment.unsupported_jd_dimensions),
        "categories": {
            c.key: {
                "applicable": c.applicable,
                "awarded": c.awarded_points,
                "max": c.max_points,
                "exact": c.exact_decimal,
                "refs_count": len(c.evidence_refs),
                "subcriteria": dict(c.subcriteria),
            }
            for c in assessment.categories
        },
        "expected_rationale": expected.get("rationale", ""),
        "passed": len(mandatory_failures) == 0,
        "mandatory_failures": mandatory_failures,
        "diagnostic_notes": diagnostic_notes,
        "extraction_counts": extraction_counts,
    }


def _evaluate_relative_invariants(invariants: Sequence[dict], by_id: Dict[str, dict]) -> List[dict]:
    out = []
    for inv in invariants:
        left = by_id.get(inv["left"])
        right = by_id.get(inv["right"])
        if not left or not right:
            out.append({"id": inv["id"], "passed": True, "skipped": True, "reason": "filtered group"})
            continue
        t = inv["type"]
        if t in ("score_gt", "score_lt", "score_le"):
            lv, rv = left["overall_score"], right["overall_score"]
            ok = (lv is not None and rv is not None) and (
                lv > rv if t == "score_gt" else (lv < rv if t == "score_lt" else lv <= rv)
            )
            detail = f"{inv['left']}={lv} vs {inv['right']}={rv}"
        elif t == "category_gt":
            ck = inv["category"]
            lv = left["categories"].get(ck, {}).get("awarded")
            rv = right["categories"].get(ck, {}).get("awarded")
            ok = (lv is not None and rv is not None and lv > rv)
            detail = f"{inv['left']}.{ck}={lv} vs {inv['right']}.{ck}={rv}"
        else:
            ok = False
            detail = f"unknown invariant type {t}"
        out.append({
            "id": inv["id"],
            "description": inv["description"],
            "passed": bool(ok),
            "skipped": False,
            "detail": detail,
        })
    return out


def _build_cross_role_matrix(cases: Sequence[dict]) -> dict:
    anchors = {c["id"]: c for c in cases if c["id"] in ("C01_role_backend", "C02_role_frontend", "C03_role_ml_engineer")}
    matrix: Dict[str, Dict[str, Optional[int]]] = {}
    invariants: List[dict] = []
    for cid, c in sorted(anchors.items()):
        prof, _, _ = verify_and_build_candidate_profile(
            c["raw_profile"],
            target_role=c["target_role"],
            source_lines=[(r, s, t) for r, s, t in c["source_lines"]],
            extraction_metadata=c.get("extraction_metadata"),
            target_seniority=c.get("target_seniority", "entry_level"),
        )
        row: Dict[str, Optional[int]] = {}
        for role_name in CROSS_ROLE_MATRIX_TARGETS:
            res = score_resume_assessment(prof, resolve_role_spec(role_name), target_seniority=c.get("target_seniority", "entry_level"))
            row[role_name] = res.overall_score
        matrix[cid] = row
        home = c["target_role"]
        home_score = row[home]
        for other_role, other_score in row.items():
            if other_role == home or other_role == "Full Stack Developer":
                continue
            invariants.append({
                "profile": cid,
                "home_role": home,
                "other_role": other_role,
                "home_score": home_score,
                "other_score": other_score,
                "passed": (home_score is not None and other_score is not None and home_score > other_score),
            })
    return {"matrix": matrix, "home_role_dominance_checks": invariants}


def run_benchmark(
    dataset_path: Path = DEFAULT_DATASET,
    groups: Optional[Sequence[str]] = None,
) -> dict:
    dataset = json.loads(Path(dataset_path).read_text(encoding="utf-8"))
    selected_groups = {g.upper() for g in groups} if groups else None
    cases = [
        c for c in dataset["cases"]
        if (selected_groups is None or c["group"].upper() in selected_groups)
    ]

    case_results = [evaluate_case(c) for c in cases]
    by_id = {r["id"]: r for r in case_results}

    # Aggregate extraction P/R/F1 per dimension independently.
    dim_totals: Dict[str, List[int]] = {}
    for r in case_results:
        for dim, (tp, fp, fn) in r.pop("extraction_counts").items():
            cur = dim_totals.setdefault(dim, [0, 0, 0])
            cur[0] += tp
            cur[1] += fp
            cur[2] += fn
    extraction_metrics = {dim: _prf(v[0], v[1], v[2]) for dim, v in sorted(dim_totals.items())}

    overall_scores = [r["overall_score"] for r in case_results if r["overall_score"] is not None]
    cat_dists: Dict[str, dict] = {}
    for key, _ in APPROVED_WEIGHTS:
        vals = [
            r["categories"][key]["awarded"]
            for r in case_results
            if key in r["categories"] and r["categories"][key]["applicable"] and r["categories"][key]["awarded"] is not None
        ]
        cat_dists[key] = _distribution(vals)

    conf_dist = dict(sorted(Counter(r["assessment_confidence"] for r in case_results).items()))
    rel_invariants = _evaluate_relative_invariants(dataset.get("relative_invariants") or [], by_id)
    cross_role = _build_cross_role_matrix(dataset["cases"]) if (selected_groups is None or "C" in selected_groups) else None

    failed_cases = [r["id"] for r in case_results if not r["passed"]]
    failed_invariants = [i["id"] for i in rel_invariants if not i["skipped"] and not i["passed"]]
    cross_role_failures = [x for x in (cross_role["home_role_dominance_checks"] if cross_role else []) if not x["passed"]]
    diagnostic_warnings = [
        {"id": r["id"], "notes": r["diagnostic_notes"]}
        for r in case_results
        if r["diagnostic_notes"]
    ]

    return {
        "benchmark_version": dataset.get("benchmark_version", "phase3e-v1.0"),
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "pydantic": pydantic.__version__,
        },
        "versions": {
            "extraction_version": EXTRACTION_VERSION,
            "prompt_version": RESUME_PROMPT_VERSION,
            "candidate_schema_version": CANDIDATE_SCHEMA_VERSION,
            "rubric_version": RUBRIC_VERSION,
            "scoring_engine_version": SCORING_ENGINE_VERSION,
            "role_catalog_version": ROLE_CATALOG_VERSION,
        },
        "total_cases": len(case_results),
        "passed_cases": len(case_results) - len(failed_cases),
        "failed_cases": failed_cases,
        "relative_invariants": rel_invariants,
        "failed_relative_invariants": failed_invariants,
        "diagnostic_warnings": diagnostic_warnings,
        "extraction_metrics": extraction_metrics,
        "overall_score_distribution": _distribution(overall_scores),
        "category_score_distributions": cat_dists,
        "confidence_distribution": conf_dist,
        "cross_role_matrix": cross_role,
        "cross_role_dominance_failures": cross_role_failures,
        "rejection_reason_limitation": (
            "CandidateProfile/verify_and_build_candidate_profile reports aggregate rejected_claims_count "
            "and profile_warnings without per-claim structured rejection-reason codes."
        ),
        "cases": case_results,
    }


def check_multi_seed_determinism(
    dataset_path: Path = DEFAULT_DATASET,
    seeds: Sequence[int] = DEFAULT_SEEDS,
) -> dict:
    code = (
        "import json, sys; from pathlib import Path; "
        f"sys.path.insert(0, {str(REPO_ROOT)!r}); "
        "from tools.phase3e_benchmark import run_benchmark; "
        f"r = run_benchmark(Path({str(dataset_path)!r})); "
        "r.pop('environment', None); "
        "print(json.dumps(r, sort_keys=True))"
    )
    outputs: Dict[int, str] = {}
    for seed in seeds:
        env = dict(os.environ)
        env["PYTHONHASHSEED"] = str(seed)
        proc = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
        outputs[seed] = proc.stdout.strip()
    baseline = outputs[seeds[0]]
    diffs: List[str] = []
    for seed in seeds[1:]:
        if outputs[seed] != baseline:
            diffs.append(f"seed {seed} differed from seed {seeds[0]}")
    return {"seeds": list(seeds), "deterministic": len(diffs) == 0, "diffs": diffs}


def render_markdown_summary(report: dict, determinism: Optional[dict] = None) -> str:
    lines = [
        f"# Phase 3E Synthetic Benchmark Summary (`{report['benchmark_version']}`)",
        "",
        f"- **Python / Pydantic:** `{report['environment']['python']}` / `{report['environment']['pydantic']}`",
        f"- **Engine versions:** schema `{report['versions']['candidate_schema_version']}`, rubric `{report['versions']['rubric_version']}`, engine `{report['versions']['scoring_engine_version']}`, catalog `{report['versions']['role_catalog_version']}`",
        f"- **Cases:** `{report['passed_cases']} / {report['total_cases']}` passed (`{len(report['failed_cases'])}` failed)",
        f"- **Relative invariants:** `{sum(1 for i in report['relative_invariants'] if not i['skipped'] and i['passed'])} / {sum(1 for i in report['relative_invariants'] if not i['skipped'])}` passed",
        f"- **Diagnostic score-range notices:** `{len(report['diagnostic_warnings'])}`",
        "",
        "## Extraction & Verification Metrics (Per Dimension)",
        "| Dimension | TP | FP | FN | Precision | Recall | F1 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for dim, m in report["extraction_metrics"].items():
        lines.append(f"| `{dim}` | {m['tp']} | {m['fp']} | {m['fn']} | {m['precision']} | {m['recall']} | {m['f1']} |")
    lines += [
        "",
        "## Overall & Category Score Distributions",
        f"- **Overall (scored cases):** {report['overall_score_distribution']}",
        f"- **Confidence distribution:** `{report['confidence_distribution']}`",
        "",
        "| Category | Count | Min | Max | Mean | Median |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for key, d in report["category_score_distributions"].items():
        lines.append(f"| `{key}` | {d['count']} | {d['min']} | {d['max']} | {d['mean']} | {d['median']} |")

    if report.get("cross_role_matrix"):
        lines += ["", "## Cross-Role Consistency Matrix"]
        header = "| Profile | " + " | ".join(CROSS_ROLE_MATRIX_TARGETS) + " |"
        sep = "|---|" + "|".join("---:" for _ in CROSS_ROLE_MATRIX_TARGETS) + "|"
        lines += [header, sep]
        for cid, row in report["cross_role_matrix"]["matrix"].items():
            lines.append(f"| `{cid}` | " + " | ".join(str(row[r]) for r in CROSS_ROLE_MATRIX_TARGETS) + " |")
        if report["cross_role_dominance_failures"]:
            lines.append(f"\n**Cross-role dominance failures:** `{report['cross_role_dominance_failures']}`")

    if report["failed_cases"] or report["failed_relative_invariants"] or report["diagnostic_warnings"]:
        lines += ["", "## Failures & Diagnostic Notices"]
        for r in report["cases"]:
            if not r["passed"]:
                lines.append(f"- **FAIL `{r['id']}`:** {r['mandatory_failures']}")
        for i in report["relative_invariants"]:
            if not i["skipped"] and not i["passed"]:
                lines.append(f"- **FAIL INVARIANT `{i['id']}`:** {i['detail']}")
        for dw in report["diagnostic_warnings"]:
            lines.append(f"- **DIAGNOSTIC `{dw['id']}`:** {dw['notes']}")

    if determinism is not None:
        lines += [
            "",
            "## Multi-Seed Determinism",
            f"- Seeds: `{determinism['seeds']}`",
            f"- Deterministic: `{determinism['deterministic']}`",
        ]
        if determinism["diffs"]:
            lines.append(f"- Diffs: `{determinism['diffs']}`")

    lines += ["", f"> Limitation: {report['rejection_reason_limitation']}"]
    return "\n".join(lines) + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run AceInterview AI Phase 3E synthetic benchmark.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--group", action="append", help="Filter to benchmark group A/B/C/D/E (repeatable).")
    parser.add_argument("--out-dir", type=Path, default=None, help="Directory to write JSON and Markdown artifacts.")
    parser.add_argument("--check-seeds", action="store_true", help="Run 5-seed PYTHONHASHSEED determinism check.")
    args = parser.parse_args(argv)

    report = run_benchmark(dataset_path=args.dataset, groups=args.group)
    determinism = check_multi_seed_determinism(dataset_path=args.dataset) if args.check_seeds else None
    if determinism is not None:
        report["determinism"] = determinism

    summary_md = render_markdown_summary(report, determinism=determinism)
    if args.out_dir is not None:
        args.out_dir.mkdir(parents=True, exist_ok=True)
        (args.out_dir / "phase3e_benchmark_results.json").write_text(
            json.dumps(report, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        (args.out_dir / "phase3e_benchmark_summary.md").write_text(summary_md, encoding="utf-8")

    print(summary_md)
    has_failure = bool(
        report["failed_cases"]
        or report["failed_relative_invariants"]
        or report["cross_role_dominance_failures"]
        or (determinism is not None and not determinism["deterministic"])
    )
    return 1 if has_failure else 0


if __name__ == "__main__":
    raise SystemExit(main())
