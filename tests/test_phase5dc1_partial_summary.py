"""
tests/test_phase5dc1_partial_summary.py

Phase 5D-C.1 unit tests for partial batch summary semantics, cancellation UX
formatting, legacy v1.0 practice-history compatibility, and inconsistent-count
validation.

Directly imports and executes production exports from
`static/js/practice_tests.js` via Node.js.
"""

import json
import os
import shutil
import subprocess

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS_MODULE = os.path.join(REPO_ROOT, "static", "js", "practice_tests.js")


def _node_cmd():
    return shutil.which("node") or shutil.which("node.exe")


def _run_js(body_js):
    node = _node_cmd()
    if not node:
        pytest.skip("Node.js runtime unavailable for JS module execution.")
    mod_url = "file://" + TESTS_MODULE.replace("\\", "/")
    if os.name == "nt" and not mod_url.startswith("file:///"):
        mod_url = "file:///" + TESTS_MODULE.replace("\\", "/")
    script = (
        f"import * as PT from {json.dumps(mod_url)};\n"
        "function makeMemStorage() {\n"
        "  const m = new Map();\n"
        "  return {\n"
        "    getItem: (k) => (m.has(k) ? m.get(k) : null),\n"
        "    setItem: (k, v) => m.set(k, String(v)),\n"
        "    removeItem: (k) => m.delete(k),\n"
        "  };\n"
        "}\n"
        f"{body_js}\n"
    )
    proc = subprocess.run(
        [node, "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    )
    return json.loads(proc.stdout.strip())


def test_case1_and_case10_all_three_pass_retains_complete_success_ui():
    res = _run_js(
        """
        const summary = PT.computePracticeSummary([
          { testCaseId: 'tc_1', status: 'PASSED', durationMs: 12 },
          { testCaseId: 'tc_2', status: 'PASSED', durationMs: 18 },
          { testCaseId: 'tc_3', status: 'PASSED', durationMs: 25 },
        ], 3);
        const display = PT.formatPracticeSummaryDisplay(summary);
        const st = makeMemStorage();
        const saved = PT.appendPracticeHistory(st, 'prob_p5dc1_01', 'python', summary);
        const formatted = PT.formatPracticeHistoryEntry(saved.entry);
        const rawHistory = st.getItem(PT.HISTORY_STORAGE_KEY);
        console.log(JSON.stringify({ summary, display, saved, formatted, rawHistory }));
        """
    )
    s = res["summary"]
    assert s["total"] == 3
    assert s["completed"] == 3
    assert s["executed"] == 3
    assert s["passed"] == 3
    assert s["failed"] == 0
    assert s["errors"] == 0
    assert s["cancelled"] == 0
    assert s["unexecuted"] == 0
    assert s["percentage"] == 100
    assert s["isComplete"] is True
    assert s["isPartial"] is False
    assert s["localPracticeOnly"] is True
    assert s["serverVerified"] is False

    d = res["display"]
    assert d["ok"] is True
    assert d["badgeText"] == "100% local practice"
    assert d["badgeVariant"] == "bg-success text-light"
    assert d["statusLabel"] == "Complete"
    assert "Unexecuted: 0" in d["metrics"]
    assert "Cancelled: 0" in d["metrics"]
    assert "Completed: 3" in d["metrics"]

    assert res["saved"]["ok"] is True
    entry = res["saved"]["entry"]
    for key in ("completed", "unexecuted", "isComplete", "isPartial"):
        assert key in entry
    assert entry["completed"] == 3
    assert entry["unexecuted"] == 0
    assert entry["isComplete"] is True
    assert entry["isPartial"] is False
    assert "code" not in res["rawHistory"]
    assert "stdin" not in res["rawHistory"]
    assert res["formatted"]["statusLabel"] == "Complete"
    assert res["formatted"]["summaryText"] == "Complete · 3/3 passed (100%)"


def test_case2_one_pass_one_fail_is_complete_fifty_percent():
    res = _run_js(
        """
        const summary = PT.computePracticeSummary([
          { testCaseId: 'tc_1', status: 'PASSED', durationMs: 10 },
          { testCaseId: 'tc_2', status: 'WRONG_ANSWER', durationMs: 14 },
        ], 2);
        const display = PT.formatPracticeSummaryDisplay(summary);
        console.log(JSON.stringify({ summary, display }));
        """
    )
    assert res["summary"]["completed"] == 2
    assert res["summary"]["passed"] == 1
    assert res["summary"]["failed"] == 1
    assert res["summary"]["unexecuted"] == 0
    assert res["summary"]["percentage"] == 50
    assert res["summary"]["isComplete"] is True
    assert res["summary"]["isPartial"] is False
    assert res["display"]["badgeText"] == "50% local practice"
    assert res["display"]["badgeVariant"] == "bg-warning text-dark"
    assert res["display"]["statusLabel"] == "Complete"


def test_case3_one_pass_one_cancelled_one_unexecuted_is_partial():
    res = _run_js(
        """
        const summary = PT.computePracticeSummary([
          { testCaseId: 'tc_1', status: 'PASSED', durationMs: 20 },
          { testCaseId: 'tc_2', status: 'CANCELLED', durationMs: 300 },
        ], 3);
        const display = PT.formatPracticeSummaryDisplay(summary);
        const st = makeMemStorage();
        const saved = PT.appendPracticeHistory(st, 'prob_p5dc1_03', 'javascript', summary);
        const hist = PT.formatPracticeHistoryEntry(saved.entry);
        console.log(JSON.stringify({ summary, display, hist }));
        """
    )
    s = res["summary"]
    assert s["total"] == 3
    assert s["completed"] == 1
    assert s["executed"] == 1
    assert s["passed"] == 1
    assert s["failed"] == 0
    assert s["errors"] == 0
    assert s["cancelled"] == 1
    assert s["unexecuted"] == 1
    assert s["percentage"] == 100
    assert s["isComplete"] is False
    assert s["isPartial"] is True

    d = res["display"]
    assert d["ok"] is True
    assert "bg-success" not in d["badgeVariant"]
    assert d["badgeVariant"] == "bg-warning text-dark"
    assert d["badgeText"] == "Partial Results — 100% of 1 completed test (3 total)"
    assert d["statusLabel"] == "Partial Results"
    for expected_metric in (
        "Total: 3",
        "Completed: 1",
        "Passed: 1",
        "Failed: 0",
        "Errors: 0",
        "Cancelled: 1",
        "Unexecuted: 1",
    ):
        assert expected_metric in d["metrics"]

    assert res["hist"]["statusLabel"] == "Partial"
    assert (
        res["hist"]["summaryText"]
        == "Partial · 1/1 completed tests passed (100%) · 3 total · 1 cancelled · 1 unexecuted"
    )


def test_case4_all_cancelled_has_no_completed_tests():
    res = _run_js(
        """
        const summary = PT.computePracticeSummary([
          { testCaseId: 'tc_1', status: 'CANCELLED', durationMs: 100 },
          { testCaseId: 'tc_2', status: 'CANCELLED', durationMs: 100 },
          { testCaseId: 'tc_3', status: 'CANCELLED', durationMs: 100 },
        ], 3);
        const display = PT.formatPracticeSummaryDisplay(summary);
        const st = makeMemStorage();
        const saved = PT.appendPracticeHistory(st, 'prob_p5dc1_04', 'cpp', summary);
        const hist = PT.formatPracticeHistoryEntry(saved.entry);
        console.log(JSON.stringify({ summary, display, hist }));
        """
    )
    s = res["summary"]
    assert s["completed"] == 0
    assert s["executed"] == 0
    assert s["cancelled"] == 3
    assert s["unexecuted"] == 0
    assert s["percentage"] is None
    assert s["isComplete"] is False
    assert s["isPartial"] is True

    d = res["display"]
    assert d["badgeText"] == "No tests completed"
    assert d["badgeVariant"] == "bg-secondary text-light"
    assert d["statusLabel"] == "Cancelled"
    assert "bg-success" not in d["badgeVariant"]
    assert "100%" not in d["badgeText"]
    assert "0%" not in d["badgeText"]

    assert res["hist"]["statusLabel"] == "Cancelled"
    assert res["hist"]["summaryText"] == "Cancelled · 0 completed · 3 total · 3 cancelled · 0 unexecuted"


def test_case5_none_executed_has_null_percentage_and_no_div_zero():
    res = _run_js(
        """
        const s3 = PT.computePracticeSummary([], 3);
        const d3 = PT.formatPracticeSummaryDisplay(s3);
        const s0 = PT.computePracticeSummary([], 0);
        const d0 = PT.formatPracticeSummaryDisplay(s0);
        console.log(JSON.stringify({ s3, d3, s0, d0 }));
        """
    )
    assert res["s3"]["total"] == 3
    assert res["s3"]["completed"] == 0
    assert res["s3"]["unexecuted"] == 3
    assert res["s3"]["percentage"] is None
    assert res["s3"]["isComplete"] is False
    assert res["s3"]["isPartial"] is True
    assert res["d3"]["badgeText"] == "No tests completed"
    assert res["d3"]["badgeVariant"] == "bg-secondary text-light"
    assert res["d3"]["statusLabel"] == "No tests completed"

    assert res["s0"]["total"] == 0
    assert res["s0"]["completed"] == 0
    assert res["s0"]["unexecuted"] == 0
    assert res["s0"]["percentage"] is None
    assert res["s0"]["isComplete"] is False
    assert res["s0"]["isPartial"] is False
    assert res["d0"]["badgeText"] == "No tests completed"
    assert res["d0"]["badgeVariant"] == "bg-secondary text-light"


def test_case6_all_completed_pass_with_unexecuted_never_shows_green_success():
    res = _run_js(
        """
        const summary = PT.computePracticeSummary([
          { testCaseId: 'tc_1', status: 'PASSED', durationMs: 11 },
          { testCaseId: 'tc_2', status: 'PASSED', durationMs: 15 },
        ], 3);
        const display = PT.formatPracticeSummaryDisplay(summary);
        console.log(JSON.stringify({ summary, display }));
        """
    )
    s = res["summary"]
    assert s["completed"] == 2
    assert s["passed"] == 2
    assert s["cancelled"] == 0
    assert s["unexecuted"] == 1
    assert s["percentage"] == 100
    assert s["isComplete"] is False
    assert s["isPartial"] is True

    d = res["display"]
    assert "bg-success" not in d["badgeVariant"]
    assert d["badgeVariant"] == "bg-warning text-dark"
    assert d["badgeText"] == "Partial Results — 100% of 2 completed tests (3 total)"
    assert "Unexecuted: 1" in d["metrics"]


def test_case7_error_statuses_count_in_errors_and_completed_with_dedup():
    res = _run_js(
        """
        const summary = PT.computePracticeSummary([
          { testCaseId: 'tc_1', status: 'COMPILATION_ERROR', durationMs: 5 },
          { testCaseId: 'tc_1', status: 'PASSED', durationMs: 99 }, // duplicate ID must be ignored
          { testCaseId: 'tc_2', status: 'RUNTIME_ERROR', durationMs: 10 },
          { testCaseId: 'tc_3', status: 'TIME_LIMIT_EXCEEDED', durationMs: 3000 },
          { testCaseId: 'tc_4', status: 'OUTPUT_LIMIT_EXCEEDED', durationMs: 40 },
          { testCaseId: 'tc_5', status: 'INTERNAL_ERROR', durationMs: 2 },
        ], 5);
        const display = PT.formatPracticeSummaryDisplay(summary);
        console.log(JSON.stringify({ summary, display }));
        """
    )
    s = res["summary"]
    assert s["total"] == 5
    assert s["completed"] == 5
    assert s["executed"] == 5
    assert s["passed"] == 0
    assert s["failed"] == 0
    assert s["errors"] == 5
    assert s["cancelled"] == 0
    assert s["unexecuted"] == 0
    assert s["percentage"] == 0
    assert s["totalDurationMs"] == 3057
    assert s["isComplete"] is True
    assert s["isPartial"] is False
    assert "bg-success" not in res["display"]["badgeVariant"]
    assert res["display"]["badgeText"] == "0% local practice"


def test_case8_legacy_v10_history_records_load_and_format_safely():
    res = _run_js(
        """
        const st = makeMemStorage();
        const legacyEnv = {
          schemaVersion: '1.0',
          byProblem: {
            prob_legacy01: [
              {
                schemaVersion: '1.0',
                runId: 'tc_leg_001',
                savedAt: 1700000000000,
                language: 'python',
                total: 3,
                executed: 3,
                passed: 3,
                failed: 0,
                errors: 0,
                cancelled: 0,
                percentage: 100,
                totalDurationMs: 120,
                localPracticeOnly: true,
              },
              {
                schemaVersion: '1.0',
                runId: 'tc_leg_002',
                savedAt: 1700000005000,
                language: 'java',
                total: 3,
                executed: 1,
                passed: 1,
                failed: 0,
                errors: 0,
                cancelled: 1,
                percentage: 100,
                totalDurationMs: 450,
                localPracticeOnly: true,
              },
              {
                schemaVersion: '1.0',
                runId: 'tc_leg_003',
                savedAt: 1700000010000,
                language: 'cpp',
                total: 2,
                executed: 0,
                passed: 0,
                failed: 0,
                errors: 0,
                cancelled: 2,
                percentage: null,
                totalDurationMs: 200,
                localPracticeOnly: true,
              },
            ],
          },
        };
        st.setItem(PT.HISTORY_STORAGE_KEY, JSON.stringify(legacyEnv));
        const loaded = PT.loadPracticeHistory(st, 'prob_legacy01');
        const formatted = loaded.entries.map((e) => PT.formatPracticeHistoryEntry(e));
        console.log(JSON.stringify({ loaded, formatted }));
        """
    )
    assert res["loaded"]["ok"] is True
    assert res["loaded"]["reset"] is False
    assert len(res["loaded"]["entries"]) == 3
    f0, f1, f2 = res["formatted"]
    assert f0["statusLabel"] == "Complete"
    assert f0["summaryText"] == "Complete · 3/3 passed (100%)"
    assert f1["statusLabel"] == "Partial"
    assert (
        f1["summaryText"]
        == "Partial · 1/1 completed tests passed (100%) · 3 total · 1 cancelled · 1 unexecuted"
    )
    assert f2["statusLabel"] == "Cancelled"
    assert f2["summaryText"] == "Cancelled · 0 completed · 2 total · 2 cancelled · 0 unexecuted"


def test_case9_inconsistent_and_corrupted_counts_are_rejected():
    res = _run_js(
        """
        const badCases = {
          passedGtCompleted: { total: 3, completed: 1, executed: 1, passed: 2, failed: 0, errors: 0, cancelled: 0, unexecuted: 2, percentage: 100, isComplete: false, isPartial: true },
          sumMismatch: { total: 3, completed: 2, executed: 2, passed: 1, failed: 0, errors: 0, cancelled: 0, unexecuted: 1, percentage: 50, isComplete: false, isPartial: true },
          overflowTotal: { total: 2, completed: 2, executed: 2, passed: 2, failed: 0, errors: 0, cancelled: 1, unexecuted: 0, percentage: 100, isComplete: false, isPartial: true },
          pctWhenZeroCompleted: { total: 2, completed: 0, executed: 0, passed: 0, failed: 0, errors: 0, cancelled: 2, unexecuted: 0, percentage: 100, isComplete: false, isPartial: true },
          fakeCompleteWithCancel: { total: 3, completed: 1, executed: 1, passed: 1, failed: 0, errors: 0, cancelled: 1, unexecuted: 1, percentage: 100, isComplete: true, isPartial: false },
          badUnexecuted: { total: 3, completed: 1, executed: 1, passed: 1, failed: 0, errors: 0, cancelled: 1, unexecuted: 0, percentage: 100, isComplete: false, isPartial: true },
          executedMismatch: { total: 2, completed: 2, executed: 1, passed: 2, failed: 0, errors: 0, cancelled: 0, unexecuted: 0, percentage: 100, isComplete: true, isPartial: false },
          fakePercentage: { total: 2, completed: 2, executed: 2, passed: 1, failed: 1, errors: 0, cancelled: 0, unexecuted: 0, percentage: 100, isComplete: true, isPartial: false },
        };
        const st = makeMemStorage();
        const out = {};
        for (const [name, obj] of Object.entries(badCases)) {
          const histEntry = {
            schemaVersion: '1.0',
            runId: 'tc_bad_001',
            savedAt: 1700000000000,
            language: 'python',
            totalDurationMs: 10,
            localPracticeOnly: true,
            ...obj,
          };
          out[name] = {
            normOk: PT.normalizeAndValidateSummary(obj).ok,
            dispOk: PT.formatPracticeSummaryDisplay(obj).ok,
            dispVariant: PT.formatPracticeSummaryDisplay(obj).badgeVariant,
            histFmt: PT.formatPracticeHistoryEntry(histEntry),
            appendOk: PT.appendPracticeHistory(st, 'prob_bad01', 'python', obj).ok,
          };
        }
        console.log(JSON.stringify(out));
        """
    )
    for name, check in res.items():
        assert check["normOk"] is False, f"{name} should fail normalizeAndValidateSummary"
        assert check["dispOk"] is False, f"{name} should fail formatPracticeSummaryDisplay"
        assert "bg-success" not in check["dispVariant"], f"{name} must never render green success"
        assert check["histFmt"] is None, f"{name} should fail formatPracticeHistoryEntry"
        assert check["appendOk"] is False, f"{name} should fail appendPracticeHistory"
