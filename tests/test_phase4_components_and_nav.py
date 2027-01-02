"""
Phase 4 regression tests: shared component system (ui_macros.html +
components.css), four Evidence Ledger states, auto-escaping and disabled
semantics, unified 5-item primary navigation across /, fresh, uploaded, and
completed workflow states, and window.syncNavbarWorkflow compatibility.
"""

import json
from pathlib import Path
import re
import shutil
import subprocess

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent


def _read(rel: str) -> str:
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


def _extract_tokens(css_text: str, selector_marker: str) -> dict:
    idx = css_text.index(selector_marker)
    start = css_text.index("{", idx) + 1
    end = css_text.index("}", start)
    return dict(re.findall(r"(--[a-z0-9-]+)\s*:\s*([^;]+);", css_text[start:end]))


def _srgb_to_lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _contrast(fg: str, bg: str) -> float:
    def lum(hx: str) -> float:
        h = hx.strip().lstrip("#")
        r, g, b = (int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))
        return 0.2126 * _srgb_to_lin(r) + 0.7152 * _srgb_to_lin(g) + 0.0722 * _srgb_to_lin(b)

    l1, l2 = sorted((lum(fg), lum(bg)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


def test_components_css_loaded_after_main_css_and_evidence_styles(client):
    res = client.get("/")
    assert res.status_code == 200
    head = res.get_data(as_text=True).split("</head>")[0]
    assert "css/main.css" in head
    assert "css/components.css" in head
    assert head.index("css/main.css") < head.index("css/components.css")
    assert "bootstrap-icons@1.11.1" in head

    css_res = client.get("/static/css/components.css")
    assert css_res.status_code == 200
    comp_css = _read("static/css/components.css")
    main_css = _read("static/css/main.css")

    # Distinct border styles for the 4 Evidence Ledger states (no teal on evidence)
    ev_blocks = {
        st: re.search(rf"\.ui-evidence-{st}\s*\{{([^}}]+)\}}", comp_css).group(1)
        for st in ("verified", "candidate", "ai", "unassessed")
    }
    assert "border-style: solid;" in ev_blocks["verified"]
    assert "border-style: solid;" in ev_blocks["candidate"]
    assert "border-style: dashed;" in ev_blocks["ai"]
    assert "border-style: dotted;" in ev_blocks["unassessed"]
    assert "action-primary" not in ev_blocks["ai"]
    assert "status-success" not in ev_blocks["ai"]
    assert "status-success" not in ev_blocks["candidate"]

    # Contrast verification for component token pairs in Light and Dark
    light = _extract_tokens(main_css, ':root,\n[data-bs-theme="light"]')
    dark = _extract_tokens(main_css, '[data-bs-theme="dark"]')
    for name, t in (("light", light), ("dark", dark)):
        assert _contrast(t["--status-success"], t["--status-success-bg"]) >= 4.5, name
        assert _contrast(t["--text-primary"], t["--surface-secondary"]) >= 4.5, name
        assert _contrast(t["--status-info"], t["--status-info-bg"]) >= 4.5, name
        assert _contrast(t["--text-secondary"], t["--surface-primary"]) >= 4.5, name
        assert _contrast(t["--action-primary-text"], t["--action-primary"]) >= 4.5, name
        assert _contrast(t["--action-disabled-text"], t["--action-disabled"]) >= 4.5, name
        assert _contrast(t["--status-error"], t["--status-error-bg"]) >= 4.5, name
        assert _contrast(t["--status-warning"], t["--status-warning-bg"]) >= 4.5, name

    # Print parity marker retained
    assert ".ui-evidence" in _read("static/css/progress_report.css")


def test_ui_macros_render_autoescape_and_disabled_semantics(app):
    tpl = """
{% from 'components/ui_macros.html' import evidence_badge, action_button, surface_card, page_header, section_heading, alert_banner, score_bar, empty_state, disclosure_panel, table_wrap %}
{{ evidence_badge('verified') }}
{{ evidence_badge('candidate') }}
{{ evidence_badge('ai') }}
{{ evidence_badge('unassessed') }}
{{ evidence_badge('unknown_state', label='<script>alert(1)</script>', compact=True) }}
{{ action_button('Run', variant='primary', btn_id='b1', icon='bi-play-fill', disabled=True) }}
{{ action_button('Go', variant='secondary', href='javascript:alert(1)') }}
{{ action_button('Locked', variant='ghost', href='/coding', disabled=True) }}
{{ page_header('Title <x>', subtitle='Sub', eyebrow='Eyebrow', evidence_state='ai') }}
{{ section_heading('Sec', icon='bi-list', meta='2/3') }}
{{ alert_banner(tone='error', title='Oops', message='Bad <b>input</b>', role='alert') }}
{{ score_bar('Logic', 80, 100, tone='good', caption='Good progress') }}
{{ score_bar('Empty', None, 100, tone='bad_tone') }}
{{ empty_state('Nothing yet', 'Upload a resume.', cta_label='Upload', cta_href='/upload') }}
{% call surface_card(variant='secondary', padding='sm') %}Card body{% endcall %}
{% call disclosure_panel('Details') %}Hidden detail{% endcall %}
{% call table_wrap() %}<table class="ui-table"><thead><tr><th scope="col">Col</th></tr></thead><tbody><tr><td>Val</td></tr></tbody></table>{% endcall %}
"""
    with app.app_context():
        rendered = app.jinja_env.from_string(tpl).render()

    # All 4 states present with icons & text labels
    assert 'data-evidence-state="verified"' in rendered and "Verified" in rendered and "bi-check-circle-fill" in rendered
    assert 'data-evidence-state="candidate"' in rendered and "Candidate-provided" in rendered and "bi-person-check" in rendered
    assert 'data-evidence-state="ai"' in rendered and "AI-generated" in rendered and "bi-stars" in rendered
    assert 'data-evidence-state="unassessed"' in rendered and "Unassessed" in rendered and "bi-dash-circle" in rendered

    # XSS / escaping safeguards
    assert "<script>alert(1)</script>" not in rendered
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in rendered
    assert "&lt;x&gt;" in rendered and "&lt;b&gt;input&lt;/b&gt;" in rendered
    assert 'href="javascript:' not in rendered

    # Disabled semantics
    assert 'id="b1" class="ui-btn ui-btn-primary" disabled aria-disabled="true"' in rendered
    assert '<a role="link" aria-disabled="true" tabindex="-1"' in rendered
    assert 'href="/coding"' not in rendered.split('role="link"')[1].split("</a>")[0]

    # Score bar clamps & renders explicit accessible values
    assert 'aria-valuenow="80"' in rendered and "80 / 100" in rendered
    assert 'ui-score-bar-unassessed' in rendered and "Unassessed" in rendered
    assert "ui-disclosure" in rendered and "ui-table-wrap" in rendered


def test_five_item_navigation_states_and_routes(client):
    expected_labels = ["Resume", "Interview", "Code", "Plan", "Report"]

    def extract_nav_links(html: str):
        nav = html.split("</nav>")[0]
        return re.findall(r'<li class="nav-item" data-nav-stage="([^"]+)">\s*<a ([^>]+)>(.*?)</a>', nav, re.S)

    # 1. Homepage (/) — exact 5 items + Get Started CTA
    home_html = client.get("/").get_data(as_text=True)
    home_links = extract_nav_links(home_html)
    assert [s for s, _, _ in home_links] == ["resume", "interview", "coding", "roadmap", "report"]
    assert all(lbl in home_links[i][2] for i, lbl in enumerate(expected_labels))
    assert 'href="/upload"' in home_links[0][1]
    assert "Get Started" in home_html.split("</nav>")[0]

    # 2. Fresh inner session (/upload) — Resume -> /upload, active, no checkmark, Start Fresh present
    up_html = client.get("/upload").get_data(as_text=True)
    up_links = extract_nav_links(up_html)
    assert [s for s, _, _ in up_links] == ["resume", "interview", "coding", "roadmap", "report"]
    assert 'href="/upload"' in up_links[0][1]
    assert 'aria-current="page"' in up_links[0][1]
    assert "(Uploaded)" not in up_links[0][2] and "(Completed)" not in up_links[0][2]
    assert 'data-action="start-fresh-opportunity"' in up_html

    # 3. Uploaded-but-not-completed state — Resume stays /upload with (Uploaded) indicator
    safe_fn = "resume_" + "3" * 32 + ".pdf"
    with client.session_transaction() as sess:
        sess["uploaded_filename"] = safe_fn
        sess["uploaded_role"] = "Backend Developer"
        sess["resume_status"] = "pending"
    up2_links = extract_nav_links(client.get("/coding").get_data(as_text=True))
    assert 'href="/upload"' in up2_links[0][1]
    assert "(Uploaded)" in up2_links[0][2]
    assert "bi-file-earmark-check" in up2_links[0][2]
    assert 'aria-current="page"' in up2_links[2][1]  # Code active on /coding

    # 4. Completed resume state — Resume smart-links to /dashboard and activates on both /upload & /dashboard
    with client.session_transaction() as sess:
        sess["analyzed_filename"] = safe_fn
        sess["analyzed_role"] = "Backend Developer"
        sess["target_role"] = "Backend Developer"
        sess["resume_status"] = "completed"
        sess["ats_score"] = 84

    for path in ("/dashboard", "/upload"):
        links = extract_nav_links(client.get(path).get_data(as_text=True))
        assert 'href="/dashboard"' in links[0][1]
        assert 'aria-current="page"' in links[0][1]
        assert "(Completed)" in links[0][2]
        assert "bi-check-circle-fill" in links[0][2]

    # /coding/result activates Code; /roadmap activates Plan; /report activates Report
    assert 'aria-current="page"' in extract_nav_links(client.get("/interview").get_data(as_text=True))[1][1]
    assert 'aria-current="page"' in extract_nav_links(client.get("/roadmap").get_data(as_text=True))[3][1]
    assert 'aria-current="page"' in extract_nav_links(client.get("/report").get_data(as_text=True))[4][1]


def test_sync_navbar_workflow_js_node():
    node = shutil.which("node") or shutil.which("node.exe")
    if not node:
        pytest.skip("Node.js unavailable.")
    main_js = _read("static/js/main.js")
    assert ".innerHTML" not in main_js

    harness = r"""
const vm = require('node:vm');
const SRC = __MAIN_JS__;
function makeEl(tag) {
  return {
    tagName: tag,
    className: '',
    href: '',
    attrs: {},
    children: [],
    setAttribute(k, v) { this.attrs[k] = v; },
    appendChild(c) { this.children.push(c); return c; },
    replaceChildren() { this.children = []; },
  };
}
function runCase(pathname, wf) {
  const nodes = {};
  for (const s of ['resume', 'interview', 'coding', 'roadmap', 'report']) {
    nodes[s] = makeEl('li');
  }
  const win = {
    location: { pathname },
    document: {
      addEventListener() {},
      querySelector(sel) {
        const m = sel.match(/\[data-nav-stage="([^"]+)"\]/);
        return m ? nodes[m[1]] || null : null;
      },
      createElement(tag) { return makeEl(tag); },
      createTextNode(txt) { return { text: txt }; },
    },
  };
  win.window = win;
  vm.createContext(win);
  vm.runInContext(SRC, win);
  win.syncNavbarWorkflow(wf);
  const out = {};
  for (const [k, li] of Object.entries(nodes)) {
    const a = li.children[0];
    out[k] = {
      href: a.href,
      cls: a.className,
      current: a.attrs['aria-current'] || null,
      text: a.children.map((c) => c.text || '').join(''),
      sr: a.children.filter((c) => c.className === 'visually-hidden').map((c) => c.textContent || '').join(''),
      icon: a.children.filter((c) => c.tagName === 'i').map((c) => c.className).join(''),
    };
  }
  return out;
}
console.log(JSON.stringify({
  fresh: runCase('/upload', {}),
  uploaded: runCase('/coding/result', { resume_uploaded: true, resume_completed: false }),
  completed: runCase('/dashboard', { resume_uploaded: true, resume_completed: true, interview_completed: true, coding_completed: true, roadmap_completed: true }),
}));
"""
    script = harness.replace("__MAIN_JS__", json.dumps(main_js))
    proc = subprocess.run([node, "-e", script], capture_output=True, text=True, check=True, timeout=10)
    res = json.loads(proc.stdout)

    assert res["fresh"]["resume"]["href"] == "/upload"
    assert res["fresh"]["resume"]["current"] == "page"
    assert res["fresh"]["resume"]["icon"] == ""

    assert res["uploaded"]["resume"]["href"] == "/upload"
    assert "bi-file-earmark-check" in res["uploaded"]["resume"]["icon"]
    assert res["uploaded"]["resume"]["sr"] == " (Uploaded)"
    assert res["uploaded"]["coding"]["current"] == "page"
    assert res["uploaded"]["coding"]["text"].startswith("Code")

    assert res["completed"]["resume"]["href"] == "/dashboard"
    assert res["completed"]["resume"]["current"] == "page"
    assert "bi-check-circle-fill" in res["completed"]["resume"]["icon"]
    assert res["completed"]["resume"]["sr"] == " (Completed)"
    assert res["completed"]["roadmap"]["text"].startswith("Plan")
    assert "bi-check-circle-fill" in res["completed"]["roadmap"]["icon"]
    assert res["completed"]["report"]["icon"] == ""
