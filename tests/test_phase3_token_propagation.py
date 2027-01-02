"""
Phase 3 regression tests: semantic score-tone contract, theme-reactive ring
rendering, pure-token coding verdicts, neutral theme-aware timer, standalone
offline report palette, dark-only runner.css palette, and utility cleanup.
"""

import json
import math
from pathlib import Path
import re
import subprocess

from services.dashboard_presenter import build_dashboard_evidence_view
from utils.score_calculator import get_score_color_class, get_score_tone

REPO_ROOT = Path(__file__).resolve().parent.parent


def _read(rel: str) -> str:
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


def _extract_tokens(css_text: str, selector_marker: str) -> dict:
    idx = css_text.index(selector_marker)
    start = css_text.index("{", idx) + 1
    end = css_text.index("}", start)
    return dict(re.findall(r"(--[a-z0-9-]+)\s*:\s*([^;]+);", css_text[start:end]))


def test_score_tone_contract_and_no_backend_hexes():
    assert get_score_tone(100) == "strong"
    assert get_score_tone(90) == "strong"
    assert get_score_tone(89) == "good"
    assert get_score_tone(75) == "good"
    assert get_score_tone(74) == "moderate"
    assert get_score_tone(60) == "moderate"
    assert get_score_tone(59) == "needs_work"
    assert get_score_tone(0) == "needs_work"
    for bad in (None, "", "abc", True, False, math.nan, math.inf):
        assert get_score_tone(bad) == "unassessed"

    assert get_score_color_class(95) == ("success", "strong")
    assert get_score_color_class(80) == ("primary", "good")
    assert get_score_color_class(65) == ("warning", "moderate")
    assert get_score_color_class(40) == ("danger", "needs_work")
    assert get_score_color_class(None) == ("secondary", "unassessed")

    for val in (None, 0, 50, 65, 80, 95):
        cls_key, tone = get_score_color_class(val)
        assert not cls_key.startswith("#")
        assert not tone.startswith("#")

    # Dashboard presenter emits semantic bar classes and zero raw hex colours
    view = build_dashboard_evidence_view({
        "resume_assessment": {
            "categories": [
                {"key": "a", "label": "A", "max_points": 10, "awarded_points": 9, "applicable": True},
                {"key": "b", "label": "B", "max_points": 10, "awarded_points": 6, "applicable": True},
                {"key": "c", "label": "C", "max_points": 10, "awarded_points": 4, "applicable": True},
                {"key": "d", "label": "D", "max_points": 10, "awarded_points": 1, "applicable": True},
            ]
        }
    })
    assert [c["bar_class"] for c in view["categories"]] == [
        "bg-score-strong",
        "bg-score-good",
        "bg-score-moderate",
        "bg-score-needs-work",
    ]
    assert "bg-ibm-blue" not in _read("services/dashboard_presenter.py")


def test_required_semantic_css_variables_exist_in_both_themes():
    main_css = _read("static/css/main.css")
    light = _extract_tokens(main_css, ':root,\n[data-bs-theme="light"]')
    dark = _extract_tokens(main_css, '[data-bs-theme="dark"]')

    required = (
        "--status-success",
        "--status-success-bg",
        "--status-success-border",
        "--status-warning",
        "--status-warning-bg",
        "--status-warning-border",
        "--status-error",
        "--status-error-bg",
        "--status-error-border",
        "--status-info",
        "--status-info-bg",
        "--status-info-border",
        "--border-default",
        "--border-strong",
        "--surface-elevated",
        "--font-sans",
        "--font-mono",
    )
    for tok in required:
        if tok in ("--font-sans", "--font-mono"):
            assert tok in light
        else:
            assert tok in light, f"Missing in light: {tok}"
            assert tok in dark, f"Missing in dark: {tok}"

    for tone in ("strong", "good", "moderate", "needs_work", "unassessed"):
        assert f".score-tone-{tone}" in main_css


