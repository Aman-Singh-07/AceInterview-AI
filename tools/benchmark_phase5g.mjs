/**
 * tools/benchmark_phase5g.mjs
 *
 * Phase 5G Reproducible Performance & Algorithmic Complexity Benchmark Suite.
 *
 * Runs inside REAL isolated cross-origin `browser_runner/` iframes (Web Workers)
 * in headless Chrome (or Edge via QA_BROWSER=edge):
 *   A. p12 LIS: O(n log n) reference vs test-only O(n^2) DP across increasing n
 *      (reverse-sorted & ascending adversarial sequences, 5 repeated runs -> median)
 *   B. Other algorithmic workloads (p06, p07, p08, p09, p10, p11) at upper-scale inputs
 *   C. Per-language runtime resource profile (init, cold compile, run, cached compile,
 *      subsequent run, C++ wasmMemoryBytes, output limit cap, cancel latency, large stdin)
 *
 * Outputs JSON to `QA_OUT` (default: tools/benchmark_phase5g_report.json).
 * Never mutates problem specs, public tests, or reference solutions.
 */

import http from 'node:http';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, '..');
const SOL_DIR = path.join(REPO_ROOT, 'data', 'coding_solutions');

const BROWSER = process.env.QA_BROWSER || 'chrome';
const BROWSER_EXE = BROWSER === 'edge'
  ? 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe'
  : 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const OUT_PATH = process.env.QA_OUT || path.join(REPO_ROOT, 'tools', 'benchmark_phase5g_report.json');

const PARENT_PORT = 5068;
const RUNNER_PORT = 8766;
const CDP_PORT = 9494;
const PARENT_ORIGIN = `http://127.0.0.1:${PARENT_PORT}`;
const RUNNER_ORIGIN = `http://localhost:${RUNNER_PORT}`;

const RUNNER_PAGE = { javascript: '/js.html', python: '/py.html', cpp: '/cpp.html', java: '/java.html' };
const EXT_BY_LANG = { javascript: 'solution.js', python: 'solution.py', cpp: 'solution.cpp', java: 'Main.java' };

function sleep(ms) { return new Promise((r) => setTimeout(r, ms)); }
function median(vals) {
  const s = [...vals].sort((a, b) => a - b);
  const m = Math.floor(s.length / 2);
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
}
function round2(n) { return Math.round(n * 100) / 100; }

// Test-only O(n^2) DP comparison implementations (NEVER exposed via APIs or problem bank)
const LIS_QUADRATIC = {
  javascript: `
const parts = readAll().trim().split(/\\s+/).filter(Boolean);
if (!parts.length) { console.log(0); } else {
  const n = Number(parts[0]);
  const a = new Int32Array(n);
  for (let i = 0; i < n; i++) a[i] = Number(parts[1 + i]);
  const dp = new Int32Array(n);
  let best = 0;
  for (let i = 0; i < n; i++) {
    let cur = 1;
    for (let j = 0; j < i; j++) {
      if (a[j] < a[i] && dp[j] + 1 > cur) cur = dp[j] + 1;
    }
    dp[i] = cur;
    if (cur > best) best = cur;
  }
  console.log(best);
}`,
  python: `
import sys
parts = sys.stdin.read().split()
if not parts:
    print(0)
else:
    n = int(parts[0])
    a = [int(parts[1 + i]) for i in range(n)]
    dp = [1] * n
    best = 0
    for i in range(n):
        ai = a[i]
        cur = 1
        for j in range(i):
            if a[j] < ai and dp[j] + 1 > cur:
                cur = dp[j] + 1
        dp[i] = cur
        if cur > best:
            best = cur
    print(best)
`,
};

