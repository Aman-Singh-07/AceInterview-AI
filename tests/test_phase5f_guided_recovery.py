"""
tests/test_phase5f_guided_recovery.py

Phase 5F unit and contract tests covering:
- Pure ES module `static/js/practice_recovery.js` executed directly via Node.js:
  - Browser-local draft save/load/list/delete and multi-problem isolation.
  - Rejection of forged score/status fields in draft records.
  - Graceful recovery from corrupted JSON, oversized payloads, and bad schemas.
  - Plain-language recovery guidance across all failure/cancel/origin states.
  - Progressive hint stepper (starts at 0, increments strictly by 1, resets cleanly).
- All 12 verified problem specs expose 3 staged hints + `complexity_explanation`
  with zero reference solutions and unchanged `verified` status.
- Static security hygiene (no innerHTML/outerHTML/document.write/fetch/document
  in pure modules, no wildcard postMessage).
- Missing `CODE_RUNNER_ORIGIN` template behavior and unchanged score separation.
"""

import json
import os
import re
import shutil
import subprocess

import pytest

from services.problem_bank import (
    DEFAULT_PROBLEMS_DIR,
    load_catalogue,
    load_reference_solution,
)
from utils.session_manager import STATUS_COMPLETED

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RECOVERY_MODULE = os.path.join(REPO_ROOT, "static", "js", "practice_recovery.js")


def _node_cmd():
    return shutil.which("node") or shutil.which("node.exe")


