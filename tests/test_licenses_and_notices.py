"""Verification tests for AceInterview AI MIT licensing docs, /licenses/ page, and notices."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re

REPO_ROOT = Path(__file__).resolve().parent.parent
LICENSES_DIR = REPO_ROOT / "licenses"


def test_root_mit_license_preserved():
    lic = (REPO_ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "MIT License" in lic
    assert "Copyright (c) 2026 Aman Singh" in lic


def test_licenses_directory_and_texts_present():
    assert (LICENSES_DIR / "THIRD_PARTY_NOTICES.md").is_file()
    for rel in (
        "LICENSES/MIT.txt",
        "LICENSES/Apache-2.0.txt",
        "LICENSES/GPL-2.0.txt",
        "LICENSES/MPL-2.0.txt",
        "LICENSES/BSD-3-Clause.txt",
        "LICENSES/BSD-2-Clause.txt",
        "LICENSES/zlib.txt",
        "LICENSES/bzip2.txt",
        "LICENSES/TeaVM/Rhino-1.7.15-LICENSE.txt",
        "LICENSES/TeaVM/HPPC-0.10.0-LICENSE.txt",
        "LICENSES/TeaVM/ThreeTen-Backport-BSD-3-Clause.txt",
        "LICENSES/TeaVM/Apache-Harmony-ATTRIBUTION.txt",
        "LICENSES/TeaVM/Joda-Time-2.12.2-NOTICE.txt",
        "LICENSES/Unicode/Unicode-CLDR-37-Data-Files-LICENSE.txt",
        "LICENSES/Unicode/Unicode-1991-2005-TeaVM-Regex-NOTICE.txt",
        "LICENSES/Unicode/Unicode-1991-2022-Libcxx-NOTICE.txt",
        "LICENSES/Python/Pyodide-0.29.5-LICENSE.txt",
        "LICENSES/Python/hiwire-6a1e6728-LICENSE.txt",
        "LICENSES/Python/CPython-3.13.2-LICENSE.txt",
        "LICENSES/Python/Emscripten-4.0.9-LICENSE.txt",
        "LICENSES/Python/libffi-f08493d2-LICENSE.txt",
        "LICENSES/Python/expat-2.6.4-COPYING.txt",
        "LICENSES/Python/libmpdec-BSD-2-Clause.txt",
        "LICENSES/Python/HACL-Star-MIT-NOTICE.txt",
        "LICENSES/Python/mimalloc-2.1.2-LICENSE.txt",
        "LICENSES/LLVM/Sandia-Kokkos-v4.0-NTESS-NOTICE.txt",
        "LICENSES/LLVM/NetBSD-UC-Regents-fts-BSD-3-Clause.txt",
        "LICENSES/LLVM/stb_sprintf-Unlicense-MIT.txt",
        "LICENSES/Fonts/Inter-OFL-1.1.txt",
        "LICENSES/Fonts/JetBrainsMono-OFL-1.1.txt",
    ):
        p = LICENSES_DIR / rel
        assert p.is_file() and p.stat().st_size > 100, f"Missing or tiny license file: {rel}"


def test_licenses_route_and_all_internal_links(client):
    resp_slash = client.get("/licenses/")
    assert resp_slash.status_code == 200
    body = resp_slash.get_data(as_text=True)
    assert client.get("/licenses").status_code == 200

    for token in (
        "MIT License",
        "890adb6410dab4606a4f26a942aed02fb2f55387",
        "rhino-1.7.15-sources.jar",
        "pyodide/pyodide/releases/tag/0.29.5",
        "16B7ACFDA1563F81A5D8CB4F6A7DC612E062825CE246A2BEA645E4B4991168A3",
        "memfs.wasm.gz",
        "IBM watsonx.ai",
    ):
        assert token in body, f"Missing token on /licenses/: {token}"

    hrefs = sorted(set(re.findall(r'href="(/licenses/[^"]+)"', body)))
    assert len(hrefs) >= 35
    for href in hrefs:
        r = client.get(href)
        assert r.status_code == 200, f"Broken link on /licenses/: {href}"
        assert r.headers.get("X-Content-Type-Options") == "nosniff"
        assert "text/plain" in r.headers.get("Content-Type", "")
        assert len(r.data) > 100


def test_licenses_route_blocks_traversal_and_non_text(client):
    for bad in (
        "/licenses/../app.py",
        "/licenses/..%2fapp.py",
        "/licenses/LICENSES/../../config.py",
        "/licenses/LICENSES/nonexistent.txt",
        "/licenses/LICENSES/foo.html",
        "/licenses/LICENSES/foo.py",
    ):
        assert client.get(bad).status_code == 404, f"Should reject {bad}"


def test_footer_readme_and_runner_link_licenses(client):
    year = str(datetime.now().year)
    landing = client.get("/").get_data(as_text=True)
    assert f"&copy; {year} AceInterview AI." in landing
    assert "All rights reserved" not in landing
    assert 'href="/licenses/"' in landing
    assert "MIT License" in landing

    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "only" in readme.lower() or "strictly to original" in readme.lower()
    assert "licenses/THIRD_PARTY_NOTICES.md" in readme
    assert "rhino-1.7.15-sources.jar" in readme
    assert "never leaves our servers" not in readme.lower()

    runner_idx = (REPO_ROOT / "browser_runner" / "index.html").read_text(encoding="utf-8")
    assert "./THIRD_PARTY_NOTICES.md" in runner_idx
    assert "rhino-1.7.15-sources.jar" in runner_idx
    assert "pyodide/pyodide/releases/tag/0.29.5" in runner_idx
    assert "890adb6410dab4606a4f26a942aed02fb2f55387" in runner_idx
    assert "never leaves" not in runner_idx.lower()
