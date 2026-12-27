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
- **AceInterview runner code:** Project code (not Node.js).

---

## 2. Python Runtime — Pyodide `0.29.5` (Python `3.13.2`)

- **Upstream repository:** https://github.com/pyodide/pyodide
- **Version:** `0.29.5` (Python `3.13.2` standard library)
- **License:** Mozilla Public License Version 2.0 (**MPL-2.0**)
- **Complete license text retained at:** `assets/pyodide/LICENSE`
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
  - `assets/clang/bin/sysroot.tar.gz` — libc++ (`llvmorg-22.1.0`) & wasi-libc (WASI SDK 33.0): **Apache-2.0 WITH LLVM-exception, Apache-2.0, MIT, BSD-2-Clause, BSD-3-Clause, CC0-1.0**.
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

*Note on `memfs.wasm.gz`:* Per upstream `assets/clang/THIRD-PARTY-NOTICES.md`, `binji/memfs.c` carries no per-file license header of its own (containing repositories are Apache-2.0 and Apache-2.0 WITH LLVM-exception). Retain this caveat and confirm terms with the upstream author if relying on `memfs.wasm.gz` for commercial redistribution.

---

## 4. Java Runtime — TeaVM-Javac (Unverified `2025-06-15` Prebuilt) + OpenJDK `javac` + `AceCompat`

**Separate licenses apply to each component below. Do NOT describe the Java bundle as solely Apache-2.0.**

> **Phase 9F-E Provenance Correction:** Earlier revisions of this notice cited `konsoletyper/teavm-javac` HEAD `b89345ad7448692ca06fc5e77dfef96eccdbea88` (`2026-11-22`, TeaVM `0.17.0`, OpenJDK `jdk.revision=6c48f4ed707bf0b15f9b6098de30db8aae6fa40f`). Primary HTTP inspection of `https://teavm.org/playground/` on `2026-12-27` established that all four distributed binaries carry `Last-Modified: Sun, 15 Jun 2025 11:04:44–11:05:06 GMT` (~17 months earlier than `b89345ad`). The closest preceding `teavm-javac` commit is `b414fa1fa7601ac21c593893a0a3f45607061698` (`2025-06-15T10:54:27Z`), which pins `teavm = "0.13.0-dev-1"` and `jdk.revision = "890adb6410dab4606a4f26a942aed02fb2f55387"` (`asm = "9.8"`, `jzlib = "1.1.3"`). Neither commit has been reproduced bit-for-bit against the prebuilt binaries yet, so exact binary-to-source provenance remains **UNRESOLVED**.

| Component | Source / Version | License | Retained License Text |
| --- | --- | --- | --- |
| `teavm-javac` wrapper & build tooling | `konsoletyper/teavm-javac` (closest preceding commit `b414fa1fa7601ac21c593893a0a3f45607061698`, `2025-06-15`; later audited HEAD `b89345ad7448692ca06fc5e77dfef96eccdbea88`, `2026-11-22` — unverified against binary) | **Apache-2.0** (declared in `README.md` since `2025-06-15T12:35:01Z` and in `gradle.properties` header; GitHub API reports `license: null` — no top-level `LICENSE` file in repo) | `assets/teavm/licenses/teavm_LICENSE.txt` |
| TeaVM (`org.teavm:*`) | `0.13.0-dev-1` pinned at `b414fa1f` (later HEAD `b89345ad` pins `0.17.0`; binary version unverified) (`https://github.com/konsoletyper/teavm`) | **Apache-2.0** | `assets/teavm/licenses/teavm_LICENSE.txt` |
| OpenJDK `javac` (`jdk.compiler` / `langtools`) compiled into `compiler.wasm` | `openjdk/jdk25u` (`b414fa1f` pins `890adb6410dab4606a4f26a942aed02fb2f55387`; later HEAD `b89345ad` pins `6c48f4ed707bf0b15f9b6098de30db8aae6fa40f` — binary commit unverified) | **GPLv2 with the Classpath Exception** (`GPL-2.0-only WITH Classpath-exception-2.0`) | `assets/teavm/licenses/openjdk_jdk25u_LICENSE.txt`, `openjdk_jdk25u_ASSEMBLY_EXCEPTION.txt`, `openjdk_jdk25u_ADDITIONAL_LICENSE_INFO.txt` |
| OW2 ASM (`org.ow2.asm:asm`) | `9.8` (`https://gitlab.ow2.org/asm/asm`) | **BSD-3-Clause** | `assets/teavm/licenses/asm_LICENSE.txt` |
| JZlib (`com.jcraft:jzlib`) | `1.1.3` (`https://github.com/ymnk/jzlib`) | **BSD-3-Clause** | `assets/teavm/licenses/jzlib_LICENSE.txt` |
| `AceCompat` (`compat/ace_java_compat.js`) | Clean-room AceInterview implementation (zero third-party code copied) | **Apache-2.0** | `SPDX-License-Identifier: Apache-2.0` header in file |

### OpenJDK GPLv2 + Classpath Exception Redistribution Notes