function startParentServer() {
  const html = `<!doctype html><html><head><meta charset="utf-8"><title>Phase 5G Bench</title></head>
<body><div id="host"></div><script>
const RUNNER_ORIGIN = ${JSON.stringify(RUNNER_ORIGIN)};
const RUNNER_PAGE = ${JSON.stringify(RUNNER_PAGE)};
let iframe = null, curLang = null, readyPromise = null, pending = new Map(), seq = 1;
function ensureFrame(lang) {
  if (iframe && curLang === lang && readyPromise) return readyPromise;
  if (iframe && iframe.parentNode) iframe.parentNode.removeChild(iframe);
  curLang = lang; pending.clear();
  iframe = document.createElement('iframe');
  iframe.setAttribute('sandbox', 'allow-scripts allow-same-origin');
  iframe.style.width = '1px'; iframe.style.height = '1px'; iframe.style.border = '0';
  readyPromise = new Promise((resolve, reject) => {
    const t = setTimeout(() => reject(new Error('RUNNER_READY timeout ' + lang)), 45000);
    window.__onReady = () => { clearTimeout(t); resolve(); };
  });
  iframe.src = RUNNER_ORIGIN + RUNNER_PAGE[lang] + '?parentOrigin=' + encodeURIComponent(window.location.origin);
  document.getElementById('host').appendChild(iframe);
  return readyPromise;
}
window.addEventListener('message', (ev) => {
  if (ev.origin !== RUNNER_ORIGIN || !iframe || ev.source !== iframe.contentWindow) return;
  const msg = ev.data; if (!msg || typeof msg !== 'object') return;
  if (msg.type === 'RUNNER_READY') {
    if (window.__onReady) { const f = window.__onReady; window.__onReady = null; f(); }
    if (pending.has(msg.jobId)) { const p = pending.get(msg.jobId); pending.delete(msg.jobId); p.resolve(msg); }
    return;
  }
  if (msg.jobId && pending.has(msg.jobId) && ['RUN_COMPLETED','RUN_ERROR','RUN_TIMEOUT','RUN_CANCEL'].includes(msg.type)) {
    const p = pending.get(msg.jobId); pending.delete(msg.jobId); p.resolve(msg);
  }
});
async function initLang(lang) {
  await ensureFrame(lang);
  if (lang === 'javascript') return { initMs: 0, runtimeVersion: 'Native Browser Web Worker' };
  const t0 = performance.now();
  const jobId = 'init_' + lang + '_' + (seq++);
  const res = await new Promise((resolve) => {
    const t = setTimeout(() => { pending.delete(jobId); resolve({ type: 'RUN_TIMEOUT' }); }, 60000);
    pending.set(jobId, { resolve: (m) => { clearTimeout(t); resolve(m); } });
    iframe.contentWindow.postMessage({ protocolVersion: '1.0', type: 'INIT_RUNTIME', jobId, language: lang }, RUNNER_ORIGIN);
  });
  return { initMs: performance.now() - t0, res };
}
async function runCode(lang, code, stdin, timeoutMs, isolateGlobal = false) {
  await ensureFrame(lang);
  const jobId = 'bench_' + lang + '_' + (seq++);
  const req = { protocolVersion: '1.0', type: 'RUN_REQUEST', jobId, language: lang, code, stdin, timeoutMs, maxStdoutBytes: 65536, maxStderrBytes: 65536 };
  if (lang === 'cpp') req.maxWasmMemoryBytes = 128 * 1024 * 1024;
  if (lang === 'javascript' && isolateGlobal) req.isolateGlobal = true;
  return new Promise((resolve) => {
    const t = setTimeout(() => { pending.delete(jobId); resolve({ type: 'RUN_TIMEOUT', status: 'TIME_LIMIT_EXCEEDED' }); }, 65000);
    pending.set(jobId, { resolve: (m) => { clearTimeout(t); resolve(m); } });
    iframe.contentWindow.postMessage(req, RUNNER_ORIGIN);
  });
}
async function cancelLoop(lang, code, stdin, timeoutMs) {
  await ensureFrame(lang);
  const jobId = 'cncl_' + lang + '_' + (seq++);
  const req = { protocolVersion: '1.0', type: 'RUN_REQUEST', jobId, language: lang, code, stdin, timeoutMs, maxStdoutBytes: 65536, maxStderrBytes: 65536 };
  if (lang === 'cpp') req.maxWasmMemoryBytes = 128 * 1024 * 1024;
  const p = new Promise((resolve) => {
    const t = setTimeout(() => { pending.delete(jobId); resolve({ type: 'RUN_TIMEOUT' }); }, 15000);
    pending.set(jobId, { resolve: (m) => { clearTimeout(t); resolve(m); } });
  });
  iframe.contentWindow.postMessage(req, RUNNER_ORIGIN);
  await new Promise((r) => setTimeout(r, 250));
  const t0 = performance.now();
  iframe.contentWindow.postMessage({ protocolVersion: '1.0', type: 'RUN_CANCEL', jobId, language: lang }, RUNNER_ORIGIN);
  const res = await p;
  return { cancelAckMs: performance.now() - t0, type: res.type };
}
window.__bench = { initLang, runCode, cancelLoop };
</script></body></html>`;
  const server = http.createServer((req, res) => {
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    res.end(html);
  });
  return new Promise((resolve) => server.listen(PARENT_PORT, '127.0.0.1', () => resolve(server)));
}