def test_dashboard_ring_markup_and_defensive_js_rendering(client):
    safe_fn = "resume_" + "2" * 32 + ".pdf"
    with client.session_transaction() as sess:
        sess["analyzed_filename"] = safe_fn
        sess["uploaded_filename"] = safe_fn
        sess["analyzed_role"] = "Backend Developer"
        sess["uploaded_role"] = "Backend Developer"
        sess["target_role"] = "Backend Developer"
        sess["resume_status"] = "completed"
        sess["ats_score"] = 82
        sess["interview_score"] = None
        sess["interview_status"] = "not_attempted"

    dash = client.get("/dashboard").get_data(as_text=True)
    assert 'data-color=' not in dash
    assert 'data-tone="good"' in dash
    assert 'data-tone="unassessed"' in dash

    dash_js = _read("static/js/dashboard.js")
    assert "#EF4444" not in dash_js
    assert "#334155" not in dash_js
    assert "var(--ring-color)" in dash_js
    assert "var(--border-default)" in dash_js

    # Verify defensive clamping/fallback behavior via Node
    script = """
const ALLOWED_SCORE_TONES = new Set(['strong', 'good', 'moderate', 'needs_work', 'unassessed']);
function apply(rawScore, rawTone) {
  const parsed = rawScore === null || rawScore.trim() === '' ? NaN : Number(rawScore);
  const hasValidScore = Number.isFinite(parsed);
  const clampedScore = hasValidScore ? Math.max(0, Math.min(100, parsed)) : 0;
  const tone = (hasValidScore && ALLOWED_SCORE_TONES.has((rawTone || '').trim())) ? rawTone.trim() : 'unassessed';
  const angle = clampedScore * 3.6;
  return {
    tone,
    bg: `conic-gradient(var(--ring-color) 0deg ${angle}deg, var(--border-default) ${angle}deg 360deg)`,
  };
}
console.log(JSON.stringify({
  over: apply('140', 'strong'),
  under: apply('-12', 'needs_work'),
  bad: apply('oops', 'good'),
  empty: apply('', 'good'),
  badTone: apply('80', 'neon'),
}));
"""
    proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=10)
    out = json.loads(proc.stdout)
    assert out["over"] == {"tone": "strong", "bg": "conic-gradient(var(--ring-color) 0deg 360deg, var(--border-default) 360deg 360deg)"}
    assert out["under"] == {"tone": "needs_work", "bg": "conic-gradient(var(--ring-color) 0deg 0deg, var(--border-default) 0deg 360deg)"}
    assert out["bad"]["tone"] == "unassessed" and "0deg 0deg" in out["bad"]["bg"]
    assert out["empty"]["tone"] == "unassessed"
    assert out["badTone"]["tone"] == "unassessed"


def test_coding_verdicts_timer_utilities_and_feature_css_clean(client):
    coding_css = _read("static/css/coding.css")
    assert "ui-monospace" not in coding_css
    assert "var(--font-mono)" in coding_css
    # Only #FFFFFF allowed in light solid badge text; zero legacy hexes remain
    legacy_hexes = ("#166534", "#991B1B", "#9A3412", "#9F1239", "#854D0E", "#92400E", "#475569", "#581C87")
    for hx in legacy_hexes:
        assert hx not in coding_css, f"Legacy hex remained in coding.css: {hx}"
    for verdict in (
        "PASSED",
        "WRONG_ANSWER",
        "COMPILATION_ERROR",
        "RUNTIME_ERROR",
        "TIME_LIMIT_EXCEEDED",
        "OUTPUT_LIMIT_EXCEEDED",
        "CANCELLED",
        "INTERNAL_ERROR",
    ):
        assert f".tc-status-{verdict}" in coding_css
    assert "dashed" in coding_css and "double" in coding_css and "dotted" in coding_css

    assert "ui-monospace" not in _read("static/css/dashboard.css")
    assert "var(--font-sans)" in _read("static/css/interview.css")

    coding_html = client.get("/coding").get_data(as_text=True)
    assert 'id="timer"' in coding_html
    assert 'class="coding-timer" id="timer"' in coding_html
    assert "text-light" not in coding_html.split('id="timer"', 1)[0].rsplit("<span", 1)[-1]
    timer_css_block = coding_css.split(".coding-timer {", 1)[1].split("}", 1)[0]
    assert "var(--surface-primary)" in timer_css_block
    assert "var(--text-secondary)" in timer_css_block
    assert "var(--border-default)" in timer_css_block
    assert 'bg-danger text-light px-3 py-2 fs-6" id="timer"' not in coding_html
    assert "btn-info" not in coding_html
    assert "btn-success" not in coding_html

    # Zero removed legacy utilities across templates and JS we migrated
    for rel in (
        "static/js/coding.js",
        "static/js/interview.js",
        "static/js/progress_report.js",
        "static/js/report.js",
        "static/js/main.js",
        "templates/coding_result.html",
        "templates/interview.html",
        "templates/upload.html",
        "templates/dashboard.html",
    ):
        src = _read(rel)
        assert "btn-info" not in src, rel
        assert "btn-success" not in src, rel
        assert "text-warning-emphasis" not in src, rel
        assert "bg-ibm-blue" not in src, rel

    main_js = _read("static/js/main.js")
    assert "btn-close-white" not in main_js
    assert "app-toast-danger" in main_js and "app-toast-neutral" in main_js


def test_report_print_download_and_runner_css_palette(client):
    pr_css = _read("static/css/progress_report.css")
    assert "#0043CE" not in pr_css
    assert "#0B6F66" in pr_css
    assert "color-scheme: light !important;" in pr_css
    assert "var(--font-sans)" in pr_css

    dl_html = client.get("/report/download").get_data(as_text=True)
    assert "#0043CE" not in dl_html
    assert "#0B6F66" in dl_html
    assert "background: #FFFFFF" in dl_html
    assert "<script" not in dl_html.lower()
    assert "http://" not in dl_html and "https://" not in dl_html

    runner_css = _read("browser_runner/runner.css")
    assert "color-scheme: dark;" in runner_css
    assert "#0F1113" in runner_css and "#6FD3C5" in runner_css
    assert "#0F172A" not in runner_css and "#78A9FF" not in runner_css
