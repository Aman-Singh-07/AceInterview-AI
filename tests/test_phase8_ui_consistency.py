"""
tests/test_phase8_ui_consistency.py

Phase 8 regression tests for unified design tokens, WCAG 2.2 AA contrast &
accessibility fixes, consistent error cards, landing page accuracy, workflow
preservation, and safe DOM scripts across Phase 6 & 7 modules too.
"""

import os
import re


def _read_text(rel_path):
    root = os.path.dirname(os.path.dirname(__file__))
    with open(os.path.join(root, rel_path), "r", encoding="utf-8") as fh:
        return fh.read()


def test_unified_design_tokens_and_reduced_motion():
    main_css = _read_text("static/css/main.css")
    dash_css = _read_text("static/css/dashboard.css")
    planner_css = _read_text("static/css/planner.css")
    coding_css = _read_text("static/css/coding.css")

    for tok in (
        "--app-bg: #F6F7F7;",
        "--surface-primary: #FFFFFF;",
        "--surface-secondary: #EEF0F1;",
        "--surface-elevated: #E4E7E9;",
        "--surface-console: #F1F3F4;",
        "--app-bg: #0F1113;",
        "--surface-primary: #171A1D;",
        "--surface-secondary: #1F2327;",
        "--surface-elevated: #282D32;",
        "--surface-console: #0B0D0E;",
        "--border-strong: #747E87;",
        "--border-strong: #6B7580;",
        "--status-success: #6FD39A;",
        "--status-warning: #E6BA5C;",
        "--status-error: #F48C85;",
        "--status-info: #B8C0C8;",
        "color-scheme: light;",
        "color-scheme: dark;",
        ".nav-pills-compact .nav-link",
        ".nav-section-divider",
    ):
        assert tok in main_css, f"Missing token/rule in main.css: {tok}"

    # Verify duplicate .nav-pills-compact removed from coding.css
    assert ".nav-pills-compact .nav-link {" not in coding_css

    # Verify reduced motion guards across dashboard & planner too
    assert "prefers-reduced-motion: reduce" in dash_css
    assert "prefers-reduced-motion: reduce" in planner_css


def test_landing_page_and_error_pages_consistency(client):
    home = client.get("/").get_data(as_text=True)
    nav_home = home.split("</nav>")[0]
    assert 'href="/upload"' in home
    assert 'href="/roadmap"' in nav_home
    assert 'href="/report"' in nav_home
    assert 'href="/planner"' not in nav_home
    assert 'href="/progress-report"' not in nav_home
    assert "12 DSA problems with Spec Verified specifications" in home
    assert "progress-bar-striped" not in home  # removed misleading decorative 75% bar

    not_found = client.get("/nonexistent-phase8-route-xyz")
    assert not_found.status_code == 404
    nf_html = not_found.get_data(as_text=True)
    assert "card bg-surface border-secondary rounded-4" in nf_html
    assert "Page Not Found" in nf_html

    err_500 = _read_text("templates/errors/500.html")
    assert "card bg-surface border-secondary rounded-4" in err_500


def test_planner_tabs_and_progress_report_table_accessibility(client):
    assert client.get("/planner", follow_redirects=False).status_code == 302
    planner_html = client.get("/roadmap").get_data(as_text=True)
    assert "nav-pills-compact" in planner_html
    assert 'aria-selected="true"' in planner_html

    assert client.get("/progress-report", follow_redirects=False).status_code == 302
    pr_html = client.get("/report").get_data(as_text=True)
    assert pr_html.count('<th scope="col">') == 10  # 5 cols x 2 tables


def test_navbar_divider_preserves_official_workflow_locks(client):
    # Phase 9D: Navigation barriers replaced with free links + Start Fresh action;
    # section divider and consolidated Roadmap / Report links remain intact.
    upload_html = client.get("/upload").get_data(as_text=True)
    nav_html = upload_html.split("</nav>")[0]
    assert upload_html.count('aria-disabled="true"') == 0
    assert "nav-section-divider" in nav_html
    assert 'href="/roadmap"' in nav_html
    assert 'href="/report"' in nav_html
    assert 'href="/planner"' not in nav_html
    assert 'href="/progress-report"' not in nav_html
    assert 'data-action="start-fresh-opportunity"' in upload_html


def test_safe_dom_no_innerhtml_across_new_phase6_7_scripts():
    for js_name in ("planner.js", "planner_local.js", "progress_report.js"):
        src = _read_text(f"static/js/{js_name}")
        assert re.search(r"\.innerHTML\b", src) is None
        assert "onclick=" not in src.lower()