async function waitForHttp(url, timeoutMs = 15000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try { const r = await fetch(url); if (r.ok || r.status === 404) return; } catch (_) {}
    await sleep(200);
  }
  throw new Error(`Timeout waiting for ${url}`);
}

async function launchBrowser(userDataDir) {
  const proc = spawn(BROWSER_EXE, [
    '--headless=new', '--disable-gpu', '--no-sandbox', '--disable-dev-shm-usage',
    `--remote-debugging-port=${CDP_PORT}`, `--user-data-dir=${userDataDir}`, 'about:blank',
  ], { stdio: 'ignore' });
  const deadline = Date.now() + 15000;
  while (Date.now() < deadline) {
    try {
      const r = await fetch(`http://127.0.0.1:${CDP_PORT}/json/list`);
      if (r.ok) { const p = (await r.json()).find((t) => t.type === 'page'); if (p) return { proc, page: p }; }
    } catch (_) {}
    await sleep(200);
  }
  proc.kill();
  throw new Error(`Failed launching ${BROWSER}`);
}

function createCdp(wsUrl) {
  const ws = new WebSocket(wsUrl);
  let nextId = 1;
  const pending = new Map();
  ws.onmessage = (ev) => {
    const m = JSON.parse(ev.data);
    if (m.id && pending.has(m.id)) {
      const { resolve, reject } = pending.get(m.id); pending.delete(m.id);
      if (m.error) reject(new Error(m.error.message)); else resolve(m.result);
    }
  };
  return {
    async ready() { if (ws.readyState !== 1) await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; }); },
    send(method, params = {}) {
      const id = nextId++;
      return new Promise((resolve, reject) => { pending.set(id, { resolve, reject }); ws.send(JSON.stringify({ id, method, params })); });
    },
    close() { try { ws.close(); } catch (_) {} },
  };
}

async function evalJs(cdp, expression) {
  const r = await cdp.send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
  return r.result ? r.result.value : undefined;
}

function makeSeqInput(n, mode) {
  if (mode === 'ascending') return `${n}\n${Array.from({ length: n }, (_, i) => i + 1).join(' ')}\n`;
  if (mode === 'reverse') return `${n}\n${Array.from({ length: n }, (_, i) => n - i).join(' ')}\n`;
  throw new Error(`Unknown mode ${mode}`);
}

