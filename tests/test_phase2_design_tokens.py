"""
Phase 2 regression tests: Graphite + Deep Teal semantic tokens, self-hosted
Inter / JetBrains Mono WOFF2 fonts, Poppins & Google Fonts removal, tightened
CSP, legacy compatibility aliases, and WCAG 2.2 AA contrast verification.
"""

import hashlib
from pathlib import Path
import re

REPO_ROOT = Path(__file__).resolve().parent.parent

EXPECTED_FONTS = {
    "static/fonts/inter/InterVariable.woff2": (
        352240,
        "693B77D4F32EE9B8BFC995589B5FAD5E99ADF2832738661F5402F9978429A8E3",
    ),
    "static/fonts/jetbrains-mono/JetBrainsMono-Regular.woff2": (
        92164,
        "A9CB1CD82332B23A47E3A1239D25D13C86D16C4220695E34B243EFFA999F45F2",
    ),
    "static/fonts/jetbrains-mono/JetBrainsMono-Medium.woff2": (
        93824,
        "086C48DFBEA9DDAFF1320F7E09399B8E2924E88CE67453721255DB3BDBB5A353",
    ),
    "static/fonts/jetbrains-mono/JetBrainsMono-SemiBold.woff2": (
        94472,
        "918EDAD542A1DA608FD2BA8DAEBAFF9AC802309103FE760EED465B8B4E47FAF1",
    ),
    "static/fonts/jetbrains-mono/JetBrainsMono-Bold.woff2": (
        94588,
        "C503CC5EC5F8B2C7666B7ECDA1ADF44BD45F2E6579B2EBA0FC292150416588A2",
    ),
}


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


def test_self_hosted_fonts_integrity_and_serving(client):
    for rel, (expected_size, expected_sha) in EXPECTED_FONTS.items():
        path = REPO_ROOT / rel
        assert path.is_file(), f"Missing font file: {rel}"
        raw = path.read_bytes()
        assert len(raw) == expected_size, f"Size mismatch for {rel}: {len(raw)}"
        assert hashlib.sha256(raw).hexdigest().upper() == expected_sha
        url = "/" + rel
        res = client.get(url)
        assert res.status_code == 200, f"Failed serving {url}"
        assert "woff2" in res.headers.get("Content-Type", "").lower()
        assert len(res.data) == expected_size


def test_poppins_and_google_fonts_removed_and_csp_tightened(client):
    base_html = _read("templates/base.html")
    main_css = _read("static/css/main.css")

    assert "fonts.googleapis.com" not in base_html
    assert "fonts.gstatic.com" not in base_html
    assert "Poppins" not in base_html
    assert "preload" not in base_html.lower()

    # @font-face rules declare font-display: swap and local woff2 only
    faces = re.findall(r"@font-face\s*\{([^}]+)\}", main_css)
    assert len(faces) == 5
    for block in faces:
        assert "font-display: swap;" in block
        assert "format('woff2')" in block
        assert "http://" not in block and "https://" not in block

    # .font-poppins remains as a deprecated compatibility class mapped to Inter
    assert ".font-poppins { font-family: var(--font-sans); }" in main_css
    assert "'Poppins'" not in main_css
    assert '"Poppins"' not in main_css

    # Compatibility aliases preserved and IBM aliases marked deprecated
    for alias in (
        "--bg-dark-slate: var(--app-bg);",
        "--bg-console: var(--surface-console);",
        "--bg-surface: var(--surface-primary);",
        "--bg-surface-elevated: var(--surface-elevated);",
        "--border-subtle: var(--border-default);",
        "--ibm-blue: var(--action-primary);",
        "--ibm-blue-hover: var(--action-hover);",
        "--ibm-blue-text: var(--link-text);",
        "DEPRECATED:",
    ):
        assert alias in main_css

    # Strict CSP removes external Google Fonts origins while preserving self + jsDelivr
    resp = client.get("/")
    csp = resp.headers.get("Content-Security-Policy", "")
    assert "fonts.googleapis.com" not in csp
    assert "fonts.gstatic.com" not in csp
    assert "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net;" in csp
    assert "font-src 'self' https://cdn.jsdelivr.net;" in csp
    assert "script-src 'self' https://cdn.jsdelivr.net;" in csp

    # Font OFL license notices listed in THIRD_PARTY_NOTICES.md and served via /licenses/
    notices = _read("licenses/THIRD_PARTY_NOTICES.md")
    assert "Inter-OFL-1.1.txt" in notices
    assert "JetBrainsMono-OFL-1.1.txt" in notices
    for lic_url in (
        "/licenses/LICENSES/Fonts/Inter-OFL-1.1.txt",
        "/licenses/LICENSES/Fonts/JetBrainsMono-OFL-1.1.txt",
    ):
        r = client.get(lic_url)
        assert r.status_code == 200
        assert "SIL OPEN FONT LICENSE Version 1.1" in r.get_data(as_text=True)


