"""
tests/test_problem_bank_integrity.py

Full catalogue integrity, cross-language browser-runtime verification-report
consistency, JS practice-test compatibility, and static security hygiene tests
(Phase 5E).
"""

import json
import os
import re
import shutil
import subprocess

import pytest

from services.problem_bank import (
    DEFAULT_PROBLEMS_DIR,
    DEFAULT_VERIFICATION_DIR,
    load_catalogue,
    load_reference_solution,
    validate_catalogue_integrity,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS_MODULE = os.path.join(REPO_ROOT, "static", "js", "practice_tests.js")


def test_catalogue_has_12_original_verified_problems_and_48_solutions():
    integrity = validate_catalogue_integrity()
    assert integrity["ok"] is True
    assert integrity["total_problems"] == 12
    assert integrity["verified_count"] == 12
    assert integrity["unverified_count"] == 0
    assert integrity["missing_solutions"] == []

    manifest, specs = load_catalogue(DEFAULT_PROBLEMS_DIR)
    diffs = {"Easy": 0, "Medium": 0, "Hard": 0}
    for pid, spec in specs.items():
        diffs[spec.difficulty] += 1
        assert spec.content_origin == "aceinterview_original"
        assert 6 <= len(spec.public_tests) <= 10
        assert set(spec.supported_languages) == {"javascript", "python", "cpp", "java"}
        for lang in ("javascript", "python", "cpp", "java"):
            code = load_reference_solution(pid, lang)
            assert code.strip()
            if lang == "javascript":
                for forbidden in ("require(", "process.stdin", "fs.read"):
                    assert forbidden not in code
            if lang == "java":
                assert "public class Main" in code
                assert "printf(" not in code
                assert "String.format(" not in code
    assert diffs == {"Easy": 4, "Medium": 5, "Hard": 3}
    assert manifest.content_origin == "aceinterview_original"


def test_verification_report_matches_all_48_solutions_and_kills_mutations():
    report_path = os.path.join(DEFAULT_VERIFICATION_DIR, "verification_report_v1.json")
    assert os.path.isfile(report_path), "Cross-language browser verification report missing."
    report = json.load(open(report_path, encoding="utf-8"))
    assert report["browser"] == "chrome"
    assert report["mode"] == "full"
    assert report["total_problems_checked"] == 12
    assert report["total_reference_solutions"] == 48
    assert report["total_executions"] >= 288
    assert report["total_failed"] == 0
    assert report["all_passed"] is True
    assert report["total_passed"] == report["total_executions"]
    assert report["mutations"]["total_probes"] >= 7
    assert report["mutations"]["survived"] == 0

    edge_path = os.path.join(DEFAULT_VERIFICATION_DIR, "verification_edge_smoke_v1.json")
    assert os.path.isfile(edge_path), "Edge smoke verification report missing."
    edge = json.load(open(edge_path, encoding="utf-8"))
    assert edge["browser"] == "edge"
    assert edge["all_passed"] is True
    assert edge["total_failed"] == 0


def test_curated_tests_pass_js_practice_validator_and_ui_hygiene():
    node = shutil.which("node") or shutil.which("node.exe")
    if not node:
        pytest.skip("Node.js unavailable.")
    _, specs = load_catalogue(DEFAULT_PROBLEMS_DIR)
    all_suites = {
        pid: [tc.to_practice_js_dict() for tc in spec.public_tests]
        for pid, spec in specs.items()
    }
    mod_url = "file://" + TESTS_MODULE.replace("\\", "/")
    if os.name == "nt" and not mod_url.startswith("file:///"):
        mod_url = "file:///" + TESTS_MODULE.replace("\\", "/")
    script = (
        f"import * as PT from {json.dumps(mod_url)};\n"
        f"const suites = {json.dumps(all_suites)};\n"
        "const results = {};\n"
        "for (const [pid, cases] of Object.entries(suites)) {\n"
        "  const v = PT.validateTestSuite(cases);\n"
        "  const dup = PT.duplicateCuratedAsCustom(cases[0]);\n"
        "  const merged = PT.mergeCuratedAndCustomTests(cases, dup ? [dup] : []);\n"
        "  results[pid] = { ok: v.ok, err: v.message || '', dupProv: dup?.provenance, curatedCount: merged.curated.length, customCount: merged.custom.length, total: merged.combined.length };\n"
        "}\n"
        "console.log(JSON.stringify(results));\n"
    )
    proc = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True, timeout=15, check=True)
    out = json.loads(proc.stdout.strip())
    for pid, res in out.items():
        assert res["ok"] is True, f"{pid} failed JS validateTestSuite: {res['err']}"
        assert res["dupProv"] == "user_defined"
        assert res["curatedCount"] == 7
        assert res["customCount"] == 1
        assert res["total"] == 8

    # Static XSS / hygiene checks across Phase 5E frontend files
    coding_js = open(os.path.join(REPO_ROOT, "static/js/coding.js"), encoding="utf-8").read()
    practice_js = open(os.path.join(REPO_ROOT, "static/js/practice_tests.js"), encoding="utf-8").read()
    for src in (coding_js, practice_js):
        assert "innerHTML" not in src
        assert "outerHTML" not in src
        assert "document.write" not in src
        assert not re.search(r"postMessage\([^)]*,\s*['\"]\*['\"]\s*\)", src)
    assert "fetch(" not in practice_js
    assert "document." not in practice_js