async function main() {
  const parentServer = await startParentServer();
  const runnerProc = spawn('node', [path.join(REPO_ROOT, 'browser_runner', 'serve_local.mjs')], {
    env: { ...process.env, ACE_PARENT_ORIGINS: PARENT_ORIGIN },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  let tmpProfile = null, browserProc = null, cdp = null, exitCode = 0;

  try {
    await waitForHttp(`${RUNNER_ORIGIN}/index.html`, 15000);
    tmpProfile = fs.mkdtempSync(path.join(os.tmpdir(), `ace_p5g_bench_${BROWSER}_`));
    const launched = await launchBrowser(tmpProfile);
    browserProc = launched.proc;
    cdp = createCdp(launched.page.webSocketDebuggerUrl);
    await cdp.ready();
    await cdp.send('Page.enable');
    await cdp.send('Runtime.enable');
    await cdp.send('Page.navigate', { url: `${PARENT_ORIGIN}/` });
    await sleep(300);
    const browserVersion = (await cdp.send('Browser.getVersion')).product;

    // -----------------------------------------------------------------------
    // A. p12 LIS: O(n log n) vs O(n^2) (Python Pyodide + JS Worker)
    // -----------------------------------------------------------------------
    const lisReport = { environment: browserVersion, languages: {} };
    const pyLisOpt = fs.readFileSync(path.join(SOL_DIR, 'p12-longest-increasing-subseq', 'solution.py'), 'utf8');
    const jsLisOpt = fs.readFileSync(path.join(SOL_DIR, 'p12-longest-increasing-subseq', 'solution.js'), 'utf8');

    for (const [lang, optCode, quadCode, sizes, repeats] of [
      ['javascript', jsLisOpt, LIS_QUADRATIC.javascript, [500, 1000, 2000, 4000, 8000], 5],
      ['python', pyLisOpt, LIS_QUADRATIC.python, [500, 1000, 2000, 4000], 5],
    ]) {
      console.log(`[BENCH] p12 LIS ${lang}...`);
      await evalJs(cdp, `window.__bench.initLang(${JSON.stringify(lang)})`);
      const timeoutMs = lang === 'javascript' ? 3000 : 3000;
      const rows = [];
      for (const mode of ['reverse', 'ascending']) {
        for (const n of sizes) {
          const stdin = makeSeqInput(n, mode);
          const expected = mode === 'ascending' ? String(n) : '1';
          const optTimes = [], quadTimes = [];
          let optTimedOut = false, quadTimedOut = false;
          for (let r = 0; r < repeats; r++) {
            const ro = await evalJs(cdp, `window.__bench.runCode(${JSON.stringify(lang)}, ${JSON.stringify(optCode)}, ${JSON.stringify(stdin)}, ${timeoutMs}, false)`);
            if (ro.type === 'RUN_COMPLETED' && ro.status === 'OK') {
              if (ro.stdout.trim() !== expected) throw new Error(`LIS opt mismatch ${lang} ${mode} n=${n}: ${ro.stdout}`);
              optTimes.push(ro.runMs);
            } else { optTimedOut = true; }
            const rq = await evalJs(cdp, `window.__bench.runCode(${JSON.stringify(lang)}, ${JSON.stringify(quadCode)}, ${JSON.stringify(stdin)}, ${timeoutMs}, false)`);
            if (rq.type === 'RUN_COMPLETED' && rq.status === 'OK') {
              if (rq.stdout.trim() !== expected) throw new Error(`LIS quad mismatch ${lang} ${mode} n=${n}: ${rq.stdout}`);
              quadTimes.push(rq.runMs);
            } else { quadTimedOut = true; break; }
          }
          const optMed = optTimes.length ? round2(median(optTimes)) : null;
          const quadMed = quadTimes.length ? round2(median(quadTimes)) : null;
          rows.push({
            pattern: mode,
            n,
            stdin_bytes: Buffer.byteLength(stdin, 'utf8'),
            expected_lis: Number(expected),
            opt_nlogn_median_ms: optMed,
            opt_nlogn_min_max_ms: optTimes.length ? [round2(Math.min(...optTimes)), round2(Math.max(...optTimes))] : null,
            opt_timed_out: optTimedOut,
            quad_n2_median_ms: quadMed,
            quad_n2_min_max_ms: quadTimes.length ? [round2(Math.min(...quadTimes)), round2(Math.max(...quadTimes))] : null,
            quad_timed_out: quadTimedOut,
            slowdown_factor: (optMed && quadMed && optMed > 0) ? round2(quadMed / optMed) : null,
          });
          console.log(`  ${lang} ${mode} n=${n}: nlogn=${optMed}ms | n2=${quadMed ?? 'TIMEOUT'}ms`);
        }
      }
      lisReport.languages[lang] = rows;
    }

    // -----------------------------------------------------------------------
    // B. Other algorithmic stress workloads (real Chrome JS + Python Workers)
    // -----------------------------------------------------------------------
    const workloads = [
      { id: 'p06-longest-distinct-segment', name: 'sliding_window_15k', stdin: ('abcdefghij'.repeat(1500)) + '\n', expected: '10' },
      { id: 'p07-subarrays-target-sum', name: 'prefix_sum_hashmap_8k_zeros', stdin: `8000 0\n${'0 '.repeat(7999)}0\n`, expected: String((8000 * 8001) / 2) },
      { id: 'p08-first-last-sorted', name: 'binary_search_8k_dups', stdin: `8000 42\n${Array.from({ length: 8000 }, (_, i) => (i < 1000 ? 1 : (i < 7000 ? 42 : 99))).join(' ')}\n`, expected: '1000 6999' },
      { id: 'p09-next-greater-right', name: 'monotonic_stack_8k_desc_peak', stdin: `8000\n${Array.from({ length: 7999 }, (_, i) => 8000 - i).join(' ')} 9999\n`, expected_len_tokens: 8000 },
      { id: 'p10-min-covering-window', name: 'covering_window_15k', stdin: `${'a'.repeat(14995)}AbBcC\nABC\n`, expected: 'AbBcC' },
      { id: 'p11-shortest-binary-grid', name: 'bfs_grid_50x50_open', stdin: `50 50\n${Array.from({ length: 50 }, () => '0 '.repeat(49) + '0').join('\n')}\n`, expected: '98' },
    ];
    const otherWorkloads = {};
    for (const lang of ['javascript', 'python']) {
      await evalJs(cdp, `window.__bench.initLang(${JSON.stringify(lang)})`);
      otherWorkloads[lang] = [];
      for (const wl of workloads) {
        const code = fs.readFileSync(path.join(SOL_DIR, wl.id, EXT_BY_LANG[lang]), 'utf8');
        const runs = [];
        let ok = true;
        for (let i = 0; i < 3; i++) {
          const r = await evalJs(cdp, `window.__bench.runCode(${JSON.stringify(lang)}, ${JSON.stringify(code)}, ${JSON.stringify(wl.stdin)}, 3000, false)`);
          if (r.type !== 'RUN_COMPLETED' || r.status !== 'OK') { ok = false; break; }
          if (wl.expected && r.stdout.trim() !== wl.expected) { ok = false; break; }
          if (wl.expected_len_tokens && r.stdout.trim().split(/\s+/).length !== wl.expected_len_tokens) { ok = false; break; }
          runs.push(r.runMs);
        }
        otherWorkloads[lang].push({
          problem_id: wl.id,
          workload: wl.name,
          stdin_bytes: Buffer.byteLength(wl.stdin, 'utf8'),
          ok,
          median_run_ms: runs.length ? round2(median(runs)) : null,
        });
        console.log(`  [WL] ${lang} ${wl.name}: ok=${ok} median=${runs.length ? round2(median(runs)) : 'ERR'}ms`);
      }
    }

    // -----------------------------------------------------------------------
    // C. Per-language runtime resource measurements (JS, Python, C++, Java)
    // -----------------------------------------------------------------------
    const runtimeMetrics = {};
    const bigStdin = `8000\n${Array.from({ length: 8000 }, (_, i) => i + 1).join(' ')}\n`;
    const oleCode = {
      javascript: `for (let i = 0; i < 45000; i++) console.log("0");`,
      python: `for _ in range(45000):\n    print("0")`,
      cpp: `#include <cstdio>\nint main(){ for(int i=0;i<45000;i++) std::puts("0"); }`,
      java: `public class Main { public static void main(String[] a){ for(int i=0;i<45000;i++) System.out.println("0"); } }`,
    };
    const loopCode = {
      javascript: `while (true) {}`,
      python: `while True:\n    pass`,
      cpp: `int main(){ volatile unsigned long long x=0; while(1){ x++; } }`,
      java: `public class Main { public static void main(String[] a){ long x=0; for(long i=0;i<1000000000000L;i++) x+=(i&1); System.out.println(x); } }`,
    };
    for (const lang of ['javascript', 'python', 'cpp', 'java']) {
      console.log(`[PROFILE] ${lang}...`);
      const langTimeoutMs = (lang === 'javascript' || lang === 'python') ? 3000 : 5000;
      const initRes = await evalJs(cdp, `window.__bench.initLang(${JSON.stringify(lang)})`);
      const p01Code = fs.readFileSync(path.join(SOL_DIR, 'p01-running-total', EXT_BY_LANG[lang]), 'utf8');
      const p01Stdin = '4\n5 -2 7 -10\n';
      const cold = await evalJs(cdp, `window.__bench.runCode(${JSON.stringify(lang)}, ${JSON.stringify(p01Code)}, ${JSON.stringify(p01Stdin)}, ${langTimeoutMs}, false)`);
      const warm = await evalJs(cdp, `window.__bench.runCode(${JSON.stringify(lang)}, ${JSON.stringify(p01Code)}, ${JSON.stringify(p01Stdin)}, ${langTimeoutMs}, false)`);
      const p12Code = fs.readFileSync(path.join(SOL_DIR, 'p12-longest-increasing-subseq', EXT_BY_LANG[lang]), 'utf8');
      const large = await evalJs(cdp, `window.__bench.runCode(${JSON.stringify(lang)}, ${JSON.stringify(p12Code)}, ${JSON.stringify(bigStdin)}, ${langTimeoutMs}, false)`);
      const ole = await evalJs(cdp, `window.__bench.runCode(${JSON.stringify(lang)}, ${JSON.stringify(oleCode[lang])}, "", ${langTimeoutMs}, false)`);
      const cancel = await evalJs(cdp, `window.__bench.cancelLoop(${JSON.stringify(lang)}, ${JSON.stringify(loopCode[lang])}, "", ${langTimeoutMs})`);
      runtimeMetrics[lang] = {
        init_ms: round2(initRes.initMs),
        first_compile_ms: round2(cold.compileMs || 0),
        first_run_ms: round2(cold.runMs || 0),
        first_total_ms: round2(cold.durationMs || 0),
        warm_compile_ms: round2(warm.compileMs || 0),
        warm_cached_compile: Boolean(warm.cachedCompile),
        warm_run_ms: round2(warm.runMs || 0),
        large_8k_stdin_bytes: Buffer.byteLength(bigStdin, 'utf8'),
        large_8k_status: large.status,
        large_8k_ok: large.status === 'OK' && large.stdout.trim() === '8000',
        large_8k_run_ms: round2(large.runMs || 0),
        wasm_memory_bytes: large.wasmMemoryBytes ?? null,
        wasm_mem_max_bytes: large.memDeclaration?.maxBytes ?? null,
        output_limit_status: ole.status,
        output_limit_bytes: ole.stdoutBytes,
        output_limit_truncated: Boolean(ole.truncated),
        cancel_ack_ms: round2(cancel.cancelAckMs),
        cancel_type: cancel.type,
        error_sample: ole.errorCode || large.errorCode || null,
      };
      console.log(`  ${lang}: init=${runtimeMetrics[lang].init_ms}ms compile=${runtimeMetrics[lang].first_compile_ms}ms warmRun=${runtimeMetrics[lang].warm_run_ms}ms large8k=${runtimeMetrics[lang].large_8k_run_ms}ms ole=${ole.status}(${ole.stdoutBytes}B) cancel=${runtimeMetrics[lang].cancel_ack_ms}ms(${cancel.type})`);
    }

    const report = {
      schema_version: '1.0',
      generated_at: new Date().toISOString(),
      browser: BROWSER,
      browser_version: browserVersion,
      platform: `${os.platform()} ${os.release()} (${os.arch()})`,
      cpu_model: os.cpus()[0]?.model || 'unknown',
      lis_complexity_benchmark: lisReport,
      other_algorithmic_workloads: otherWorkloads,
      runtime_resource_profile: runtimeMetrics,
    };
    fs.mkdirSync(path.dirname(OUT_PATH), { recursive: true });
    fs.writeFileSync(OUT_PATH, JSON.stringify(report, null, 2) + '\n', 'utf8');
    console.log(`WROTE ${OUT_PATH}`);
  } catch (err) {
    exitCode = 1;
    console.error('FATAL:', err);
  } finally {
    if (cdp) cdp.close();
    if (browserProc) { try { browserProc.kill(); } catch (_) {} }
    try { runnerProc.kill(); } catch (_) {}
    try { parentServer.close(); } catch (_) {}
    if (tmpProfile) { try { fs.rmSync(tmpProfile, { recursive: true, force: true }); } catch (_) {} }
    process.exit(exitCode);
  }
}

main();
