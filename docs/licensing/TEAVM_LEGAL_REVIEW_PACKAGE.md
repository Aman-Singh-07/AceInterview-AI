# TeaVM / OpenJDK Legal Review Package

**Status:** **PENDING QUALIFIED LEGAL REVIEW — NOT A LEGAL OPINION**

This package summarizes the verified technical facts, source lineage, license texts, build patches, and open legal questions for the four source-built Java WebAssembly runtime artifacts redistributed in `browser_runner/assets/teavm/`.

---

## 1. Distributed Artifacts (Source-Built `0.13.0-dev-2`)

| File | Bytes | SHA-256 | Build Source |
| --- | ---: | --- | --- |
| `browser_runner/assets/teavm/compiler.wasm` | 4,126,432 | `4844D75FAFF618B15FA4FB39F36029ED3366D889519438F90ACF7133426B2576` | `teavm-javac` `b414fa1f` + patches + `openjdk/jdk21` `890adb64` + `org.teavm:*:0.13.0-dev-2` |
| `browser_runner/assets/teavm/compiler.wasm-runtime.js` | 11,636 | `6A555A7F5DB6C3AF3EA064AA7FD68490A61C20F0716E403C98D1E74EE4FC3E7A` | Bundled from `org.teavm:teavm-gradle-plugin:0.13.0-dev-2` (`copyWasmGCRuntime`) |
| `browser_runner/assets/teavm/compile-classlib-teavm.bin` | 198,967 | `D3157ED5E1EABB95377CD709046BBFC07A0499E1D0D0940DD089E4776DB43633` | Built by `StdlibConverter` from `teavm-classlib/jso/jso-apis:0.13.0-dev-2` + `classlibEmu` |
| `browser_runner/assets/teavm/runtime-classlib-teavm.bin` | 2,342,618 | `D7B2C8D948E86217F0DB84B1235792CBC9C866CB1B7970605E9A20382CC7B0D8` | Built by `ArchiveBuilder` from TeaVM `0.13.0-dev-2` + `jzlib:1.1.3` + subset of `cldr-json.zip` |

## 2. Verified Components & License Texts Incorporated

Inspected directly from `compiler.wasm.map`, resolved Gradle JARs, and downloaded upstream source archives:

