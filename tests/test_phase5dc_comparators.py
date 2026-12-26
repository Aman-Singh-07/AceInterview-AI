"""
tests/test_phase5dc_comparators.py

Phase 5D-C deterministic output-comparator tests.
Directly executes the production pure ES module `static/js/practice_comparators.js`
via Node.js (zero duplicated Python port of comparator logic).
"""

import json
import os
import shutil
import subprocess

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMP_MODULE = os.path.join(REPO_ROOT, "static", "js", "practice_comparators.js")


def _node_cmd():
    return shutil.which("node") or shutil.which("node.exe")


def _run_compare(actual, expected, mode="exact", options=None):
    node = _node_cmd()
    if not node:
        pytest.skip("Node.js runtime unavailable for JS comparator module execution.")
    js_url = "file://" + COMP_MODULE.replace("\\", "/")
    if os.name == "nt" and not js_url.startswith("file:///"):
        js_url = "file:///" + COMP_MODULE.replace("\\", "/")
    payload = json.dumps({"actual": actual, "expected": expected, "mode": mode, "options": options})
    script = (
        f"import {{ compareOutputs }} from {json.dumps(js_url)};\n"
        f"const inp = {payload};\n"
        "console.log(JSON.stringify(compareOutputs(inp.actual, inp.expected, inp.mode, inp.options ?? undefined)));\n"
    )
    proc = subprocess.run(
        [node, "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    )
    return json.loads(proc.stdout.strip())


def test_exact_equality_and_whitespace_mismatch():
    assert _run_compare("hello\n", "hello\n", "exact")["match"] is True
    assert _run_compare("", "", "exact")["match"] is True
    # Must NOT trim trailing whitespace or final newline in exact mode
    r_nl = _run_compare("hello", "hello\n", "exact")
    assert r_nl["ok"] is True and r_nl["match"] is False
    assert r_nl["firstDifference"]["kind"] == "byte"

    r_sp = _run_compare("hello \n", "hello\n", "exact")
    assert r_sp["match"] is False

    # CRLF vs LF differs in exact mode
    r_crlf = _run_compare("a\r\nb\r\n", "a\nb\n", "exact")
    assert r_crlf["match"] is False

    # Valid multi-byte UTF-8 byte-for-byte
    assert _run_compare("café\n", "café\n", "exact")["match"] is True
    assert _run_compare("café\n", "cafe\n", "exact")["match"] is False


def test_normalized_lines_crlf_trailing_ws_and_final_newline():
    assert _run_compare("a\r\nb\r\n", "a\nb\n", "normalized_lines")["match"] is True
    assert _run_compare("a  \t\nb\t\n", "a\nb", "normalized_lines")["match"] is True
    assert _run_compare("line1\rline2", "line1\nline2\n", "normalized_lines")["match"] is True
    assert _run_compare("", "\n", "normalized_lines")["match"] is True

    # Preserves meaningful leading indentation & internal spacing & internal blank lines
    assert _run_compare("  a\nb\n", "a\nb\n", "normalized_lines")["match"] is False
    assert _run_compare("a  b\n", "a b\n", "normalized_lines")["match"] is False
    assert _run_compare("a\n\nb\n", "a\nb\n", "normalized_lines")["match"] is False


def test_token_comparison_ordered_never_sorted():
    assert _run_compare("1   2\n\t3\n", "1 2 3", "tokens")["match"] is True
    assert _run_compare("   \n\t ", "", "tokens")["match"] is True

    r_order = _run_compare("1 2 3", "3 2 1", "tokens")
    assert r_order["match"] is False
    assert r_order["firstDifference"]["kind"] == "token"
    assert r_order["firstDifference"]["index"] == 1

    r_count = _run_compare("1 2", "1 2 3", "tokens")
    assert r_count["match"] is False


def test_floating_point_epsilon_negative_zero_and_scientific():
    assert _run_compare("3.1415926", "3.1415927", "floating_point", {"absTol": 1e-6, "relTol": 1e-6})["match"] is True
    assert _run_compare("3.141", "3.142", "floating_point", {"absTol": 1e-6, "relTol": 1e-6})["match"] is False
    # Negative values & zero
    assert _run_compare("-0.0000005", "0.0", "floating_point", {"absTol": 1e-6, "relTol": 1e-6})["match"] is True
    assert _run_compare("-10.00001", "-10.0", "floating_point", {"absTol": 1e-6, "relTol": 1e-5})["match"] is True
    # Large values (relative tolerance dominates)
    assert _run_compare("1.0000005e12", "1e12", "floating_point", {"absTol": 1e-6, "relTol": 1e-6})["match"] is True
    assert _run_compare("1.0001e12", "1e12", "floating_point", {"absTol": 1e-6, "relTol": 1e-6})["match"] is False
    # Scientific notation
    assert _run_compare("1.23e-4", "0.000123", "floating_point", {"absTol": 1e-9, "relTol": 1e-9})["match"] is True
    # Mixed non-numeric text tokens preserved verbatim
    assert _run_compare("ans = 2.0000001", "ans = 2.0", "floating_point", {"absTol": 1e-6, "relTol": 1e-6})["match"] is True
    assert _run_compare("ANS = 2.0", "ans = 2.0", "floating_point", {"absTol": 1e-6, "relTol": 1e-6})["match"] is False
    # Token count mismatch
    assert _run_compare("1.0 2.0", "1.0", "floating_point", {"absTol": 1e-6, "relTol": 1e-6})["match"] is False


@pytest.mark.parametrize("bad_tok", ["NaN", "nan", "Infinity", "-Infinity", "inf", "-inf"])
def test_floating_point_rejects_non_finite_values(bad_tok):
    res = _run_compare(bad_tok, bad_tok, "floating_point", {"absTol": 1e-6, "relTol": 1e-6})
    assert res["match"] is False
    assert res["errorCode"] == "NON_FINITE_NUMBER"


def test_invalid_comparator_options_and_encoding_rejected():
    assert _run_compare("1", "1", "fuzzy_eval")["ok"] is False
    assert _run_compare("1", "1", "exact", {"absTol": 1e-6})["ok"] is False
    assert _run_compare("1", "1", "floating_point", {"absTol": -1, "relTol": 1e-6})["ok"] is False
    assert _run_compare("1", "1", "floating_point", {"absTol": 0.5, "relTol": 1e-6})["ok"] is False
    assert _run_compare("1", "1", "floating_point", {"absTol": 1e-6, "evil": 1})["ok"] is False
    # Lone UTF-16 surrogate rejected as invalid encoding
    node = _node_cmd()
    if not node:
        pytest.skip("Node.js unavailable.")
    js_url = "file://" + COMP_MODULE.replace("\\", "/")
    if os.name == "nt" and not js_url.startswith("file:///"):
        js_url = "file:///" + COMP_MODULE.replace("\\", "/")
    script = (
        f"import {{ compareOutputs }} from {json.dumps(js_url)};\n"
        "console.log(JSON.stringify(compareOutputs('bad\\uD800', 'bad\\uD800', 'exact')));\n"
    )
    proc = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    res = json.loads(proc.stdout.strip())
    assert res["ok"] is False and res["errorCode"] == "INVALID_ENCODING"