def _run_js(body_js):
    node = _node_cmd()
    if not node:
        pytest.skip("Node.js runtime unavailable for JS module tests.")
    mod_url = "file://" + RECOVERY_MODULE.replace("\\", "/")
    if os.name == "nt" and not mod_url.startswith("file:///"):
        mod_url = "file:///" + RECOVERY_MODULE.replace("\\", "/")
    script = (
        f"import * as PR from {json.dumps(mod_url)};\n"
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


def test_draft_persistence_isolation_and_no_score_fields():
    res = _run_js(
        """
        const st = makeMemStorage();
        const s1 = PR.savePracticeDraft(st, {
          problemId: 'p01-running-total',
          problemTitle: 'Running Total of an Array',
          provenance: 'curated_verified',
          language: 'python',
          code: 'print(1)',
          stdin: '1\\n1',
        });
        const s2 = PR.savePracticeDraft(st, {
          problemId: 'p02-second-distinct-max',
          problemTitle: 'Second Distinct Maximum',
          provenance: 'curated_verified',
          language: 'javascript',
          code: 'console.log(2)',
          stdin: '',
        });
        const forged = PR.validateDraftRecord({
          schemaVersion: '1.0',
          problemId: 'p01-running-total',
          problemTitle: 'Running Total',
          provenance: 'curated_verified',
          language: 'python',
          code: 'x',
          stdin: '',
          savedAt: 1000,
          passed: true,
          score: 100,
        });
        const loaded1 = PR.loadPracticeDraft(st, 'p01-running-total');
        const loadedMissing = PR.loadPracticeDraft(st, 'p03-circular-right-rotation');
        const listed = PR.listPracticeDrafts(st);
        PR.deletePracticeDraft(st, 'p01-running-total');
        const afterDel = PR.loadPracticeDraft(st, 'p01-running-total');
        console.log(JSON.stringify({ s1, s2, forged, loaded1, loadedMissing, listedCount: listed.drafts.length, afterDel }));
        """
    )
    assert res["s1"]["ok"] is True
    assert res["s2"]["ok"] is True
    assert res["forged"]["ok"] is False
    assert res["forged"]["errorCode"] == "UNKNOWN_FIELD"
    assert res["loaded1"]["draft"]["code"] == "print(1)"
    assert res["loaded1"]["draft"]["language"] == "python"
    assert res["loadedMissing"]["draft"] is None
    assert res["listedCount"] == 2
    assert res["afterDel"]["draft"] is None


def test_draft_storage_corruption_and_unavailability_recovery():
    res = _run_js(
        """
        const st = makeMemStorage();
        st.setItem(PR.DRAFTS_STORAGE_KEY, '{corrupt json');
        const r1 = PR.listPracticeDrafts(st);
        const afterClear = st.getItem(PR.DRAFTS_STORAGE_KEY);

        st.setItem(PR.DRAFTS_STORAGE_KEY, JSON.stringify({ schemaVersion: '99.0', byProblem: {} }));
        const r2 = PR.listPracticeDrafts(st);

        st.setItem(PR.DRAFTS_STORAGE_KEY, 'x'.repeat(600000));
        const r3 = PR.listPracticeDrafts(st);

        const throwing = { getItem: () => { throw new Error('blocked'); }, setItem: () => { throw new Error('quota'); } };
        const r4 = PR.listPracticeDrafts(throwing);
        const r5 = PR.savePracticeDraft(throwing, {
          problemId: 'p01-running-total',
          problemTitle: 'T',
          provenance: 'curated_verified',
          language: 'python',
          code: 'a',
          stdin: '',
        });
        console.log(JSON.stringify({ r1, afterClear, r2, r3, r4, r5 }));
        """
    )
    assert res["r1"]["ok"] is True and res["r1"]["reset"] is True and res["r1"]["drafts"] == []
    assert res["afterClear"] is None
    assert res["r2"]["ok"] is True and res["r2"]["reset"] is True
    assert res["r3"]["ok"] is True and res["r3"]["reset"] is True
    assert res["r4"]["ok"] is False
    assert res["r5"]["ok"] is False


def test_progressive_hint_stepper_and_recovery_guidance():
    res = _run_js(
        """
        let h = PR.createHintStepperState(['Obs', 'Algo', 'Impl']);
        const s0 = h.revealedCount;
        h = PR.revealNextHint(h);
        const s1 = h.revealedCount;
        h = PR.revealNextHint(h);
        const s2 = h.revealedCount;
        h = PR.revealNextHint(h);
        const s3 = h.revealedCount;
        h = PR.revealNextHint(h);
        const s4 = h.revealedCount;
        const labels = h.stageLabels;
        h = PR.resetHints(h);
        const sReset = h.revealedCount;

        const kinds = ['origin_missing', 'init_failure', 'worker_crash', 'watchdog_timeout', 'compile_timeout', 'exec_timeout', 'cancelled', 'partial_batch', 'storage_corrupt', 'other'];
        const guidance = {};
        for (const k of kinds) guidance[k] = PR.buildRecoveryGuidance(k, { language: 'python' });
        console.log(JSON.stringify({ s0, s1, s2, s3, s4, labels, sReset, guidance }));
        """
    )
    assert (res["s0"], res["s1"], res["s2"], res["s3"], res["s4"], res["sReset"]) == (0, 1, 2, 3, 3, 0)
    assert res["labels"] == ["Observation", "Approach / Data Structure", "Implementation Idea"]
    assert res["guidance"]["origin_missing"]["canRestartRunner"] is False
    assert res["guidance"]["init_failure"]["canRestartRunner"] is True
    assert res["guidance"]["worker_crash"]["canRestartRunner"] is True
    assert res["guidance"]["cancelled"]["canRetryRun"] is True
    assert "never counted as passing" in res["guidance"]["cancelled"]["message"]


def test_all_12_verified_problems_have_3_staged_hints_and_complexity_guidance(client):
    _, specs = load_catalogue(DEFAULT_PROBLEMS_DIR)
    assert len(specs) == 12
    for pid, spec in specs.items():
        assert spec.verification_status == "verified"
        assert len(spec.hints) == 3, pid
        assert spec.complexity_explanation and len(spec.complexity_explanation) >= 20, pid

    with client.session_transaction() as sess:
        sess["job_owner_token"] = "p5f-owner"
        sess["analyzed_filename"] = "resume_p5f.pdf"
        sess["uploaded_filename"] = "resume_p5f.pdf"
        sess["target_role"] = "Backend Developer"
        sess["resume_status"] = STATUS_COMPLETED
        sess["ats_score"] = 85

    det = client.get("/api/coding/problems/p06-longest-distinct-segment")
    assert det.status_code == 200
    body = det.get_json()["data"]
    assert len(body["hints"]) == 3
    assert body["complexity_explanation"]
    raw_text = det.get_data(as_text=True)
    for lang in ("javascript", "python", "cpp", "java"):
        assert load_reference_solution("p06-longest-distinct-segment", lang) not in raw_text


def test_phase5f_ui_controls_and_security_hygiene(client, app):
    rec_js = open(RECOVERY_MODULE, encoding="utf-8").read()
    coding_js = open(os.path.join(REPO_ROOT, "static/js/coding.js"), encoding="utf-8").read()
    for src in (rec_js, coding_js):
        assert "innerHTML" not in src
        assert "outerHTML" not in src
        assert "document.write" not in src
        assert not re.search(r"postMessage\([^)]*,\s*['\"]\*['\"]\s*\)", src)
    assert "fetch(" not in rec_js
    assert "document." not in rec_js
    assert "XMLHttpRequest" not in rec_js

    with client.session_transaction() as sess:
        sess["job_owner_token"] = "p5f-ui"
        sess["analyzed_filename"] = "resume_p5f_ui.pdf"
        sess["uploaded_filename"] = "resume_p5f_ui.pdf"
        sess["target_role"] = "Backend Developer"
        sess["resume_status"] = STATUS_COMPLETED
        sess["ats_score"] = 82

    app.config["CODE_RUNNER_ORIGIN"] = ""
    html = client.get("/coding").get_data(as_text=True)
    assert 'id="pb-draft-recovery-banner"' in html
    assert 'id="runner-recovery-bar"' in html
    assert 'id="prob-complexity-card"' in html
    assert 'id="reveal-next-hint-btn"' in html
    assert "Progressive Hints" in html
    assert "Guided" not in html or "1. Understand" in html
    assert "Official Coding Score" not in html
    assert 'data-runner-origin=""' in html
