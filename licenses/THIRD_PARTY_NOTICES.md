# Third-Party Notices — AceInterview AI

**Original Project Code:** [MIT License](./LICENSES/MIT.txt) — Copyright (c) 2026 Aman Singh.  
The MIT License applies **only** to original AceInterview AI project code (Flask application, templates, styles, scripts, problem bank, and runner orchestration). Third-party libraries and self-hosted browser compiler/runtime components distributed under `browser_runner/` **retain their own original copyright notices and license terms**. Anyone redistributing those components must comply with their applicable licenses.

> **Status note:** This notice inventory documents collected license texts, pinned source versions, and verified build evidence for an MIT-licensed portfolio release. **It is not a formal legal opinion and does not certify legal completeness where open questions remain** (see Section 6).

---

## 1. JavaScript Runtime

- **Component:** Native browser Web Worker (`browser_runner/workers/js-worker.js`)
- **Third-party runtime assets:** None (executes inside the visitor's browser engine; not Node.js).

---

## 2. Java Runtime — TeaVM-Javac (`b414fa1f` + `0.13.0-dev-2` + `openjdk/jdk21@890adb64`) + `AceCompat`

**Important:** The Java compiler bundle (`browser_runner/assets/teavm/compiler.wasm`) incorporates OpenJDK `javac` licensed under **`GPL-2.0-only WITH Classpath-exception-2.0`** and relocated Mozilla Rhino `1.7.15` licensed under **`MPL-2.0`**, alongside permissive Apache-2.0, BSD-3-Clause, and Unicode components.

| Component | Exact Pinned Version / Source | License | Retained Notice / License File | Binary / Map Evidence |
| --- | --- | --- | --- | --- |
| **OpenJDK `jdk21` `javac` / compiler APIs** | `https://github.com/openjdk/jdk21` commit `890adb6410dab4606a4f26a942aed02fb2f55387` (`2023-08-09`) | **`GPL-2.0-only WITH Classpath-exception-2.0`** (+ Assembly Exception) | [`GPL-2.0.txt`](./LICENSES/GPL-2.0.txt), [`OpenJDK-jdk21-ASSEMBLY_EXCEPTION.txt`](./LICENSES/TeaVM/OpenJDK-jdk21-ASSEMBLY_EXCEPTION.txt), [`OpenJDK-jdk21-ADDITIONAL_LICENSE_INFO.txt`](./LICENSES/TeaVM/OpenJDK-jdk21-ADDITIONAL_LICENSE_INFO.txt) | `171` OpenJDK-origin entries in `compiler.wasm.map`: `148` `com/sun/tools/javac`, `10` `com/sun/source`, `9` `javax/lang/model`, `4` `javax/tools`. (`168/168` `.java` + `19/19` `jdk.compiler` `.properties` verified `GPL-2.0-only` + Classpath Exception; 3 `.java` generated at build time from `.properties`.) |
| **TeaVM** (`org.teavm:*`) | `0.13.0-dev-2` (`https://github.com/konsoletyper/teavm/tree/0.13.0`, Maven `https://teavm.org/maven/repository`) | **Apache-2.0** | [`Apache-2.0.txt`](./LICENSES/Apache-2.0.txt), [`TeaVM-0.13.0-README-License-Excerpt.txt`](./LICENSES/TeaVM/TeaVM-0.13.0-README-License-Excerpt.txt) | `compiler.wasm`, `compile-classlib-teavm.bin`, `runtime-classlib-teavm.bin`. |
| **TeaVM runtime JavaScript** (`compiler.wasm-runtime.js`) | `teavm-core-0.13.0-dev-2.jar::org/teavm/backend/wasm/wasm-gc-module-runtime.min.js` (`11,636` B; unminified `28,609` B header: `Copyright 2024 Alexey Andreev.`) | **Apache-2.0** | [`Apache-2.0.txt`](./LICENSES/Apache-2.0.txt) | Minified copy strips the copyright header; attribution retained here. (`teavm-gradle-plugin` only copies this file from `teavm-core`.) |
| **`teavm-javac` build wrapper** | `https://github.com/konsoletyper/teavm-javac` commit `b414fa1fa7601ac21c593893a0a3f45607061698` + 2 patches (`docs/licensing/teavm_patches/`) | **Apache-2.0** *(per-file headers on 53 files + Checkstyle rule; no root `LICENSE` file at this commit — see Section 6)* | [`Apache-2.0.txt`](./LICENSES/Apache-2.0.txt) | Build orchestration, `StdlibConverter`, `ArchiveBuilder`. (`4` `build.gradle` files + unused `ui/src/main/webapp/worker.js` lack headers.) |
| **Mozilla Rhino** (relocated as `org/teavm/rhino/*`) | `org.mozilla:rhino:1.7.15` (via `org.teavm:teavm-relocated-libs-rhino:0.13.0-dev-2`; Maven Central SHA-1 `087c3edbf53920fdd85ba85a6fd68454ac334641`) | **MPL-2.0** *(wrapper POM inaccurately declares Apache-2.0)*; notices include V8 & Sun BSD-3-Clause terms | [`MPL-2.0.txt`](./LICENSES/MPL-2.0.txt), [`Rhino-1.7.15-LICENSE.txt`](./LICENSES/TeaVM/Rhino-1.7.15-LICENSE.txt), [`Rhino-1.7.15-NOTICE.txt`](./LICENSES/TeaVM/Rhino-1.7.15-NOTICE.txt), [`Rhino-1.7.15-NOTICE-tools.txt`](./LICENSES/TeaVM/Rhino-1.7.15-NOTICE-tools.txt) | `83` refs in `compiler.wasm.map`. `rhino-1.7.15-sources.jar` audit: `314` MPL-2.0 headers, **`0` Exhibit B opt-outs**, `15` headerless files, `5` `v8dtoa` & `4` `treetable` files (neither package appears in `compiler.wasm.map`). |
| **CarrotSearch HPPC** (relocated as `org/teavm/hppc/*`) | `com.carrotsearch:hppc:0.10.0` (via `org.teavm:teavm-relocated-libs-hppc:0.13.0-dev-2`; Maven Central SHA-1 `5c7d182e62e2aceb5c1c3831b87dc71d3dc239ba`) | **Apache-2.0** *(relocated JAR omits `META-INF/LICENSE`)* | [`HPPC-0.10.0-LICENSE.txt`](./LICENSES/TeaVM/HPPC-0.10.0-LICENSE.txt) | `25` refs in `compiler.wasm.map`. |
| **OW2 ASM** (`org.ow2.asm:asm`) | `9.8` (`https://gitlab.ow2.org/asm/asm`) | **BSD-3-Clause** (`Copyright (c) 2000-2011 INRIA, France Telecom`) | [`ASM-9.8-LICENSE.txt`](./LICENSES/TeaVM/ASM-9.8-LICENSE.txt) | `10` refs in `compiler.wasm.map`. |
| **JZlib** (`com.jcraft:jzlib`) | `1.1.3` (`https://github.com/ymnk/jzlib`) | **BSD-3-Clause** (`Copyright (c) 2000-2011 ymnk, JCraft,Inc.`) | [`JZlib-1.1.3-LICENSE.txt`](./LICENSES/TeaVM/JZlib-1.1.3-LICENSE.txt) | `13` refs in `compiler.wasm.map`; `26` `.class` entries in `runtime-classlib-teavm.bin`; `4` Apache-2.0 wrapper classes (`TAdler32`, `TCRC32`, `TDeflater`, `TInflater`). |
| **Apache Harmony-derived classlib** | Derived sources in `teavm-classlib:0.13.0-dev-2` (per TeaVM `0.13.0` `README.md`) | **Apache-2.0** (ASF contributor header) | [`Apache-Harmony-ATTRIBUTION.txt`](./LICENSES/TeaVM/Apache-Harmony-ATTRIBUTION.txt), [`Apache-2.0.txt`](./LICENSES/Apache-2.0.txt) | `100` `.java` files (`2` `java/io`, `7` `java/util`, `1` `java/util/concurrent`, `90` `java/util/regex`); `206` classes in both `.bin` archives; `94` in `compiler.wasm.map`. |
| **ThreeTen-Backport** (`org/threeten/bp/*`) | Derived sources in `teavm-classlib:0.13.0-dev-2` | **BSD-3-Clause** (`Copyright (c) 2007-present, Stephen Colebourne & Michael Nascimento Santos`; dual Apache-2.0 header on TeaVM edits) | [`ThreeTen-Backport-BSD-3-Clause.txt`](./LICENSES/TeaVM/ThreeTen-Backport-BSD-3-Clause.txt), [`BSD-3-Clause.txt`](./LICENSES/BSD-3-Clause.txt) | `81` `.java` files; `163` classes in `runtime-classlib-teavm.bin`. |
| **Joda-Time-derived timezone code** (`org/teavm/classlib/impl/tz/*`) | Derived sources in `teavm-classlib:0.13.0-dev-2` *(separate from cached `joda-time:2.12.2` build-time JAR)* | **Apache-2.0** (`Copyright 2001-2014 Stephen Colebourne`) | [`Joda-Time-2.12.2-NOTICE.txt`](./LICENSES/TeaVM/Joda-Time-2.12.2-NOTICE.txt), [`Apache-2.0.txt`](./LICENSES/Apache-2.0.txt) | `5` `.java` files (`4` in `compiler.wasm.map` & `runtime-classlib-teavm.bin`; `ZoneInfoCompiler.java` build-time only). |
| **Unicode CLDR `37` / Unicode `13.0.0` & regex tables** | Subset (`en/**`, `supplemental/**`, `21` files) of `cldr-json.zip` + `UnicodeData.txt` + `8` regex `.java` files in `teavm-classlib:0.13.0-dev-2` | **Unicode Data Files License** (`1991-2005` regex notice; `CLDR 37` Data Files Agreement; `Unicode-3.0` reference) | [`Unicode-CLDR-37-Data-Files-LICENSE.txt`](./LICENSES/Unicode/Unicode-CLDR-37-Data-Files-LICENSE.txt), [`Unicode-1991-2005-TeaVM-Regex-NOTICE.txt`](./LICENSES/Unicode/Unicode-1991-2005-TeaVM-Regex-NOTICE.txt), [`Unicode-License-v3-Reference.txt`](./LICENSES/Unicode/Unicode-License-v3-Reference.txt) | `runtime-classlib-teavm.bin` (`cldr-json.zip`, `UnicodeData.txt`, `7` `CLDR*.class`); `27` `unicode` + `7` `cldr` refs in `compiler.wasm.map`. |
| **Apache Commons IO** *(build-time only)* | `commons-io:2.18.0` (`teavm-classlib` POM dep) | **Apache-2.0** | [`Commons-IO-2.18.0-NOTICE.txt`](./LICENSES/TeaVM/Commons-IO-2.18.0-NOTICE.txt) | `0` traced entries in `compiler.wasm.map` or `.bin` archives (retained for completeness). |
| **Other TeaVM classlib resources / contributors** | `iso3166.csv` (`26,597` B), `iso4217.bin` (`1,900` B), `tz/cache` (`79,748` B, IANA tzdb rules), `8` runtime `.js` files (`Copyright 2023 Alexey Andreev`), contributors (`ihromant`, `Jonathan Coates`, `konsoletyper`, `Ulugbek Abdullaev`, `Joerg Hohwiller`, `Bernd Busse`, `Steve Hannah`, `JFronny` — all Apache-2.0) | **Apache-2.0** (code) / Data files *(original upstream provenance of `iso3166.csv` & `iso4217.bin` not separately stated inside `teavm-classlib` JAR)* | [`Apache-2.0.txt`](./LICENSES/Apache-2.0.txt) | Present in `runtime-classlib-teavm.bin` (`15` non-`.class` entries total). |
| **`AceCompat`** (`browser_runner/compat/ace_java_compat.js`) | Clean-room AceInterview implementation | **Apache-2.0** | `SPDX-License-Identifier: Apache-2.0` header in file | Pure Java source adapter passed as input to `compiler.wasm`. |

### Corresponding-Source Archive (Prepared Locally — Pending Public GitHub Release)

- **Archive:** `teavm-javac-corresponding-source-b414fa1f-dev2-r2.zip` (`171,228,375` B, `42` entries, `testzip()` = `None`, `0` manifest hash mismatches)
- **SHA-256:** `16B7ACFDA1563F81A5D8CB4F6A7DC612E062825CE246A2BEA645E4B4991168A3`
- **Previous preserved archive (`r1`, untouched):** `teavm-javac-corresponding-source-b414fa1f-dev2.zip` (`170,034,043` B, SHA-256 `C2383E8DD6A55BABBB656935E6E3491A5309D14E3EEABF830BF3EA37CDD51BE1`)
- **Includes:** `jdk-890adb6410dab4606a4f26a942aed02fb2f55387.zip`, `teavm-javac-b414fa1f.zip`, both build patches, `rhino-1.7.15-sources.jar` (Class A mandatory), `hppc-0.10.0-sources.jar` (Class B optional), unminified `wasm-gc-module-runtime.js` (Class B optional), all `10` `teavm-0.13.0-dev-2` source JARs, `asm-9.8` / `jzlib-1.1.3` source JARs, license/notice files, `SHA256SUMS.txt`, and `SOURCE_PACKAGE_MANIFEST.json`.
- **Important:** ZIP integrity does **not** certify legal completeness; archive is prepared in release staging and **not yet published** in a live GitHub Release.

---

## 3. Python Runtime — Pyodide `0.29.5` (CPython `3.13.2`, Emscripten `4.0.9`)

Verified directly from `python_stdlib.zip::_sysconfigdata__emscripten_wasm32-emscripten.py`, `pyodide/pyodide@0.29.5/cpython/Makefile`, and `pyodide.asm.wasm` exports (`9,708`) / imports (`543`). **External wheels in `pyodide-lock.json` (`379` entries, `0` `.whl` files bundled), `readline`, `gdbm`, `sqlite3`, `lzma`, and `ssl`/OpenSSL are NOT linked or distributed in `pyodide.asm.wasm`.**

| Component | Exact Pinned Version / Revision | License | Retained License / Notice File | Linkage Evidence |
| --- | --- | --- | --- | --- |
| **Pyodide** (unmodified official release) | `0.29.5` — [source release](https://github.com/pyodide/pyodide/releases/tag/0.29.5) | **MPL-2.0** | [`Pyodide-0.29.5-LICENSE.txt`](./LICENSES/Python/Pyodide-0.29.5-LICENSE.txt) | `pyodide.js`, `pyodide.asm.js`, `pyodide.asm.wasm`, `pyodide-lock.json`, `python_stdlib.zip`. |
| **`pyodide/hiwire`** | commit `6a1e67280a15d929ebeceee54a6358c9c8d5f697` | **MPL-2.0** | [`hiwire-6a1e6728-LICENSE.txt`](./LICENSES/Python/hiwire-6a1e6728-LICENSE.txt) | Linked via `cpython/Makefile` (`libhiwire.a`). |
| **CPython** | `3.13.2` — [source](https://github.com/python/cpython/tree/v3.13.2) | **PSF-2.0** | [`CPython-3.13.2-LICENSE.txt`](./LICENSES/Python/CPython-3.13.2-LICENSE.txt) | `python_stdlib.zip` (`579` entries) & `pyodide.asm.wasm`. |
| **Emscripten runtime libraries** *(build toolchain itself is not distributed)* | `4.0.9` — [source](https://github.com/emscripten-core/emscripten/tree/4.0.9) | **MIT OR UIUC/NCSA** *(plus `musl` MIT)* | [`Emscripten-4.0.9-LICENSE.txt`](./LICENSES/Python/Emscripten-4.0.9-LICENSE.txt) | `PY_CORE_LDFLAGS`: `-lidbfs.js -lnodefs.js -lproxyfs.js -lworkerfs.js` in `pyodide.asm.js`. |
| **`libffi`** | commit `f08493d249d2067c8b3207ba46693dd858f95db3` | **MIT** (`Copyright (c) 1996-2022 Anthony Green, Red Hat, Inc and others.`) | [`libffi-f08493d2-LICENSE.txt`](./LICENSES/Python/libffi-f08493d2-LICENSE.txt) | `PyInit__ctypes`, `32` `ffi_*` exports, `4` `env.ffi_*_js` imports. |
| **Expat** | `2.6.4` | **MIT / Expat** (`Copyright (c) 1998-2000 Thai Open Source Software Center Ltd and Clark Cooper; 2001-2022 Expat maintainers`) | [`expat-2.6.4-COPYING.txt`](./LICENSES/Python/expat-2.6.4-COPYING.txt) | `PyInit_pyexpat`, `PyInit__elementtree`, banner `expat_2.6.4`. |
| **zlib** | `1.3.1` | **zlib License** (`(C) 1995-2022 Jean-loup Gailly and Mark Adler` in `LICENSE`; `1995-2024` in runtime banner) | [`zlib-1.3.1-LICENSE.txt`](./LICENSES/Python/zlib-1.3.1-LICENSE.txt) | `PyInit_zlib`, `deflate 1.3.1` / `inflate 1.3.1`. |
| **bzip2 (`libbzip2`)** | Emscripten `-sUSE_BZIP2=1` port *(license text from `bzip2-1.0.8`)* | **bzip2 License** (`Copyright (C) 1996-2019 Julian R Seward`) | [`bzip2-1.0.8-LICENSE.txt`](./LICENSES/Python/bzip2-1.0.8-LICENSE.txt) | `PyInit__bz2`, `36` `BZ2_*` exports. |
| **`libmpdec` (`mpdecimal`)** | Bundled in CPython `3.13.2` (`Modules/_decimal/libmpdec/`) | **BSD-2-Clause** (`Copyright (c) 2008-2020 Stefan Krah`) | [`libmpdec-BSD-2-Clause.txt`](./LICENSES/Python/libmpdec-BSD-2-Clause.txt) | `PyInit__decimal`, `libmpdec/mpdecimal.c`, `mpd_qquantize`. |
| **HACL\*** (`_sha2`, `_sha3`) | Bundled in CPython `3.13.2` (`Modules/_hacl/`) | **MIT** (`Copyright (c) 2016-2022 INRIA, CMU and Microsoft Corporation; 2022-2023 HACL* Contributors`) | [`HACL-Star-MIT-NOTICE.txt`](./LICENSES/Python/HACL-Star-MIT-NOTICE.txt) | `libHacl_Hash_SHA2.a` in `MODLIBS`, `./Modules/_hacl/Hacl_Hash_SHA3.c`, `PyInit__sha2`/`_sha3`. |
| **`mimalloc`** | `v2.1.2` (`MI_MALLOC_VERSION 212` in CPython `3.13.2`) | **MIT** (`Copyright (c) 2018-2021 Microsoft Corporation, Daan Leijen` in `v2.1.2` `LICENSE`; `2018-2023` in CPython header) | [`mimalloc-2.1.2-LICENSE.txt`](./LICENSES/Python/mimalloc-2.1.2-LICENSE.txt) | `7` `mimalloc` diagnostic strings in `pyodide.asm.wasm`. |

---

## 4. C/C++ Runtime — `@live-codes/clang-wasm@0.3.0` (LLVM/Clang `22.1.8`, WASI SDK `33.0`)

Verified from `browser_runner/assets/clang/`, `sysroot.tar.gz` (`1,418` entries, `1,343` files, `1,336` text files scanned — **`0` copyleft keyword hits**, `1,121` `SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception`), and isolated lab `node_modules`. GNUstep Base (`LGPL-2.1`), `libffi`, `vasm`, and `objective-c/` are **not distributed** here.

| Component | Exact Pinned Version | License | Retained License / Notice File |
| --- | --- | --- | --- |
| **`@live-codes/clang-wasm`** wrapper | `0.3.0` | **MIT** (`Copyright (c) 2026 the clang-wasm authors`) | [`clang-wasm-0.3.0-MIT-LICENSE.txt`](./LICENSES/LLVM/clang-wasm-0.3.0-MIT-LICENSE.txt), [`clang-wasm-0.3.0-THIRD-PARTY-NOTICES.md`](./LICENSES/LLVM/clang-wasm-0.3.0-THIRD-PARTY-NOTICES.md) |
| **Clang & LLD** (`clang.wasm.gz`, `lld.wasm.gz`) | LLVM `22.1.8` (`ca7933e47d3a3451d81e72ac174dcb5aa28b59d1`) | **Apache-2.0 WITH LLVM-exception** | [`wasm-idle-llvm-core-1.8.0-LICENSE.llvm.txt`](./LICENSES/LLVM/wasm-idle-llvm-core-1.8.0-LICENSE.llvm.txt) |
| **WASI sysroot** (`libc++` `llvmorg-22.1.0`, `wasi-libc` WASI SDK `33.0`) | `sysroot.tar.gz` (`1,418` entries; `7` `.a`/`.o` archives) | **Apache-2.0 WITH LLVM-exception, Apache-2.0, MIT, BSD-2-Clause, BSD-3-Clause, CC0-1.0** (`dlmalloc`, `emmalloc`, `cloudlibc`, `musl`, `musl-fts`) | [`wasi-libc-sdk33-LICENSE.txt`](./LICENSES/LLVM/wasi-libc-sdk33-LICENSE.txt), [`wasi-libc-sdk33-LICENSE-MIT.txt`](./LICENSES/LLVM/wasi-libc-sdk33-LICENSE-MIT.txt), [`wasi-libc-sdk33-LICENSE-APACHE.txt`](./LICENSES/LLVM/wasi-libc-sdk33-LICENSE-APACHE.txt), [`wasi-libc-sdk33-LICENSE-APACHE-LLVM.txt`](./LICENSES/LLVM/wasi-libc-sdk33-LICENSE-APACHE-LLVM.txt) |
| **Sandia / Kokkos v4.0** (`9` `libc++` headers) | `__mdspan/*.h`, `__fwd/mdspan.h`, `__atomic/atomic_ref.h` | **Apache-2.0 WITH LLVM-exception** (`Copyright (2022) National Technology & Engineering Solutions of Sandia, LLC (NTESS)`, Contract `DE-NA0003525`) | [`Sandia-Kokkos-v4.0-NTESS-NOTICE.txt`](./LICENSES/LLVM/Sandia-Kokkos-v4.0-NTESS-NOTICE.txt) |
| **Unicode (`1991-2022`)** (`4` `libc++` headers) | `__format/{escaped_output,extended_grapheme_cluster,indic_conjunct_break,width_estimation}_table.h` | **Unicode Data Files License** (`Copyright (c) 1991-2022 Unicode, Inc.`) | [`Unicode-1991-2022-Libcxx-NOTICE.txt`](./LICENSES/Unicode/Unicode-1991-2022-Libcxx-NOTICE.txt) |
| **UC Regents / NetBSD `fts`** (`fts.h` + `fts.c.obj`) | NetBSD `fts.h,v 1.19` in `sysroot.tar.gz` | **BSD-3-Clause** (`Copyright (c) 1989, 1993 The Regents of the University of California`) | [`NetBSD-UC-Regents-fts-BSD-3-Clause.txt`](./LICENSES/LLVM/NetBSD-UC-Regents-fts-BSD-3-Clause.txt) |
| **IIFE JS bundle** (`clang-wasm-toolchain.global.js`) | `@wasm-idle/llvm-core@1.8.0`, `@wasm-idle/core@1.8.0`, `@bjorn3/browser_wasi_shim@0.4.2`, `fflate@0.8.3` | **MIT**, **Apache-2.0 WITH LLVM-exception**, **Emscripten MIT/NCSA**, **MIT OR Apache-2.0** | [`wasm-idle-llvm-core-1.8.0-LICENSE.txt`](./LICENSES/LLVM/wasm-idle-llvm-core-1.8.0-LICENSE.txt), [`wasm-idle-llvm-core-1.8.0-LICENSE.emscripten.txt`](./LICENSES/LLVM/wasm-idle-llvm-core-1.8.0-LICENSE.emscripten.txt), [`wasm-idle-core-1.8.0-LICENSE.txt`](./LICENSES/LLVM/wasm-idle-core-1.8.0-LICENSE.txt), [`browser_wasi_shim-0.4.2-LICENSE-MIT.txt`](./LICENSES/LLVM/browser_wasi_shim-0.4.2-LICENSE-MIT.txt), [`browser_wasi_shim-0.4.2-LICENSE-APACHE.txt`](./LICENSES/LLVM/browser_wasi_shim-0.4.2-LICENSE-APACHE.txt), [`fflate-0.8.3-LICENSE.txt`](./LICENSES/LLVM/fflate-0.8.3-LICENSE.txt) |
| **`memfs.wasm.gz`** (`binji/memfs.c` + `stb_sprintf.h`) | Rebuilt & modified upstream inside `@live-codes/clang-wasm@0.3.0` | **Caveat — unresolved per-file grant on `binji/memfs.c`** (containing repos: `binji/wasm-clang` Apache-2.0, `binji/llvm-project` Apache-2.0 WITH LLVM-exception); `stb_sprintf.h`: **MIT OR Unlicense** (`Copyright (c) 2017 Sean Barrett`) | [`stb_sprintf-Unlicense-MIT.txt`](./LICENSES/LLVM/stb_sprintf-Unlicense-MIT.txt), [`clang-wasm-0.3.0-THIRD-PARTY-NOTICES.md`](./LICENSES/LLVM/clang-wasm-0.3.0-THIRD-PARTY-NOTICES.md) |

**`memfs.wasm.gz` modification notice:** `bin/memfs.wasm.gz` was rebuilt and modified upstream from `binji/memfs.c` and `stb_sprintf.h` (`MAX_NODES` 1024 → 4096, WASI API renames, `abort()` → `__builtin_trap()`). Modification date is not recorded in the file; per Apache-2.0 §4(b) no date is mandated, only notice of modification. Upstream author confirmation remains pending (draft maintained outside the public repository).

---

## 4B. Self-Hosted Web Fonts (SIL OFL 1.1)

Unmodified official WOFF2 binaries bundled under `static/fonts/` (no external Google Fonts requests; `font-display: swap`; no preloading).

| Font | Exact Release / Source | Weights / Format | License | Retained License File |
| --- | --- | --- | --- | --- |
| **Inter** (`InterVariable.woff2`) | [`rsms/inter@v4.1`](https://github.com/rsms/inter/releases/tag/v4.1) (`Inter-4.1.zip`, SHA-256 `9883FDD4A49D4FB66BD8177BA6625EF9A64AA45899767DDE3D36AA425756B11E`) | Variable `100–900` normal (`352,240` B, SHA-256 `693B77D4F32EE9B8BFC995589B5FAD5E99ADF2832738661F5402F9978429A8E3`) | **SIL OFL 1.1** (`Copyright (c) 2016 The Inter Project Authors`) | [`Inter-OFL-1.1.txt`](./LICENSES/Fonts/Inter-OFL-1.1.txt) |
| **JetBrains Mono** (`Regular`, `Medium`, `SemiBold`, `Bold`) | [`JetBrains/JetBrainsMono@v2.304`](https://github.com/JetBrains/JetBrainsMono/releases/tag/v2.304) (`JetBrainsMono-2.304.zip`, SHA-256 `6F6376C6ED2960EA8A963CD7387EC9D76E3F629125BC33D1FDCD7EB7012F7BBF`) | Static `400` (`92,164` B, `A9CB1CD8...45F2`), `500` (`93,824` B, `086C48DF...353`), `600` (`94,472` B, `918EDAD5...AF1`), `700` (`94,588` B, `C503CC5E...8A2`) | **SIL OFL 1.1** (`Copyright 2020 The JetBrains Mono Project Authors`) | [`JetBrainsMono-OFL-1.1.txt`](./LICENSES/Fonts/JetBrainsMono-OFL-1.1.txt) |

---

## 5. Exact SHA-256 References for Runner Notices

See [`browser_runner/THIRD_PARTY_NOTICES.md`](../browser_runner/THIRD_PARTY_NOTICES.md) and [`browser_runner/artifact_manifest.json`](../browser_runner/artifact_manifest.json) (`v2.0`, `36` files) for every individual runtime asset SHA-256 digest and status dimension.

---

## 6. Remaining Legal Uncertainties (Not Marked Complete)

1. **`compiler.wasm` Classpath Exception scope:** Monolithic TeaVM AOT translation of `171` OpenJDK `GPL-2.0-only+CE` files with Apache-2.0 (TeaVM, HPPC, Harmony, Joda-derived) and MPL-2.0 (Rhino `1.7.15`) has not received a formal written legal opinion.
2. **`binji/memfs.c` per-file license grant:** Repo-level Apache-2.0 context exists, but no per-file header appears on `binji/memfs.c`; upstream issue draft awaits review/posting.
3. **`teavm-javac@b414fa1f` missing root `LICENSE`:** Per-file Apache-2.0/SPDX headers cover `53` files; `4` `build.gradle` files and unused `ui/src/main/webapp/worker.js` lack headers.
4. **Rhino `1.7.15` wrapper metadata & 15 headerless files:** TeaVM's wrapper POM mislabels Apache-2.0; Maven Central `rhino-1.7.15-sources.jar` has `314` MPL-2.0 headers, `0` Exhibit B opt-outs, and `15` files without headers.
5. **Binary `.a` / `.o` internals in `sysroot.tar.gz`:** Full text scan (`1,336` files) found `0` copyleft hits, but the `7` compiled `.a`/`.o` archives were not decompiled.
6. **Public publication & manual ownership review:** `teavm-javac-corresponding-source-b414fa1f-dev2-r2.zip` is staged locally (not yet published in a GitHub Release), and manual internship/employer/contributor checks remain open (checklist maintained outside the public repository).