1. **Effect of the Classpath Exception:** Under the Classpath Exception and Assembly Exception, linking/compiling OpenJDK `javac` with independent modules (such as TeaVM and user programs compiled in the browser) does not require AceInterview's own application code to be licensed under GPLv2.
2. **Notice retention:** All three upstream OpenJDK legal files (`LICENSE`, `ASSEMBLY_EXCEPTION`, `ADDITIONAL_LICENSE_INFO`) are retained intact under `assets/teavm/licenses/` and must remain alongside any redistribution of `assets/teavm/compiler.wasm`.
3. **Corresponding-source obligation (GPLv2 §3):** Distributing the compiled binary `compiler.wasm` carries an obligation to make the complete corresponding source code available (or provide a written offer valid for at least 3 years):
   - OpenJDK source: https://github.com/openjdk/jdk25u (`890adb6410dab4606a4f26a942aed02fb2f55387` at `b414fa1f`; `6c48f4ed707bf0b15f9b6098de30db8aae6fa40f` at later HEAD `b89345ad` — exact binary match **unverified**)
   - `teavm-javac` build source: https://github.com/konsoletyper/teavm-javac (closest preceding commit `b414fa1fa7601ac21c593893a0a3f45607061698` on `2025-06-15`; later HEAD `b89345ad7448692ca06fc5e77dfef96eccdbea88` on `2026-11-22`)
   - TeaVM source: https://github.com/konsoletyper/teavm (`0.13.0-dev-1` at `b414fa1f`; `0.17.0` at later HEAD `b89345ad`)
4. **Prebuilt provenance caveat (UNRESOLVED RELEASE GATE):** The four TeaVM binaries below were downloaded from `https://teavm.org/playground/` (`Last-Modified: Sun, 15 Jun 2025 11:04:44–11:05:06 GMT`), which does not publish a signed commit-to-binary build manifest, checksum list, or corresponding-source archive. In addition, `konsoletyper/teavm-javac` has no top-level `LICENSE` file (`license: null` via GitHub API; Apache-2.0 appears in `README.md` and `gradle.properties`), and `assets/teavm/compiler.wasm-runtime.js` contains minified JavaScript with no embedded license or copyright header. **Status:** This notice is a preliminary technical attribution inventory, not a legal opinion. Before public, commercial, or production redistribution of `browser_runner/assets/teavm/`, rebuild `compiler.wasm`, `compile-classlib-teavm.bin`, `runtime-classlib-teavm.bin`, and `compiler.wasm-runtime.js` from pinned source commits (Java 21 per upstream `README.md`), publish or offer the exact corresponding source archive (GPLv2 §3), and obtain qualified legal review.

- **Asset, license, and compat inventory & SHA-256:**

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `assets/teavm/compiler.wasm` | 4,126,432 | `A79245353AC623DF4FDE5740BB2BEDACEDC9C98544253F01AA4B63268F9CB8BA` |
| `assets/teavm/compiler.wasm-runtime.js` | 11,642 | `75B2B94394F162C384D42D540836375CDBB0207E6E5605B92A18CE56EB158741` |
| `assets/teavm/compile-classlib-teavm.bin` | 199,668 | `4ED72DE9E6EA1B58ADFAA1B75C30379D7BCCDE71C529F795DF383D62045367D9` |
| `assets/teavm/runtime-classlib-teavm.bin` | 2,377,497 | `E62AB99CE291A3379ABC0756A1E80F4796F00C60FEE655E488B82E37B469D5B7` |
| `assets/teavm/licenses/asm_LICENSE.txt` | 1,598 | `293B6AF371EEE28B0FF16F0334EA19E20A3D5522143FAA4B95B346855507879A` |
| `assets/teavm/licenses/jzlib_LICENSE.txt` | 1,639 | `9AA93E9BC58AE423A9E6476F608EE8F46063F5679E3BAC0BC55F2F4B10D243EE` |
| `assets/teavm/licenses/openjdk_jdk25u_ADDITIONAL_LICENSE_INFO.txt` | 2,114 | `A69BCE275BA7A3570AF6579CB0F55682CD75FEDFCD49E0E8E9022270C447C916` |
| `assets/teavm/licenses/openjdk_jdk25u_ASSEMBLY_EXCEPTION.txt` | 1,514 | `75292F03BF23D3DB7C985AECC191029B93883200721ED23ED34A2E601463DF33` |
| `assets/teavm/licenses/openjdk_jdk25u_LICENSE.txt` | 19,274 | `4B9ABEBC4338048A7C2DC184E9F800DEB349366BDF28EB23C2677A77B4C87726` |
| `assets/teavm/licenses/teavm_LICENSE.txt` | 11,358 | `CFC7749B96F63BD31C3C42B5C471BF756814053E847C10F3EB003417BC523D30` |
| `compat/ace_java_compat.js` | 24,781 | `569DC6A3B1DEAAE96B66B045FD14E8AD19CB30C631E6AF821C09A60C5672F258` |

---

## 5. Verification & Machine-Readable Manifest

- Machine-readable inventory: `browser_runner/artifact_manifest.json`
- Automated verifier: `python tools/verify_third_party_manifest.py` (verifies exact byte sizes, SHA-256 digests, unmanifested files under `assets/`, `compat/`, and `workers/`, substantive license text markers, and full-length hashes in this document).
- Strict release-gate check: `python tools/verify_third_party_manifest.py --strict-provenance` (exits non-zero until `unresolved_prebuilt_binary` entries are rebuilt from verified source commits and reviewed).

*(No CheerpJ or GyanPark code or assets are included anywhere in this repository.)*