def test_full_phase2_wcag_contrast_matrix():
    css = _read("static/css/main.css")
    light = _extract_tokens(css, ':root,\n[data-bs-theme="light"]')
    dark = _extract_tokens(css, '[data-bs-theme="dark"]')

    def check_all(theme_name: str, t: dict):
        # Text on all surfaces (4.5:1 normal text)
        checks = [
            ("text-primary on app-bg", t["--text-primary"], t["--app-bg"], 4.5),
            ("text-primary on surface-primary", t["--text-primary"], t["--surface-primary"], 4.5),
            ("text-primary on surface-secondary", t["--text-primary"], t["--surface-secondary"], 4.5),
            ("text-primary on surface-elevated", t["--text-primary"], t["--surface-elevated"], 4.5),
            ("text-primary on surface-console", t["--text-primary"], t["--surface-console"], 4.5),
            ("text-secondary on app-bg", t["--text-secondary"], t["--app-bg"], 4.5),
            ("text-secondary on surface-primary", t["--text-secondary"], t["--surface-primary"], 4.5),
            ("text-secondary on surface-secondary", t["--text-secondary"], t["--surface-secondary"], 4.5),
            ("text-secondary on surface-elevated", t["--text-secondary"], t["--surface-elevated"], 4.5),
            ("text-muted on app-bg", t["--text-muted"], t["--app-bg"], 4.5),
            ("text-muted on surface-primary", t["--text-muted"], t["--surface-primary"], 4.5),
            ("text-muted on surface-secondary", t["--text-muted"], t["--surface-secondary"], 4.5),
            ("text-muted on surface-elevated", t["--text-muted"], t["--surface-elevated"], 4.5),
            ("text-muted on surface-console", t["--text-muted"], t["--surface-console"], 4.5),
            # Buttons & disabled states
            ("primary btn text on action-primary", t["--action-primary-text"], t["--action-primary"], 4.5),
            ("primary btn text on action-hover", t["--action-primary-text"], t["--action-hover"], 4.5),
            ("disabled btn text on action-disabled", t["--action-disabled-text"], t["--action-disabled"], 4.5),
            ("outline-light on surface-primary", t["--text-primary"], t["--surface-primary"], 4.5),
            ("outline-secondary on surface-primary", t["--text-secondary"], t["--surface-primary"], 4.5),
            ("disabled input text on elevated", t["--text-muted"], t["--surface-elevated"], 4.5),
            # Links & active navigation
            ("link-text on app-bg", t["--link-text"], t["--app-bg"], 4.5),
            ("link-text on surface-primary", t["--link-text"], t["--surface-primary"], 4.5),
            ("link-text on surface-secondary (active nav/tab)", t["--link-text"], t["--surface-secondary"], 4.5),
            # Placeholders & disabled nav
            ("placeholder on surface-primary", t["--text-muted"], t["--surface-primary"], 4.5),
            ("disabled nav on app-bg", t["--text-muted"], t["--app-bg"], 4.5),
            # Alerts & subtle badges
            ("status-success on success-bg", t["--status-success"], t["--status-success-bg"], 4.5),
            ("status-warning on warning-bg", t["--status-warning"], t["--status-warning-bg"], 4.5),
            ("status-error on error-bg", t["--status-error"], t["--status-error-bg"], 4.5),
            ("status-info on info-bg", t["--status-info"], t["--status-info-bg"], 4.5),
            # Component boundaries & focus indicators (3.0:1 UI contrast)
            ("interactive-outline on app-bg", t["--interactive-outline"], t["--app-bg"], 3.0),
            ("interactive-outline on surface-primary", t["--interactive-outline"], t["--surface-primary"], 3.0),
            ("interactive-outline on surface-secondary", t["--interactive-outline"], t["--surface-secondary"], 3.0),
            ("focus-ring on app-bg", t["--focus-ring"], t["--app-bg"], 3.0),
            ("focus-ring on surface-primary", t["--focus-ring"], t["--surface-primary"], 3.0),
            ("focus-ring on surface-secondary", t["--focus-ring"], t["--surface-secondary"], 3.0),
            ("status-success-border on success-bg", t["--status-success-border"], t["--status-success-bg"], 3.0),
            ("status-warning-border on warning-bg", t["--status-warning-border"], t["--status-warning-bg"], 3.0),
            ("status-error-border on error-bg", t["--status-error-border"], t["--status-error-bg"], 3.0),
            ("status-info-border on info-bg", t["--status-info-border"], t["--status-info-bg"], 3.0),
        ]
        # Theme-specific filled badges
        if theme_name == "light":
            checks += [
                ("badge bg-success (#FFF on success)", "#FFFFFF", t["--status-success"], 4.5),
                ("badge bg-danger (#FFF on error)", "#FFFFFF", t["--status-error"], 4.5),
                ("badge bg-secondary (#FFF on text-secondary)", "#FFFFFF", t["--text-secondary"], 4.5),
            ]
        else:
            checks += [
                ("badge bg-secondary (primary on elevated)", t["--text-primary"], t["--surface-elevated"], 4.5),
            ]
        for label, fg, bg, minimum in checks:
            ratio = _contrast(fg, bg)
            assert ratio >= minimum, f"[{theme_name}] {label}: {fg} on {bg} = {ratio:.2f}:1 < {minimum}:1"

    check_all("light", light)
    check_all("dark", dark)