1. **OpenJDK `jdk21` `javac` (`890adb6410dab4606a4f26a942aed02fb2f55387`, 148 refs in `compiler.wasm.map`)** — `GPL-2.0-only WITH Classpath-exception-2.0`. Retained `LICENSE`, `ASSEMBLY_EXCEPTION`, `ADDITIONAL_LICENSE_INFO` verified **byte-identical** between `jdk21` `890adb64` and retained copies in `browser_runner/assets/teavm/licenses/`.
2. **`konsoletyper/teavm-javac` (`b414fa1fa7601ac21c593893a0a3f45607061698`)** — Apache-2.0 headers on Java sources + enforced by Checkstyle `license-regexp.txt` + stated in later `README.md` (`2025-06-15T12:35:01Z`), **but repository root lacks a `LICENSE` file (`license: null` on GitHub API)**.
3. **TeaVM (`org.teavm:*:0.13.0-dev-2`)** — `Apache-2.0` (`teavm_LICENSE.txt`). Note: `compiler.wasm-runtime.js` is minified with no embedded license header.
4. **Relocated Mozilla Rhino (`org/teavm/rhino/javascript/*`, 83 refs in `compiler.wasm.map`)** — **`MPL-2.0`** (per `META-INF/LICENSE.txt`, `META-INF/NOTICE.txt`, `META-INF/NOTICE-tools.txt` extracted from `teavm-relocated-libs-rhino-0.13.0-dev-2.jar`, even though TeaVM's wrapper POM lists Apache-2.0!). **Now retained in `browser_runner/assets/teavm/licenses/`.**
5. **Relocated CarrotSearch HPPC (`org/teavm/hppc/*`, 25 refs in `compiler.wasm.map`)** — distributed inside `teavm-relocated-libs-hppc-0.13.0-dev-2.jar` (POM lists Apache-2.0; JAR contains no embedded `LICENSE` file).
6. **OW2 ASM (`9.8`, 10 refs in `compiler.wasm.map`)** — `BSD-3-Clause` (`asm_LICENSE.txt`).
7. **JZlib (`1.1.3`, 13 refs in `compiler.wasm.map`)** — `BSD-3-Clause` (`jzlib_LICENSE.txt`).
8. **Apache Commons IO (`2.18.0` / relocated build dep, `0` refs in `compiler.wasm.map`)** — `Apache-2.0` (`commons_io_LICENSE.txt`, `commons_io_NOTICE.txt`).
9. **Unicode CLDR subset (`en/**`, `supplemental/**` in `cldr-json.zip`, 24 `unicode` refs in `compiler.wasm.map`)** — bundled inside `teavm-classlib` and repacked into `runtime-classlib-teavm.bin`; **separate Unicode License text not bundled inside `teavm-classlib` JAR**.
10. **C++ runner caveat (`browser_runner/assets/clang/bin/memfs.wasm.gz`)** — upstream notice states `binji/memfs.c` lacks a per-file license header.

## 3. Corresponding-Source Package & Build Patches

- External corresponding-source archive prepared (NOT published, NO public URL invented):
  `teavm-javac-corresponding-source-b414fa1f-dev2.zip` + `SOURCE_PACKAGE_MANIFEST.json`
- Included build patches (also checked into `docs/licensing/teavm_patches/`):
  - `archivebuilder-posix-separators.patch`
  - `bump-teavm-dev2.patch`
- Build instructions: [TEAVM_BUILD_INSTRUCTIONS.md](TEAVM_BUILD_INSTRUCTIONS.md)

## 4. Proposed Distribution Model

- **Application server (`Flask`):** Does NOT serve `browser_runner/` (excluded via `.dockerignore`).
- **Separate static origin (Cloudflare Pages, currently undeployed):** Serves `browser_runner/assets/teavm/*` on demand to visitors who open Java coding practice.
- **Proposed corresponding-source delivery (requires approval & hosting):** Publish the exact corresponding-source archive (`teavm-javac-corresponding-source-b414fa1f-dev2.zip`) and SHA-256 checksum alongside the static runner release (or provide a legally reviewed GPLv2 §3 / MPL-2.0 §3.2 written offer/URL) before enabling public redistribution.

## 5. Questions Requiring Qualified Legal Determination

1. **GPLv2 + Classpath Exception (§3):** Does publishing the external corresponding-source archive alongside the static runner origin satisfy corresponding-source obligations for `compiler.wasm` (including the `0.13.0-dev-2` TeaVM sources, `openjdk/jdk21` `890adb64`, `teavm-javac` `b414fa1f`, and both build patches)?
2. **Mozilla Rhino (`MPL-2.0`):** Because `org/teavm/rhino/javascript/*` is statically compiled into `compiler.wasm`, do MPL-2.0 §3.2 source-availability and notice obligations apply beyond retaining `rhino_LICENSE.txt` and `rhino_NOTICE.txt`, and is combining MPL-2.0 Rhino with GPLv2+CE OpenJDK `javac` and Apache-2.0 TeaVM acceptable in this WebAssembly module?
3. **Relocated HPPC & `compiler.wasm-runtime.js`:** Are additional copyright/license texts required given `teavm-relocated-libs-hppc` carries no embedded `LICENSE` file and `compiler.wasm-runtime.js` is minified with no header?
4. **Unicode CLDR data (`cldr-json.zip`):** Does redistributing the `en/**` and `supplemental/**` subset inside `runtime-classlib-teavm.bin` require bundling the Unicode License v3 / Data Files notice explicitly?
5. **Missing top-level `LICENSE` in `konsoletyper/teavm-javac`:** Do the per-file Apache-2.0 headers, Checkstyle rule, and subsequent `README.md` Apache-2.0 declaration establish sufficient redistribution permission?
6. **Non-bit-for-bit WASM build (`2,994` differing bytes vs. `2025-06-15` upstream):** Since we will distribute *our own* source-built `compiler.wasm` (SHA-256 `4844D75F...`), confirm whether documenting the build process and publishing exact inputs satisfies obligations even if a third party sees minor non-deterministic byte offsets.
7. **`memfs.wasm.gz` caveat:** Confirm redistribution terms for `binji/memfs.c` before commercial distribution.
