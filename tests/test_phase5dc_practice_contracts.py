"""
tests/test_phase5dc_practice_contracts.py

Phase 5D-C practice test-case schema, result classification, summary math,
bounded storage recovery, security hygiene, and strict server-side score
isolation tests.

Directly executes `static/js/practice_tests.js` via Node.js and verifies
real Flask route/session contracts with mocked AI inference.
"""

import json
import os
import re
import shutil
import subprocess

import pytest

from utils.session_manager import STATUS_COMPLETED, STATUS_IN_PROGRESS

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS_MODULE = os.path.join(REPO_ROOT, "static", "js", "practice_tests.js")


def _node_cmd():
    return shutil.which("node") or shutil.which("node.exe")


def _run_js(body_js):
    node = _node_cmd()
    if not node:
        pytest.skip("Node.js runtime unavailable for JS contract module execution.")
    mod_url = "file://" + TESTS_MODULE.replace("\\", "/")
    if os.name == "nt" and not mod_url.startswith("file:///"):
        mod_url = "file:///" + TESTS_MODULE.replace("\\", "/")
    script = (
        f"import * as PT from {json.dumps(mod_url)};\n"
        "function makeMemStorage() {\n"
        "  const m = new Map();\n"
        "  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k), _map: m };\n"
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


def test_valid_case_empty_stdin_and_empty_expected_output():
    res = _run_js(
        """
        const c1 = PT.validateTestCase({
          schemaVersion: '1.0',
          testCaseId: 'tc_valid01',
          name: 'Empty IO Case',
          stdin: '',
          expectedStdout: '',
          comparisonMode: 'exact',
          provenance: 'user_defined',
          description: 'Allows empty stdin and empty expected output',
        });
        const c2 = PT.validateTestCase({
          schemaVersion: '1.0',
          testCaseId: 'tc_curated01',
          name: 'Future Curated Case',
          stdin: '2\\n3 4\\n',
          expectedStdout: '7\\n',
          comparisonMode: 'tokens',
          provenance: 'curated_verified',
        });
        console.log(JSON.stringify({ c1, c2 }));
        """
    )
    assert res["c1"]["ok"] is True
    assert res["c1"]["value"]["stdin"] == ""
    assert res["c1"]["value"]["expectedStdout"] == ""
    assert res["c1"]["value"]["provenance"] == "user_defined"
    assert res["c2"]["ok"] is True
    assert res["c2"]["value"]["provenance"] == "curated_verified"


def test_invalid_contracts_rejected():
    res = _run_js(
        """
        const cases = {
          oversizedStdin: PT.validateTestCase({ schemaVersion: '1.0', testCaseId: 'tc_0001', name: 'x', stdin: 'a'.repeat(65537), expectedStdout: '', comparisonMode: 'exact', provenance: 'user_defined' }),
          oversizedExpected: PT.validateTestCase({ schemaVersion: '1.0', testCaseId: 'tc_0002', name: 'x', stdin: '', expectedStdout: 'b'.repeat(65537), comparisonMode: 'exact', provenance: 'user_defined' }),
          unknownSchema: PT.validateTestCase({ schemaVersion: '9.9', testCaseId: 'tc_0003', name: 'x', stdin: '', expectedStdout: '', comparisonMode: 'exact', provenance: 'user_defined' }),
          badProvenance: PT.validateTestCase({ schemaVersion: '1.0', testCaseId: 'tc_0004', name: 'x', stdin: '', expectedStdout: '', comparisonMode: 'exact', provenance: 'llm_generated' }),
          unknownField: PT.validateTestCase({ schemaVersion: '1.0', testCaseId: 'tc_0005', name: 'x', stdin: '', expectedStdout: '', comparisonMode: 'exact', provenance: 'user_defined', customFn: '() => true' }),
          badEncoding: PT.validateTestCase({ schemaVersion: '1.0', testCaseId: 'tc_0006', name: 'x', stdin: 'ok\\uD800', expectedStdout: '', comparisonMode: 'exact', provenance: 'user_defined' }),
          tooMany: PT.validateTestSuite(Array.from({ length: 11 }, (_, i) => ({ schemaVersion: '1.0', testCaseId: 'tc_arr_' + String(i).padStart(2, '0'), name: 'T' + i, stdin: '', expectedStdout: '', comparisonMode: 'exact', provenance: 'user_defined' }))),
        };
        console.log(JSON.stringify(cases));
        """
    )
    assert res["oversizedStdin"]["errorCode"] == "STDIN_TOO_LARGE"
    assert res["oversizedExpected"]["errorCode"] == "EXPECTED_TOO_LARGE"
    assert res["unknownSchema"]["errorCode"] == "SCHEMA_VERSION_MISMATCH"
    assert res["badProvenance"]["errorCode"] == "INVALID_PROVENANCE"
    assert res["unknownField"]["errorCode"] == "UNKNOWN_FIELD"
    assert res["badEncoding"]["errorCode"] == "INVALID_ENCODING"
    assert res["tooMany"]["errorCode"] == "TOO_MANY_TESTS"


def test_result_classification_and_summary_invariants():
    res = _run_js(
        """
        const tc = { schemaVersion: '1.0', testCaseId: 'tc_cls01', name: 'Check', stdin: '', expectedStdout: '42\\n', comparisonMode: 'exact', provenance: 'user_defined' };
        const out = {
          passed: PT.classifyTestResult({ type: 'RUN_COMPLETED', status: 'OK', exitCode: 0, stdout: '42\\n', stderr: '', truncated: false, durationMs: 12 }, tc).status,
          wrong: PT.classifyTestResult({ type: 'RUN_COMPLETED', status: 'OK', exitCode: 0, stdout: '99\\n', stderr: '', truncated: false, durationMs: 10 }, tc).status,
          // Exit code 42 MUST NOT pass even if stdout matches!
          nonzeroExit: PT.classifyTestResult({ type: 'RUN_COMPLETED', status: 'OK', exitCode: 42, stdout: '42\\n', stderr: '', truncated: false, durationMs: 10 }, tc).status,
          // Truncated output MUST NOT pass even if prefix matches!
          truncated: PT.classifyTestResult({ type: 'RUN_COMPLETED', status: 'OK', exitCode: 0, stdout: '42\\n', stderr: '', truncated: true, durationMs: 10 }, tc).status,
          compileErr: PT.classifyTestResult({ type: 'RUN_COMPLETED', status: 'COMPILATION_ERROR', exitCode: null, stdout: '', stderr: 'err', truncated: false, durationMs: 5 }, tc).status,
          timeout: PT.classifyTestResult({ type: 'RUN_TIMEOUT', phase: 'execution', timeoutMs: 3000, durationMs: 3010 }, tc).status,
          cancelled: PT.classifyTestResult({ type: 'RUN_CANCEL', durationMs: 200 }, tc).status,
          summaryZero: PT.computePracticeSummary([], 3),
          summaryCancelOnly: PT.computePracticeSummary([{ status: 'CANCELLED', durationMs: 100 }], 2),
          summaryMixed: PT.computePracticeSummary([
            { status: 'PASSED', durationMs: 10 },
            { status: 'WRONG_ANSWER', durationMs: 20 },
            { status: 'RUNTIME_ERROR', durationMs: 30 },
            { status: 'CANCELLED', durationMs: 5 },
          ], 4),
        };
        console.log(JSON.stringify(out));
        """
    )
    assert res["passed"] == "PASSED"
    assert res["wrong"] == "WRONG_ANSWER"
    assert res["nonzeroExit"] == "RUNTIME_ERROR"
    assert res["truncated"] == "OUTPUT_LIMIT_EXCEEDED"
    assert res["compileErr"] == "COMPILATION_ERROR"
    assert res["timeout"] == "TIME_LIMIT_EXCEEDED"
    assert res["cancelled"] == "CANCELLED"
    assert res["summaryZero"]["percentage"] is None
    assert res["summaryCancelOnly"]["percentage"] is None
    assert res["summaryMixed"]["executed"] == 3
    assert res["summaryMixed"]["passed"] == 1
    assert res["summaryMixed"]["failed"] == 1
    assert res["summaryMixed"]["errors"] == 1
    assert res["summaryMixed"]["cancelled"] == 1
    assert res["summaryMixed"]["percentage"] == 33.3
    assert res["summaryMixed"]["localPracticeOnly"] is True
    assert res["summaryMixed"]["serverVerified"] is False


def test_storage_persistence_corruption_recovery_and_no_source_saved():
    res = _run_js(
        """
        const st = makeMemStorage();
        const tc = PT.makeUserTestCase({ testCaseId: 'tc_save01', name: 'Sample', stdin: '1 2', expectedStdout: '3' });
        const saveOk = PT.saveProblemTests(st, 'prob_alpha01', [tc]);
        const loadA = PT.loadProblemTests(st, 'prob_alpha01');
        const loadB = PT.loadProblemTests(st, 'prob_beta02'); // distinct problem must NOT mix!

        const hist = PT.appendPracticeHistory(st, 'prob_alpha01', 'python', {
          total: 2, executed: 2, passed: 1, failed: 1, errors: 0, cancelled: 0, percentage: 50, totalDurationMs: 42,
        });
        const histRaw = st.getItem(PT.HISTORY_STORAGE_KEY);

        // Corrupt JSON recovery
        st.setItem(PT.TESTS_STORAGE_KEY, '{not-valid-json');
        const recovered = PT.loadProblemTests(st, 'prob_alpha01');

        // Future schema recovery
        st.setItem(PT.TESTS_STORAGE_KEY, JSON.stringify({ schemaVersion: '99.0', byProblem: {} }));
        const migrated = PT.loadProblemTests(st, 'prob_alpha01');

        // Unavailable/throwing storage handled gracefully
        const badStore = { getItem: () => { throw new Error('blocked'); }, setItem: () => { throw new Error('quota'); } };
        const unavailLoad = PT.loadProblemTests(badStore, 'prob_alpha01');
        const unavailSave = PT.saveProblemTests(badStore, 'prob_alpha01', [tc]);

        console.log(JSON.stringify({ saveOk, loadA, loadB, hist, histRaw, recovered, migrated, unavailLoad, unavailSave }));
        """
    )
    assert res["saveOk"]["ok"] is True
    assert len(res["loadA"]["cases"]) == 1
    assert res["loadB"]["cases"] == []
    assert res["hist"]["ok"] is True
    assert "code" not in res["histRaw"] and "token" not in res["histRaw"]
    assert res["recovered"]["ok"] is True and res["recovered"]["reset"] is True and res["recovered"]["cases"] == []
    assert res["migrated"]["ok"] is True and res["migrated"]["reset"] is True and res["migrated"]["cases"] == []
    assert res["unavailLoad"]["ok"] is False
    assert res["unavailSave"]["ok"] is False


def test_practice_ui_hygiene_and_score_isolation_contract(client, app, mock_granite_ai):
    # Static hygiene checks: zero innerHTML in coding.js/comparators/tests, exact disclosure & heading
    coding_js = open(os.path.join(REPO_ROOT, "static/js/coding.js"), encoding="utf-8").read()
    comp_js = open(os.path.join(REPO_ROOT, "static/js/practice_comparators.js"), encoding="utf-8").read()
    tests_js = open(os.path.join(REPO_ROOT, "static/js/practice_tests.js"), encoding="utf-8").read()
    for src in (coding_js, comp_js, tests_js):
        assert "innerHTML" not in src
        assert "outerHTML" not in src
        assert "document.write" not in src
        assert not re.search(r"postMessage\([^)]*,\s*['\"]\*['\"]\s*\)", src)

    # Pure modules must never reference DOM or fetch
    for src in (comp_js, tests_js):
        assert "fetch(" not in src
        assert "XMLHttpRequest" not in src
        assert "document." not in src

    # Template renders required labels and never "Official Coding Score"
    with client.session_transaction() as sess:
        sess["job_owner_token"] = "p5dc-owner"
        sess["analyzed_filename"] = "resume_p5dc.pdf"
        sess["uploaded_filename"] = "resume_p5dc.pdf"
        sess["target_role"] = "Backend Developer"
        sess["resume_status"] = STATUS_COMPLETED
        sess["ats_score"] = 85

    app.config["CODE_RUNNER_ORIGIN"] = "http://localhost:8766"
    page = client.get("/coding").get_data(as_text=True)
    assert "Local Practice Results — Browser Evaluated" in page
    assert "These results are generated in your browser and are intended for personal practice. They are not tamper-proof, server-verified hiring assessment results." in page
    assert "Official Coding Score" not in page
    assert "user_defined" not in page
    assert "custom or verified public test cases" in page

    # Forged local practice metrics sent to /api/coding/submit MUST be ignored
    with client.session_transaction() as sess:
        sess["active_problem"] = {
            "problem_id": "prob_p5dc0001",
            "schema_version": "1.0",
            "title": "Sum Pairs",
            "difficulty": "Easy",
            "problem": "Sum pairs of ints.",
            "examples": ["2\n1 2\n3 4 -> 3\n7"],
            "constraints": ["1 <= T <= 100"],
            "topics": ["Arithmetic"],
            "expected_time": "20 mins",
            "hints": ["Loop T times."],
            "is_fallback": False,
            "is_partial": False,
            "provenance": "ai_generated",
        }
        sess["coding_status"] = STATUS_IN_PROGRESS

    mock_granite_ai.return_value = (
        json.dumps(
            {
                "syntax_score": 12,
                "logic_score": 18,
                "readability_score": 10,
                "complexity_score": 10,
                "edge_cases_score": 5,
                "total_score": 100,
                "syntax_feedback": "Fair.",
                "logic_feedback": "Partial.",
                "readability_feedback": "Readable.",
                "time_complexity": "O(T)",
                "space_complexity": "O(1)",
                "bugs": ["Edge case missed."],
                "improvements": ["Handle empty input."],
                "explanation": "Partial static review.",
            }
        ),
        None,
    )

    resp = client.post(
        "/api/coding/submit",
        json={
            "code": "print(0)",
            "language": "python",
            "passed_tests": 10,
            "browser_result": {"status": "PASSED", "percentage": 100},
            "practice_score": 100,
            "server_verified": True,
            "official_score": 100,
        },
    )
    assert resp.status_code == 200
    with client.session_transaction() as sess:
        assert sess["coding_score"] == 55  # 12+18+10+10+5 ONLY
        assert sess["last_review"]["total_score"] == 55
        for forbidden in ("passed_tests", "browser_result", "practice_score", "official_score", "server_verified"):
            assert forbidden not in sess["last_review"]
