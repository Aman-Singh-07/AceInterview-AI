"""
tests/test_phase9e_dual_theme.py

Phase 9E regression tests for:
- Workstream A: Dual-theme semantic design system (Light, Dark, System),
  early CSP-safe initialization, storage resilience, OS change handling,
  Start Fresh / session-clear persistence, and WCAG 2.2 AA contrast validation.
- Workstream B: Simplified unified navigation across landing and inner routes,
  zero duplicate legacy nav destinations, and mobile toggle structure.
- Workstream C: Accurate documentation refresh (README.md).
"""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent


def _read(rel: str) -> str:
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


def _extract_css_tokens(css_text: str, selector_marker: str) -> dict:
    idx = css_text.index(selector_marker)
    block_start = css_text.index("{", idx) + 1
    block_end = css_text.index("}", block_start)
    block = css_text[block_start:block_end]
    return dict(re.findall(r"(--[a-z0-9-]+)\s*:\s*([^;]+);", block))


def _srgb_to_lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _contrast_ratio(fg: str, bg: str) -> float:
    def lum(hx: str) -> float:
        h = hx.strip().lstrip("#")
        r, g, b = (int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))
        return 0.2126 * _srgb_to_lin(r) + 0.7152 * _srgb_to_lin(g) + 0.0722 * _srgb_to_lin(b)

    l1, l2 = sorted((lum(fg), lum(bg)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


def test_theme_initializer_present_csp_safe_and_controls_accessible_on_all_routes(client):
    # Seed minimal resume session so /dashboard renders 200 too
    with client.session_transaction() as sess:
        sess["uploaded_filename"] = "resume_" + ("a" * 32) + ".pdf"
        sess["analyzed_filename"] = sess["uploaded_filename"]
        sess["target_role"] = "Backend Developer"
        sess["analyzed_role"] = "Backend Developer"
        sess["resume_status"] = "completed"
        sess["ats_score"] = 82

    for route in ("/", "/upload", "/dashboard", "/roadmap", "/interview", "/coding", "/report"):
        res = client.get(route)
        assert res.status_code == 200, f"Route {route} failed: {res.status_code}"
        html = res.get_data(as_text=True)

        # CSP stays strict (no unsafe-inline scripts) and theme_init.js loads in <head> before main.css
        csp = res.headers.get("Content-Security-Policy", "")
        assert "script-src 'self' https://cdn.jsdelivr.net" in csp
        assert "unsafe-inline" not in csp.split("style-src")[0]
        head_html = html.split("</head>")[0]
        assert "theme_init.js" in head_html
        assert head_html.index("theme_init.js") < head_html.index("css/main.css")

        # Exactly one appearance selector button with all three labeled options
        assert html.count('id="theme-menu-btn"') == 1
        for choice, label in (("light", "Light"), ("dark", "Dark"), ("system", "System")):
            assert f'data-theme-choice="{choice}"' in html
            assert label in html

        # Accessible default markup fallback
        assert 'data-theme-preference="system"' in html


def test_theme_resolution_override_system_changes_and_storage_resilience():
    node = shutil.which("node") or shutil.which("node.exe")
    if not node:
        pytest.skip("Node.js unavailable.")
    theme_js = _read("static/js/theme_init.js")
    lifecycle_js = _read("static/js/session_lifecycle.js")

    harness = r"""
const vm = require('node:vm');
const THEME_SRC = __THEME_SRC__;
const LIFE_SRC = __LIFE_SRC__;

function makeEnv({ stored = null, throwStorage = false, osDark = false, hasMatchMedia = true } = {}) {
  const store = new Map();
  if (stored !== null) store.set('ace_theme_preference_v1', stored);
  const listeners = [];
  const attrs = {};
  const btnAttrs = {};
  const mq = hasMatchMedia ? {
    matches: osDark,
    addEventListener(ev, fn) { if (ev === 'change') listeners.push(fn); },
  } : undefined;
  const fakeStorage = throwStorage ? {
    getItem() { throw new Error('blocked'); },
    setItem() { throw new Error('blocked'); },
    removeItem() { throw new Error('blocked'); },
  } : {
    getItem(k) { return store.has(k) ? store.get(k) : null; },
    setItem(k, v) { store.set(k, String(v)); },
    removeItem(k) { store.delete(k); },
  };
  const win = {
    localStorage: fakeStorage,
    sessionStorage: {
      _m: new Map([['ace_local_practice_last_run_v1', 'run1']]),
      removeItem(k) { this._m.delete(k); },
    },
    matchMedia: hasMatchMedia ? () => mq : undefined,
    CustomEvent: class CustomEvent { constructor(name, opts) { this.type = name; this.detail = opts?.detail; } },
    dispatchEvent() {},
    document: {
      documentElement: {
        style: {},
        setAttribute(k, v) { attrs[k] = v; },
        getAttribute(k) { return attrs[k]; },
      },
      getElementById(id) {
        if (id === 'theme-menu-btn') return { setAttribute(k, v) { btnAttrs[k] = v; } };
        return null;
      },
      querySelectorAll() { return []; },
      addEventListener() {},
    },
  };
  // Seed opportunity keys alongside theme preference
  if (!throwStorage) {
    store.set('ace_practice_drafts_v1', '{"p01":"code"}');
    store.set('ace_practice_tests_v1', '[]');
    store.set('ace_practice_history_v1', '[]');
  }
  vm.createContext(win);
  vm.runInContext(THEME_SRC, win);
  vm.runInContext(LIFE_SRC, win);
  return { win, store, attrs, mq, listeners, btnAttrs };
}

const out = {};

// 1. Default system following OS dark
const e1 = makeEnv({ osDark: true });
out.defaultSystemDark = { pref: e1.attrs['data-theme-preference'], bs: e1.attrs['data-bs-theme'] };

// 2. Default system following OS light + dynamic OS change to dark
const e2 = makeEnv({ osDark: false });
out.defaultSystemLight = e2.attrs['data-bs-theme'];
e2.mq.matches = true;
e2.listeners.forEach((fn) => fn());
out.afterOsSwitchDark = e2.attrs['data-bs-theme'];

// 3. Explicit Light overrides OS dark and ignores subsequent OS change
const e3 = makeEnv({ osDark: true });
e3.win.AceTheme.setPreference('light');
e3.mq.matches = false;
e3.mq.matches = true;
e3.listeners.forEach((fn) => fn());
out.explicitLight = {
  stored: e3.store.get('ace_theme_preference_v1'),
  bs: e3.attrs['data-bs-theme'],
  pref: e3.attrs['data-theme-preference'],
};

// 4. Explicit Dark overrides OS light and survives Start Fresh storage cleanup!
const e4 = makeEnv({ osDark: false });
e4.win.AceTheme.setPreference('dark');
const cleanRes = e4.win.AceSessionLifecycle.clearOpportunityBrowserStorage();
out.afterStartFresh = {
  ok: cleanRes.ok,
  themeStillStored: e4.store.get('ace_theme_preference_v1'),
  draftsCleared: !e4.store.has('ace_practice_drafts_v1'),
  testsCleared: !e4.store.has('ace_practice_tests_v1'),
  historyCleared: !e4.store.has('ace_practice_history_v1'),
  sessionRunCleared: !e4.win.sessionStorage._m.has('ace_local_practice_last_run_v1'),
};

// 5. Corrupted storage value falls back safely to system
const e5 = makeEnv({ stored: 'neon-purple', osDark: false });
out.corruptFallback = { pref: e5.attrs['data-theme-preference'], bs: e5.attrs['data-bs-theme'] };

// 6. Unavailable / throwing localStorage does not break rendering
const e6 = makeEnv({ throwStorage: true, osDark: true });
e6.win.AceTheme.setPreference('light');
out.blockedStorage = { bs: e6.attrs['data-bs-theme'] };

// 7. Missing matchMedia falls back safely to light
const e7 = makeEnv({ hasMatchMedia: false });
out.noMatchMedia = { pref: e7.attrs['data-theme-preference'], bs: e7.attrs['data-bs-theme'] };

console.log(JSON.stringify(out));
"""
    script = harness.replace("__THEME_SRC__", json.dumps(theme_js)).replace("__LIFE_SRC__", json.dumps(lifecycle_js))
    proc = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=15, check=True)
    res = json.loads(proc.stdout.strip())

    assert res["defaultSystemDark"] == {"pref": "system", "bs": "dark"}
    assert res["defaultSystemLight"] == "light"
    assert res["afterOsSwitchDark"] == "dark"
    assert res["explicitLight"] == {"stored": "light", "bs": "light", "pref": "light"}
    assert res["afterStartFresh"] == {
        "ok": True,
        "themeStillStored": "dark",
        "draftsCleared": True,
        "testsCleared": True,
        "historyCleared": True,
        "sessionRunCleared": True,
    }
    assert res["corruptFallback"] == {"pref": "system", "bs": "light"}
    assert res["blockedStorage"] == {"bs": "light"}
    assert res["noMatchMedia"] == {"pref": "system", "bs": "light"}


def test_wcag_contrast_directly_from_main_css_and_no_global_invert():
    css = _read("static/css/main.css")
    light = _extract_css_tokens(css, ':root,\n[data-bs-theme="light"]')
    dark = _extract_css_tokens(css, '[data-bs-theme="dark"]')

    pairs = [
        ("--text-primary", "--app-bg", 4.5),
        ("--text-primary", "--surface-primary", 4.5),
        ("--text-primary", "--surface-secondary", 4.5),
        ("--text-secondary", "--app-bg", 4.5),
        ("--text-secondary", "--surface-primary", 4.5),
        ("--text-secondary", "--surface-secondary", 4.5),
        ("--text-muted", "--surface-primary", 4.5),
        ("--text-muted", "--surface-secondary", 4.5),
        ("--link-text", "--app-bg", 4.5),
        ("--link-text", "--surface-primary", 4.5),
        ("--action-primary-text", "--action-primary", 4.5),
        ("--action-primary-text", "--action-hover", 4.5),
        ("--interactive-outline", "--app-bg", 3.0),
        ("--interactive-outline", "--surface-primary", 3.0),
        ("--interactive-outline", "--surface-secondary", 3.0),
        ("--focus-ring", "--surface-primary", 3.0),
        ("--status-success", "--status-success-bg", 4.5),
        ("--status-warning", "--status-warning-bg", 4.5),
        ("--status-error", "--status-error-bg", 4.5),
        ("--status-info", "--status-info-bg", 4.5),
    ]
    for name, tokens in (("light", light), ("dark", dark)):
        for fg, bg, minimum in pairs:
            ratio = _contrast_ratio(tokens[fg], tokens[bg])
            assert ratio >= minimum, f"[{name}] {fg} ({tokens[fg]}) on {bg} ({tokens[bg]}) = {ratio:.2f}:1 < {minimum}:1"

    # Zero global CSS inversion filters across every active stylesheet
    for css_path in (REPO_ROOT / "static" / "css").glob("*.css"):
        assert "invert(" not in css_path.read_text(encoding="utf-8").lower()


def test_simplified_navigation_report_print_and_readme_accuracy(client):
    home_nav = client.get("/").get_data(as_text=True).split("</nav>")[0]
    for expected in ('href="/upload"', 'href="/interview"', 'href="/coding"', 'href="/roadmap"', 'href="/report"', "Resume", "Interview", "Code", "Plan", "Report", "Get Started"):
        assert expected in home_nav
    assert 'href="/planner"' not in home_nav
    assert 'href="/progress-report"' not in home_nav

    inner_nav = client.get("/upload").get_data(as_text=True).split("</nav>")[0]
    for expected in ("Resume", "Interview", "Code", "Plan", "Report", "Start Fresh"):
        assert expected in inner_nav
    assert 'href="/planner"' not in inner_nav
    assert 'href="/progress-report"' not in inner_nav
    assert 'aria-disabled="true"' not in inner_nav

    # Legacy redirects preserved
    assert client.get("/planner", follow_redirects=False).status_code == 302
    assert client.get("/progress-report", follow_redirects=False).status_code == 302

    # On-screen report supports active theme; print CSS forces crisp light layout; download stays Light
    rep_html = client.get("/report").get_data(as_text=True)
    assert '<div class="pr-body p-2 p-md-4">' in rep_html
    pr_css = _read("static/css/progress_report.css")
    assert "@media print" in pr_css
    assert "color-scheme: light !important;" in pr_css
    dl_html = client.get("/report/download").get_data(as_text=True)
    assert "<script" not in dl_html.lower()
    assert "background: #FFFFFF" in dl_html

    # README accurately documents current Phase 9D/9E architecture without stale claims
    readme = _read("README.md")
    for expected in ("Light", "Dark", "System", "ace_theme_preference_v1", "/report/download", "/roadmap", "471 passed"):
        assert expected in readme
    for stale in ("IBM BOB", "119 tests", "5 blueprints", "SkillsBuild"):
        assert stale not in readme
