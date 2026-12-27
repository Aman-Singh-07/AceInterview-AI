# AceInterview Browser Runner (`browser_runner/`)

Standalone, independently deployable **static origin** executing candidate code strictly inside the user's browser at zero external API or compiler-server cost.

## Architecture

```
AceInterview Flask App (Origin A)
  -> Cross-origin sandboxed <iframe> (Origin B: browser_runner/<lang>.html?parentOrigin=OriginA)
       -> Dedicated runtime Web Worker(s) (js / py / cpp / teavm-compile + teavm-exec)
```

Never serve `browser_runner/` from the Flask `static/` directory. It MUST run on a **separate origin** (different hostname or port) so cookies, `localStorage`, session state, DOM, and authenticated Flask endpoints remain completely inaccessible to candidate code.

## Asset Inventory & Free Static-Hosting Compatibility

Total `assets/` size: **48,363,651 bytes (`46.12 MiB`) across 25 files** (including all license notices).

| Largest Single File | Size (bytes) | Size (MiB) | Cloudflare Pages Free Limit (25 MiB/file) | GitHub Pages Free Limit (100 MiB/file) |
| --- | ---: | ---: | --- | --- |
| `assets/clang/bin/clang.wasm.gz` | 15,721,977 | 14.99 | PASS | PASS |
| `assets/pyodide/pyodide.asm.wasm` | 8,647,684 | 8.25 | PASS | PASS |
| `assets/clang/bin/lld.wasm.gz` | 7,837,837 | 7.47 | PASS | PASS |
| `assets/clang/bin/sysroot.tar.gz` | 5,401,380 | 5.15 | PASS | PASS |
| `assets/teavm/compiler.wasm` | 4,126,432 | 3.94 | PASS | PASS |

Every individual asset is strictly under the **25 MiB Cloudflare Pages** single-file limit and well under the **1 GB GitHub Pages** site limit.

## Local Development

1. Start the runner on `http://localhost:8766`:
   ```bash
   node browser_runner/serve_local.mjs
   ```
   *(Optional: override `RUNNER_HOST`, `RUNNER_PORT`, or comma-separated `ACE_PARENT_ORIGINS`.)*
2. Start the Flask app on `http://127.0.0.1:5000` with:
   ```bash
   CODE_RUNNER_ORIGIN=http://localhost:8766
   ```
   Notice `127.0.0.1:5000` and `localhost:8766` are **distinct origins**.

## Free Production Deployment (Cloudflare Pages — Zero Paid Upgrades)

Cloudflare Pages Free supports custom response headers via `_headers` (required for strict CSP and `frame-ancestors`). **GitHub Pages does NOT support custom CSP/HTTP headers**, so Cloudflare Pages Free is strongly recommended.

1. Sign in to Cloudflare Pages (Free plan — do NOT enable paid add-ons or Workers Paid).
2. Create a Pages project connected to the repository (or Direct Upload of `browser_runner/`):
   - **Root directory / Build output directory:** `browser_runner`
   - **Build command:** *(leave empty — pure static site)*
3. **Before publishing**, generate `browser_runner/_headers` for your verified deployed Flask HTTPS origin (the checked-in `_headers` file intentionally fails closed with `frame-ancestors 'none'` so no placeholder or unintended origin is ever shipped):
   ```bash
   ACE_APP_ORIGIN=https://<verified-flask-origin> node browser_runner/build_headers.mjs
   node browser_runner/build_headers.mjs --check --require-origin
   ```
   *(Do not pass wildcards or unverified origins. `--check` rejects placeholders, wildcards, or missing `connect-src 'none'` on JS/Java execution workers.)*
4. Note the generated `https://<project>.pages.dev` origin (do not hardcode an unregistered domain in source control).
5. On the Render Flask service, set environment variable:
   ```
   CODE_RUNNER_ORIGIN=https://<project>.pages.dev
   ```
6. Re-verify CSP headers, `frame-ancestors`, and cross-origin isolation before enabling for public users.
7. Review OpenJDK GPLv2+CE corresponding-source notice requirements in `THIRD_PARTY_NOTICES.md` before public/commercial redistribution of `assets/teavm/compiler.wasm`.

## Protocol (`v1.0`)

All `postMessage` frames require `{ protocolVersion: "1.0", type, jobId, language }` and use exact target origins (never `'*'`).

