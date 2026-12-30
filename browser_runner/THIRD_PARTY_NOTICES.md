# Third-Party Notices — AceInterview Browser Runner (`browser_runner/`)

This directory distributes self-hosted, browser-local execution runtimes for AceInterview AI.
Each runtime component keeps its **own** original license and attribution notice; no single
license label covers all bundled files.

**Important:** The Java compiler bundle (`assets/teavm/compiler.wasm`) incorporates OpenJDK
`javac` licensed under **GPLv2 with the Classpath Exception**, NOT Apache-2.0. See Section 4
for exact obligations and source-availability disclosures.

---

## 1. JavaScript Runtime

- **Component:** Native browser Web Worker (`workers/js-worker.js`)
- **Third-party runtime assets:** None (executes directly in the visitor's browser engine).
- **AceInterview runner code:** Project code (not Node.js). Original AceInterview AI code is licensed under the root **MIT License** (`../LICENSE`); see `../licenses/THIRD_PARTY_NOTICES.md` for full consolidated notices and license texts.

---

## 2. Python Runtime — Pyodide `0.29.5` (Python `3.13.2`)

- **Upstream repository:** https://github.com/pyodide/pyodide/releases/tag/0.29.5
- **Version:** `0.29.5` (Python `3.13.2` standard library, Emscripten `4.0.9`)
- **License:** Mozilla Public License Version 2.0 (**MPL-2.0**)
- **Complete license text retained at:** `assets/pyodide/LICENSE`
- **Verified linked native/runtime components inside `pyodide.asm.wasm` / `pyodide.asm.js`:** `pyodide/hiwire` (`6a1e6728`, MPL-2.0), CPython `3.13.2` (`PSF-2.0`), Emscripten `4.0.9` runtime JS (`MIT OR UIUC/NCSA`, plus `musl` MIT), `libffi` (`f08493d2`, MIT), Expat `2.6.4` (MIT), zlib `1.3.1` (zlib), `bzip2` (bzip2 License), `libmpdec` (BSD-2-Clause), HACL\* (`_sha2`/`_sha3`, MIT), and `mimalloc` `2.1.2` (MIT). See `../licenses/LICENSES/Python/` for verbatim texts. (`readline`, `gdbm`, `sqlite3`, `lzma`, `ssl`/OpenSSL, and the `379` lockfile wheels are NOT linked or distributed.)
- **Modification status:** Unmodified official release assets; zero files modified.
- **Asset inventory & SHA-256:**

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `assets/pyodide/pyodide.js` | 18,597 | `7F832A350240263D9946A9C3C877F7BCDAB6C37D6DC65F72CD3BE5905DCA62DD` |
| `assets/pyodide/pyodide.asm.js` | 1,074,322 | `356C42F69E1695397E9D8670BD3C2E678248CDE76E18BDAE1731E848537B47D7` |
| `assets/pyodide/pyodide.asm.wasm` | 8,647,684 | `54309A5A2CFD757B1F0FDBC9093C92503F7B341500110329D932487183912718` |
| `assets/pyodide/pyodide-lock.json` | 122,027 | `14D2C2DBA101277999E17135E653D8F15389AD1437F53EAE213BF0C3CDFF723D` |
| `assets/pyodide/python_stdlib.zip` | 2,424,003 | `831FD1E535084B972F87C6A35275DE3D236EFD5166F5E77CE89497710635E73C` |
| `assets/pyodide/LICENSE` | 16,725 | `1F256ECAD192880510E84AD60474EAB7589218784B9A50BC7CEEE34C2B91F1D5` |

---

## 3. C++ Runtime — `@live-codes/clang-wasm` `0.3.0` (LLVM/Clang `22.1.8`)

- **Upstream npm package:** `@live-codes/clang-wasm` `0.3.0`
- **LLVM / Clang revision:** `llvmorg-22.1.8` (`ca7933e47d3a3451d81e72ac174dcb5aa28b59d1`), WASI SDK `33.0`
- **Package wrapper license:** **MIT** (`assets/clang/LICENSE`)
- **Complete upstream third-party notice retained at:** `assets/clang/THIRD-PARTY-NOTICES.md`
- **Asset licenses (all permissive, zero copyleft):**
  - `assets/clang/bin/clang.wasm.gz` — **Apache-2.0 WITH LLVM-exception**
  - `assets/clang/bin/lld.wasm.gz` — **Apache-2.0 WITH LLVM-exception**
  - `assets/clang/bin/memfs.wasm.gz` — **Apache-2.0 WITH LLVM-exception** + `stb_sprintf.h` (Unlicense / MIT). **Modification notice (Apache-2.0 §4(b)):** rebuilt and modified upstream from `binji/memfs.c` (`MAX_NODES` 1024 → 4096, WASI API renames, `abort()` → `__builtin_trap()`); see full notice in `assets/clang/THIRD-PARTY-NOTICES.md`.
  - `assets/clang/bin/sysroot.tar.gz` — libc++ (`llvmorg-22.1.0`) & wasi-libc (WASI SDK 33.0): **Apache-2.0 WITH LLVM-exception, Apache-2.0, MIT, BSD-2-Clause, BSD-3-Clause, CC0-1.0**. Includes Sandia/Kokkos v4.0 (`9` headers, `NTESS`, Apache-2.0 WITH LLVM-exception), Unicode `1991-2022` (`4` `__format/*_table.h` headers), and UC Regents / NetBSD `fts` (`fts.h` + `fts.c.obj`, BSD-3-Clause). Verbatim texts collected in `../licenses/LICENSES/LLVM/` and `../licenses/LICENSES/Unicode/`.
  - `assets/clang-js/clang-wasm-toolchain.global.js` — bundles `@wasm-idle/llvm-core` (**MIT AND Apache-2.0 WITH LLVM-exception**), `@bjorn3/browser_wasi_shim` (**MIT OR Apache-2.0**), `fflate` (**MIT**). Banner notices retained inside the file.
  - Note: `objective-c/libobjc.a` and `objective-c/headers.json` are intentionally omitted because AceInterview compiles C++ only.
- **Asset inventory & SHA-256 (verified against `assets/clang/asset-receipts.json`):**

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `assets/clang/bin/clang.wasm.gz` | 15,721,977 | `B1174438D9A67B7FF11E623541B9A0572C024A9E798084B9B021DD9DA2DA0874` |
| `assets/clang/bin/lld.wasm.gz` | 7,837,837 | `F842A9B5DF3C6D326F0260BFD313C11C2E22BC8B8AE0387DEEDE9A4AF55779CD` |
| `assets/clang/bin/memfs.wasm.gz` | 38,702 | `CBCA9E27CEAFBCA840603A39FC71E4F83BFB085237C8EAB84FD0401AC76806C7` |
| `assets/clang/bin/sysroot.tar.gz` | 5,401,380 | `195E8083BACE1BAF86014F134A210DB354CD77825988EAAC7D262161CF496C4F` |
| `assets/clang/runtime-manifest.v1.json` | 876 | `1420808D0391FF2D8A2FDF2A9F6BBCE8F728E06B1ED1651029ED80B226101444` |
| `assets/clang/asset-receipts.json` | 943 | `1F2DBFB27DCE8482D33137758D0D6FB2D7C6AC97AFFE227104935AEB2D329900` |
| `assets/clang-js/clang-wasm-toolchain.global.js` | 297,894 | `DFC2459E4E99D2B3E57485C68A129B4EBB1E7E24C0F8D15A070E114A029831F5` |
| `assets/clang/LICENSE` | 1,505 | `CCCF6B6FDB3DC9D59BE406AD89F05B44AA54A233F75EBC302AEE6F6563F2F617` |
| `assets/clang/THIRD-PARTY-NOTICES.md` | 6,443 | `3FCB0BB5521ED2A4E769794A2C27413B62F3F7A2DECB11E395A7E484EADB6AE2` |

*Note on `memfs.wasm.gz`:* Per upstream `assets/clang/THIRD-PARTY-NOTICES.md`, `binji/memfs.c` carries no per-file license header of its own (containing repositories are Apache-2.0 and Apache-2.0 WITH LLVM-exception). Per Apache-2.0 §4(b), notice of modification is required (no date mandated). Retain this caveat while awaiting upstream author confirmation (draft maintained outside the public repository).

---

## 4. Java Runtime — Source-Built TeaVM-Javac (`b414fa1f` + `0.13.0-dev-2` + `openjdk/jdk21`) + `AceCompat`

**Separate licenses apply to each component below. Do NOT describe the Java bundle as solely Apache-2.0.**

> **Reproducible Source-Build Update:** The four Java WebAssembly runtime files in `assets/teavm/` are now **source-built** from unmodified `konsoletyper/teavm-javac` commit `b414fa1fa7601ac21c593893a0a3f45607061698` plus two tracked build patches (`docs/licensing/teavm_patches/`), `openjdk/jdk21` commit `890adb6410dab4606a4f26a942aed02fb2f55387`, and `org.teavm:*:0.13.0-dev-2` (compiled with Eclipse Temurin JDK `21.0.13.1+2` / Gradle `8.14`). See `docs/licensing/TEAVM_BUILD_INSTRUCTIONS.md` and `docs/licensing/TEAVM_LEGAL_REVIEW_PACKAGE.md`. Earlier historical `teavm.org/playground/` `2025-06-15` binaries are replaced (`compiler.wasm` matches `4,126,432` B / all 12 WASM sections identically, `2,994` differing bytes — classified honestly as *functionally equivalent, not bit-for-bit identical*).

| Component | Source / Version | License | Retained License Text |
| --- | --- | --- | --- |
| `teavm-javac` wrapper & build tooling | `konsoletyper/teavm-javac` (`b414fa1fa7601ac21c593893a0a3f45607061698`, `2025-06-15`) + `archivebuilder-posix-separators.patch` + `bump-teavm-dev2.patch` | **Apache-2.0** (per Java headers, Checkstyle rule, and `README.md`; GitHub API reports `license: null` — no top-level `LICENSE` file) | `assets/teavm/licenses/teavm_LICENSE.txt` |
| TeaVM (`org.teavm:*`) | `0.13.0-dev-2` (`https://teavm.org/maven/repository`, upstream `https://github.com/konsoletyper/teavm`) | **Apache-2.0** | `assets/teavm/licenses/teavm_LICENSE.txt` |
| OpenJDK `jdk21` `javac` & compiler APIs compiled into `compiler.wasm` | `openjdk/jdk21` (`890adb6410dab4606a4f26a942aed02fb2f55387`, `2023-08-09`; `171` entries in `compiler.wasm.map`: `148` `com/sun/tools/javac`, `10` `com/sun/source`, `9` `javax/lang/model`, `4` `javax/tools`) | **GPLv2 with the Classpath Exception** (`GPL-2.0-only WITH Classpath-exception-2.0`) | `assets/teavm/licenses/openjdk_jdk25u_LICENSE.txt`, `openjdk_jdk25u_ASSEMBLY_EXCEPTION.txt`, `openjdk_jdk25u_ADDITIONAL_LICENSE_INFO.txt` *(filenames retained for compatibility; verified byte-identical to `openjdk/jdk21@890adb64`)* |
| TeaVM runtime JavaScript (`compiler.wasm-runtime.js`) | `teavm-core-0.13.0-dev-2.jar::org/teavm/backend/wasm/wasm-gc-module-runtime.min.js` (`Copyright 2024 Alexey Andreev.`) | **Apache-2.0** | `assets/teavm/licenses/teavm_LICENSE.txt` |
| Relocated **Mozilla Rhino** (`org/teavm/rhino/*`) | `org.mozilla:rhino:1.7.15` via `org.teavm:teavm-relocated-libs-rhino:0.13.0-dev-2` (`83` refs in `compiler.wasm.map`; Maven Central SHA-1 `087c3edbf53920fdd85ba85a6fd68454ac334641`; `0` Exhibit B opt-outs) | **MPL-2.0** (per embedded JAR `META-INF/LICENSE.txt` & `NOTICE.txt`, despite wrapper POM listing Apache-2.0) | `assets/teavm/licenses/rhino_LICENSE.txt`, `rhino_NOTICE.txt`, `rhino_NOTICE-tools.txt` |
| Relocated **CarrotSearch HPPC** (`org/teavm/hppc/*`) | `com.carrotsearch:hppc:0.10.0` via `org.teavm:teavm-relocated-libs-hppc:0.13.0-dev-2` (`25` refs in `compiler.wasm.map`) | **Apache-2.0** (per wrapper POM; JAR omits embedded `LICENSE` file) | `assets/teavm/licenses/teavm_LICENSE.txt` & `../licenses/LICENSES/TeaVM/HPPC-0.10.0-LICENSE.txt` |
| **Apache Harmony**-derived classlib | `100` `.java` files in `teavm-classlib:0.13.0-dev-2` (`206` classes in both `.bin`, `94` in `compiler.wasm.map`) | **Apache-2.0** | `../licenses/LICENSES/TeaVM/Apache-Harmony-ATTRIBUTION.txt` |
| **ThreeTen-Backport** (`org/threeten/bp/*`) | `81` `.java` files in `teavm-classlib:0.13.0-dev-2` (`163` classes in `runtime-classlib-teavm.bin`) | **BSD-3-Clause** (`Copyright (c) 2007-present, Stephen Colebourne & Michael Nascimento Santos`) | `../licenses/LICENSES/TeaVM/ThreeTen-Backport-BSD-3-Clause.txt` |
| **Joda-Time**-derived timezone code (`org/teavm/classlib/impl/tz/*`) | `5` `.java` files (`4` in `compiler.wasm.map` & `runtime-classlib-teavm.bin`; separate from build-time `joda-time:2.12.2` JAR) | **Apache-2.0** (`Copyright 2001-2014 Stephen Colebourne`) | `../licenses/LICENSES/TeaVM/Joda-Time-2.12.2-NOTICE.txt` |
| Apache Commons IO (build dep) | `org.teavm:teavm-relocated-libs-commons-io:0.13.0-dev-2` / `commons-io:2.18.0` (`0` refs in `compiler.wasm.map`) | **Apache-2.0** | `assets/teavm/licenses/commons_io_LICENSE.txt`, `commons_io_NOTICE.txt` |
| OW2 ASM (`org.ow2.asm:asm`) | `9.8` (`https://gitlab.ow2.org/asm/asm`; 10 refs in `compiler.wasm.map`) | **BSD-3-Clause** | `assets/teavm/licenses/asm_LICENSE.txt` |
| JZlib (`com.jcraft:jzlib`) | `1.1.3` (`https://github.com/ymnk/jzlib`; `13` refs in `compiler.wasm.map`, `26` `.class` in `runtime-classlib-teavm.bin`) | **BSD-3-Clause** | `assets/teavm/licenses/jzlib_LICENSE.txt` |
| **Unicode CLDR `37` / Unicode `13.0.0`** & regex tables | Subset (`en/**`, `supplemental/**`, `21` files) of `cldr-json.zip` + `UnicodeData.txt` + `8` regex `.java` files (`27` `unicode` + `7` `cldr` refs in `compiler.wasm.map`) | **Unicode Data Files License** (`1991-2005` regex notice; `CLDR 37` agreement) | `../licenses/LICENSES/Unicode/Unicode-CLDR-37-Data-Files-LICENSE.txt`, `Unicode-1991-2005-TeaVM-Regex-NOTICE.txt` |
| `AceCompat` (`compat/ace_java_compat.js`) | Clean-room AceInterview implementation (zero third-party code copied) | **Apache-2.0** | `SPDX-License-Identifier: Apache-2.0` header in file |

### OpenJDK GPLv2+CE & Mozilla Rhino MPL-2.0 Redistribution Notes

1. **Corresponding-source archives prepared externally (UNPUBLISHED):**
   - Latest **`r2` archive** (includes `rhino-1.7.15-sources.jar`, `hppc-0.10.0-sources.jar`, unminified `wasm-gc-module-runtime.js`, and collected Unicode/ThreeTen/Harmony/Joda/HPPC notices): `teavm-javac-corresponding-source-b414fa1f-dev2-r2.zip` (`171,228,375` bytes, SHA-256 `16B7ACFDA1563F81A5D8CB4F6A7DC612E062825CE246A2BEA645E4B4991168A3`).
   - Preserved prior **`r1` archive**: `teavm-javac-corresponding-source-b414fa1f-dev2.zip` (`170,034,043` bytes, SHA-256 `C2383E8DD6A55BABBB656935E6E3491A5309D14E3EEABF830BF3EA37CDD51BE1`).
   - **Do NOT treat a local unpublished archive as satisfying public redistribution obligations.** Before public deployment of `browser_runner/`, publish the corresponding-source package as a GitHub Release alongside the static runner.
2. **Release gate status — PENDING QUALIFIED LEGAL REVIEW:** This document is a technical attribution inventory, NOT a legal opinion. Note `assets/teavm/compiler.wasm-runtime.js` is minified with no embedded header, `konsoletyper/teavm-javac` lacks a top-level `LICENSE`, relocated `rhino` is `MPL-2.0`, relocated `hppc` lacks an embedded JAR license, and `cldr-json.zip` lacks an embedded Unicode license file. See `docs/licensing/TEAVM_LEGAL_REVIEW_PACKAGE.md`.

- **Asset, license/notice, and compat inventory & SHA-256:**

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `assets/teavm/compile-classlib-teavm.bin` | 198,967 | `D3157ED5E1EABB95377CD709046BBFC07A0499E1D0D0940DD089E4776DB43633` |
| `assets/teavm/compiler.wasm` | 4,126,432 | `4844D75FAFF618B15FA4FB39F36029ED3366D889519438F90ACF7133426B2576` |
| `assets/teavm/compiler.wasm-runtime.js` | 11,636 | `6A555A7F5DB6C3AF3EA064AA7FD68490A61C20F0716E403C98D1E74EE4FC3E7A` |
| `assets/teavm/licenses/asm_LICENSE.txt` | 1,598 | `293B6AF371EEE28B0FF16F0334EA19E20A3D5522143FAA4B95B346855507879A` |
| `assets/teavm/licenses/commons_io_LICENSE.txt` | 11,359 | `8C6DB340475136DF3C1201D458FA5755698EACE76E510471ECC9D857D6083DAC` |
| `assets/teavm/licenses/commons_io_NOTICE.txt` | 172 | `67C72E54966F6545BD78B068B6F8AB1CABB5DD040D8A299E5CE00401EBDD030C` |
| `assets/teavm/licenses/jzlib_LICENSE.txt` | 1,639 | `9AA93E9BC58AE423A9E6476F608EE8F46063F5679E3BAC0BC55F2F4B10D243EE` |
| `assets/teavm/licenses/openjdk_jdk25u_ADDITIONAL_LICENSE_INFO.txt` | 2,114 | `A69BCE275BA7A3570AF6579CB0F55682CD75FEDFCD49E0E8E9022270C447C916` |
| `assets/teavm/licenses/openjdk_jdk25u_ASSEMBLY_EXCEPTION.txt` | 1,514 | `75292F03BF23D3DB7C985AECC191029B93883200721ED23ED34A2E601463DF33` |
| `assets/teavm/licenses/openjdk_jdk25u_LICENSE.txt` | 19,274 | `4B9ABEBC4338048A7C2DC184E9F800DEB349366BDF28EB23C2677A77B4C87726` |
| `assets/teavm/licenses/rhino_LICENSE.txt` | 16,780 | `ADA0787F27B581E024972A18B51DB92C8E8508D0F05017D104A1C70A61B59951` |
| `assets/teavm/licenses/rhino_NOTICE-tools.txt` | 1,825 | `9246F7F820E791B7328D46BA341BB5A2BB08C3E2E1B9D36803AB0C3899E0462F` |
| `assets/teavm/licenses/rhino_NOTICE.txt` | 1,863 | `DD4BAA87ECB0F65AA0DF9240A8D61B45DC68B232E39A93024FA3D8CC119617C9` |
| `assets/teavm/licenses/teavm_LICENSE.txt` | 11,358 | `CFC7749B96F63BD31C3C42B5C471BF756814053E847C10F3EB003417BC523D30` |
| `assets/teavm/runtime-classlib-teavm.bin` | 2,342,618 | `D7B2C8D948E86217F0DB84B1235792CBC9C866CB1B7970605E9A20382CC7B0D8` |
| `compat/ace_java_compat.js` | 24,817 | `EFBC4DB5678439E911A742A27AC151545EA8DA6ABE0B295A9CD729A448899A0F` |

---

## 5. Verification & Machine-Readable Manifest

- Machine-readable v2.0 manifest: `browser_runner/artifact_manifest.json` (tracks six explicit independent status fields per file; no overloaded `verified` boolean).
- Automated verifier: `python tools/verify_third_party_manifest.py`
- Strict release-gate check: `python tools/verify_third_party_manifest.py --strict-provenance` (exits non-zero until corresponding-source publication and qualified legal review are completed).

*(No CheerpJ or GyanPark code or assets are included anywhere in this repository.)*
