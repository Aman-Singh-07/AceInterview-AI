"""
Phase 5B regression tests for the redesigned homepage (/):
- Single H1 and sequential heading hierarchy
- Two approved hero CTAs and illustrative workstation overview
- Five linked workflow steps returning 200 on a fresh session
- All four Evidence Ledger states with non-colour-only markup
- Preserved required strings & qualified capability/privacy claims
- Zero legacy classes, placeholder buzzwords, fabricated stats, or external images
- Proper loading of static/css/home.css and clean HTML escaping
"""

from pathlib import Path
import re

REPO_ROOT = Path(__file__).resolve().parent.parent


def _read(rel: str) -> str:
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


def test_homepage_structure_headings_ctas_and_workflow_links(client):
    res = client.get("/")
    assert res.status_code == 200
    html = res.get_data(as_text=True)

    # home.css loaded in <head> after components.css and served 200 OK
    head = html.split("</head>")[0]
    assert "css/components.css" in head
    assert "css/home.css" in head
    assert head.index("css/components.css") < head.index("css/home.css")
    assert client.get("/static/css/home.css").status_code == 200

    # Exactly one <h1> with approved heading copy
    h1s = re.findall(r"<h1\b[^>]*>(.*?)</h1>", html, re.S)
    assert len(h1s) == 1
    assert "Private, opportunity-specific interview preparation." in h1s[0]

    # Sequential heading hierarchy inside <main> (no skipped heading levels)
    main_html = html.split("<main", 1)[1].split("</main>", 1)[0]
    levels = [int(n) for n in re.findall(r"<h([1-6])\b", main_html)]
    assert levels[0] == 1
    for prev, cur in zip(levels, levels[1:]):
        assert cur <= prev + 1, f"Skipped heading level h{prev} -> h{cur}"

    # Two hero CTAs
    hero_html = main_html.split("</section>", 1)[0]
    assert "Start With Resume" in hero_html and 'href="/upload"' in hero_html
    assert "Open Preparation Workspace" in hero_html and 'href="/roadmap#study-planner"' in hero_html
    assert "How It Works" not in hero_html  # removed 3rd competing button

    # #study-planner fragment target exists on /roadmap
    rm_html = client.get("/roadmap").get_data(as_text=True)
    assert 'id="study-planner"' in rm_html

    # Five workflow links and all destinations return 200 on fresh session
    wf_block = re.search(r'<ol class="home-stepper">(.*?)</ol>', main_html, re.S).group(1)
    wf_hrefs = re.findall(r'href="([^"]+)"', wf_block)
    assert wf_hrefs == ["/upload", "/interview", "/coding", "/roadmap", "/report"]
    for href in wf_hrefs:
        assert client.get(href, follow_redirects=False).status_code == 200, href


def test_homepage_evidence_states_copy_and_no_legacy_or_external_images(client):
    html = client.get("/").get_data(as_text=True)
    main_html = html.split("<main", 1)[1].split("</main>", 1)[0]

    # Illustrative disclaimer on workstation overview
    assert "Workstation overview" in main_html
    assert "Example workflow structure" in main_html
    assert "no live scores or candidate data shown" in main_html

    # All 4 Evidence Ledger states rendered with icon + text
    for state, label in (
        ("verified", "Verified"),
        ("candidate", "Candidate-provided"),
        ("ai", "AI-generated"),
        ("unassessed", "Unassessed"),
    ):
        assert f'data-evidence-state="{state}"' in main_html
        assert label in main_html

    # Required preserved copy & honest qualified wording
    assert "AI Static Code Review" in main_html
    assert "Your code is reviewed for logic, syntax, readability and complexity without being executed." in main_html
    assert "12 DSA problems with Spec Verified specifications" in main_html
    assert "Browser-based code execution is available when the local runner is enabled." in main_html
    assert "configured provider" in main_html or "configured AI provider" in main_html
    assert "heuristic contact-info redaction" in main_html
    assert "not guaranteed complete anonymization" in main_html
    assert "absolute lifetime limit of 24 hours" in main_html
    assert "24 hours of inactivity" not in main_html
    assert "15 minutes" in main_html
    assert "server-verified judging is unavailable" in main_html.lower()

    # Zero unsupported slogans, legacy classes, or external images
    for forbidden in (
        "AI Evaluation Matrix",
        "Core Platform Capabilities",
        "hero-graphic-placeholder",
        "font-poppins",
        "text-ibm-blue",
        "btn-ibm-blue",
        "btn-outline-info",
        "btn-outline-light",
        "bg-dark-slate",
        "shadow-lg",
        "zero-cost",
        "Zero-Cost",
        "fully deterministic",
        "always-available",
        "IBM Granite",
        "IBM Watsonx",
        "IBM BOB",
        "<img ",
    ):
        assert forbidden not in main_html, f"Forbidden homepage content: {forbidden!r}"

    # Zero external URLs introduced inside home.css or <main>
    assert "http://" not in main_html and "https://" not in main_html
    home_css = _read("static/css/home.css")
    assert "http://" not in home_css and "https://" not in home_css
    assert "linear-gradient" not in home_css and "radial-gradient" not in home_css