- Parent -> Runner: `INIT_RUNTIME`, `RUN_REQUEST` (optional `isolateGlobal` boolean for JS batch isolation, optional `maxWasmMemoryBytes` for C++), `RUN_CANCEL`
- Runner -> Parent: `RUNNER_READY`, `RUN_STARTED`, `RUN_OUTPUT`, `RUN_COMPLETED` (includes `cachedCompile` telemetry), `RUN_ERROR`, `RUN_TIMEOUT`, `RUN_CANCEL`

## Per-Language Compilation Caching & Isolation (Phase 5D-C)

- **JavaScript:** Fresh Web Worker spawned per batch test case (`isolateGlobal: true`) so `globalThis` and prototype mutations cannot leak across cases (`< 10 ms` overhead). Single `Run Code` keeps the Worker warm.
- **Python:** Warm Pyodide `0.29.5` interpreter caches compiled code object keyed by source (`cachedCompile: true`), executing every case with a fresh `__main__` namespace and restored `sys.stdin` / `sys.argv`.
- **C++:** Compiles once per `(memoryLimit, code)` (`cachedCompile: true`), instantiating a fresh `WebAssembly.Instance` and linear memory per test case. Memory-section (`id=5`) verification runs before every instantiation.
- **Java:** Bounded FIFO cache (10 entries) keyed by `(mainClass, source files incl. AceCompat stdin)` reuses compiled Wasm-GC bytes on repeated identical `(code, stdin)` runs. Distinct `stdin` values compile separately because `AceCompat` embeds stdin into `__AceCompat.java` (upstream `compiler.wasm` crashes on `@JSBody`), and every execution runs in a fresh `teavm-exec-worker.js` instance.

## Security & Limits

- Source code: `10,000` chars (existing `schemas/coding.py` contract)
- stdin: `262,144` chars
- stdout / stderr: `65,536` UTF-8 bytes each (hard byte caps inside workers / `fd_write` / `putcharStdout`)
- C++ WebAssembly linear memory: `128 MiB` ceiling injected via `wasm-ld --max-memory=134217728` and verified against WASM memory section id=5 before instantiation (fails closed)
- Execution timeouts (external Worker termination): JS `3 s`, Python `3 s`, C++ `5 s`, Java `5 s` (init `45 s`, compile `30 s`)
- CSP: `default-src 'none'`, `object-src 'none'`, `base-uri 'none'`, zero `'unsafe-inline'`, `connect-src 'none'` on JS & Java execution workers, NO `'unsafe-eval'` on Python or C++ (`'wasm-unsafe-eval'` only). `js.html` (`new Function`) and `java.html` (TeaVM `compiler.wasm-runtime.js` `new Function`) require `'unsafe-eval'` strictly inside the isolated cookie-free runner origin.

## Known Language Compatibility Limitations

- **JavaScript:** Browser Web Worker only (`readline()`, `readAll()`, `STDIN`). Node.js APIs (`fs`, `process`, `require`) are NOT supported.
- **Python:** Self-hosted Pyodide `0.29.5` (Python `3.13.2` stdlib). Packages not in stdlib/bundled lockfile are unavailable.
- **C++:** Clang `22.1.8` targeting `wasm32-wasi` (WASI Preview 1), `-std=gnu++17`, `-fno-exceptions` (`try/catch` fails to compile). Threads, sockets, and native OS facilities are unsupported.
- **Java:** Source-built TeaVM-Javac (`konsoletyper/teavm-javac` `b414fa1f` + `org.teavm:*:0.13.0-dev-2` + `openjdk/jdk21` `890adb64` + 2 documented build patches; see `docs/licensing/TEAVM_BUILD_INSTRUCTIONS.md` & `THIRD_PARTY_NOTICES.md`) + clean-room Apache-2.0 `AceCompat` (`public class Main`, `Scanner(System.in)`, `BufferedReader(System.in)`, `StringTokenizer`, `FastScanner`, `printf`, `String.format`). Missing `useDelimiter`/regex `Scanner`, `Locale`, `Throwable.getMessage()` on `IllegalArgumentException`, nested package paths, and full JDK APIs; `StringBuilder.append(Integer)` may require `.intValue()`; constant `1/0`, `while(true){}`, and `JSBody` can crash `compiler.wasm`.

See [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md) for complete license attributions.
