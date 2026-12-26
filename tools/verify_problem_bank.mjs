/**
 * tools/verify_problem_bank.mjs
 *
 * Authoritative cross-language browser-runtime verification harness (Phase 5E).
 *
 * Executes ALL 48 reference implementations (12 problems x 4 languages) against
 * ALL curated public test cases (7 per problem = 336 real browser executions)
 * inside the ACTUAL isolated cross-origin `browser_runner/` iframes using the
 * production `static/js/practice_tests.js` and `practice_comparators.js` modules.
 *
 * Also executes mutation probes from `data/coding_verification/mutation_probes.json`
 * to confirm curated tests catch representative algorithmic defects.
 *
 * Usage:
 *   node tools/verify_problem_bank.mjs                  # Chrome full (336 + mutations)
 *   QA_BROWSER=edge QA_MODE=smoke node tools/verify_problem_bank.mjs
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

const PROB_DIR = path.join(REPO_ROOT, 'data', 'coding_problems');
const SOL_DIR = path.join(REPO_ROOT, 'data', 'coding_solutions');
const VER_DIR = path.join(REPO_ROOT, 'data', 'coding_verification');
const JS_DIR = path.join(REPO_ROOT, 'static', 'js');

const BROWSER = process.env.QA_BROWSER || 'chrome';
const MODE = process.env.QA_MODE || 'full'; // 'full' | 'smoke'
const BROWSER_EXE = BROWSER === 'edge'
  ? 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe'
  : 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';

const PARENT_PORT = BROWSER === 'edge' ? 5059 : 5058;
const RUNNER_PORT = 8766;
const CDP_PORT = BROWSER === 'edge' ? 9465 : 9464;
const PARENT_ORIGIN = `http://127.0.0.1:${PARENT_PORT}`;
const RUNNER_ORIGIN = `http://localhost:${RUNNER_PORT}`;

const EXT_BY_LANG = {
  javascript: 'solution.js',
  python: 'solution.py',
  cpp: 'solution.cpp',
  java: 'Main.java',
};
const RUNNER_PAGE = {
  javascript: '/js.html',
  python: '/py.html',
  cpp: '/cpp.html',
  java: '/java.html',
};
const TIMEOUT_BY_LANG = {
  javascript: 3000,
  python: 3000,
  cpp: 5000,
  java: 5000,
};

function sleep(ms) { return new Promise((r) => setTimeout(r, ms)); }

function startParentServer() {
  const html = `<!doctype html>
<html><head><meta charset="utf-8"><title>Phase 5E Verifier</title></head>
<body><div id="host"></div>
<script type="module">
import { classifyTestResult } from '/static/js/practice_tests.js';

const RUNNER_ORIGIN = ${JSON.stringify(RUNNER_ORIGIN)};
const RUNNER_PAGE = ${JSON.stringify(RUNNER_PAGE)};
let iframe = null;
let curLang = null;
let ready = false;
let readyPromise = null;
let pending = new Map();

function ensureFrame(lang) {
  if (iframe && curLang === lang && readyPromise) return readyPromise;
  if (iframe && iframe.parentNode) iframe.parentNode.removeChild(iframe);
  curLang = lang;
  ready = false;
  pending.clear();
  iframe = document.createElement('iframe');
  iframe.setAttribute('sandbox', 'allow-scripts allow-same-origin');
  iframe.setAttribute('referrerpolicy', 'no-referrer');
  iframe.style.width = '1px'; iframe.style.height = '1px'; iframe.style.border = '0';
  readyPromise = new Promise((resolve, reject) => {
    const t = setTimeout(() => reject(new Error('RUNNER_READY timeout for ' + lang)), 45000);
    window.__onFrameReady = () => { clearTimeout(t); ready = true; resolve(); };
  });
  iframe.src = RUNNER_ORIGIN + RUNNER_PAGE[lang] + '?parentOrigin=' + encodeURIComponent(window.location.origin);
  document.getElementById('host').appendChild(iframe);
  return readyPromise;
}

window.addEventListener('message', (ev) => {
  if (ev.origin !== RUNNER_ORIGIN || !iframe || ev.source !== iframe.contentWindow) return;
  const msg = ev.data;
  if (!msg || typeof msg !== 'object') return;
  if (msg.type === 'RUNNER_READY') {
    if (window.__onFrameReady) { const fn = window.__onFrameReady; window.__onFrameReady = null; fn(); }
    if (pending.has(msg.jobId)) { const p = pending.get(msg.jobId); pending.delete(msg.jobId); p.resolve(msg); }
    return;
  }
  if (msg.jobId && pending.has(msg.jobId)) {
    if (msg.type === 'RUN_COMPLETED' || msg.type === 'RUN_ERROR' || msg.type === 'RUN_TIMEOUT' || msg.type === 'RUN_CANCEL') {
      const p = pending.get(msg.jobId);
      pending.delete(msg.jobId);
      p.resolve(msg);
    }
  }
});

let seq = 1;
async function initLang(lang) {
  await ensureFrame(lang);
  if (lang === 'javascript') return { ok: true };
  const jobId = 'init_' + lang + '_' + (seq++);
  return new Promise((resolve) => {
    const timer = setTimeout(() => { pending.delete(jobId); resolve({ type: 'RUN_TIMEOUT', errorCode: 'INIT_TIMEOUT' }); }, 60000);
    pending.set(jobId, { resolve: (m) => { clearTimeout(timer); resolve(m); } });
    iframe.contentWindow.postMessage({ protocolVersion: '1.0', type: 'INIT_RUNTIME', jobId, language: lang }, RUNNER_ORIGIN);
  });
}

async function runCase(lang, code, testCase, timeoutMs) {
  await ensureFrame(lang);
  const jobId = 'ver_' + lang + '_' + (seq++);
  const req = {
    protocolVersion: '1.0',
    type: 'RUN_REQUEST',
    jobId,
    language: lang,
    code,
    stdin: testCase.stdin,
    timeoutMs,
    maxStdoutBytes: 65536,
    maxStderrBytes: 65536,
  };
  if (lang === 'cpp') req.maxWasmMemoryBytes = 128 * 1024 * 1024;
  if (lang === 'javascript') req.isolateGlobal = true;
  const raw = await new Promise((resolve) => {
    const timer = setTimeout(() => { pending.delete(jobId); resolve({ type: 'RUN_TIMEOUT', status: 'TIME_LIMIT_EXCEEDED', stderr: 'Verifier watchdog' }); }, 65000);
    pending.set(jobId, { resolve: (m) => { clearTimeout(timer); resolve(m); } });
    iframe.contentWindow.postMessage(req, RUNNER_ORIGIN);
  });
  return classifyTestResult(raw, testCase);
}

window.__verifier = { initLang, runCase };
</script></body></html>`;

  const server = http.createServer((req, res) => {
    const urlPath = (req.url || '/').split('?')[0];
    if (urlPath === '/' || urlPath === '/index.html') {
      res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
      res.end(html);
      return;
    }
    if (urlPath === '/static/js/practice_tests.js' || urlPath === '/static/js/practice_comparators.js') {
      const target = path.join(JS_DIR, path.basename(urlPath));
      res.writeHead(200, { 'Content-Type': 'text/javascript; charset=utf-8' });
      res.end(fs.readFileSync(target));
      return;
    }
    res.writeHead(404);
    res.end('Not found');
  });

  return new Promise((resolve) => {
    server.listen(PARENT_PORT, '127.0.0.1', () => resolve(server));
  });
}

async function waitForHttp(url, timeoutMs = 15000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const r = await fetch(url);
      if (r.ok || r.status === 404) return;
    } catch (_) {}
    await sleep(200);
  }
  throw new Error(`Timed out waiting for ${url}`);
}

async function launchBrowser(userDataDir) {
  const proc = spawn(BROWSER_EXE, [
    '--headless=new', '--disable-gpu', '--no-sandbox', '--disable-dev-shm-usage',
    `--remote-debugging-port=${CDP_PORT}`,
    `--user-data-dir=${userDataDir}`, 'about:blank',
  ], { stdio: 'ignore' });
  const deadline = Date.now() + 15000;
  while (Date.now() < deadline) {
    try {
      const r = await fetch(`http://127.0.0.1:${CDP_PORT}/json/list`);
      if (r.ok) {
        const page = (await r.json()).find((t) => t.type === 'page');
        if (page) return { proc, page };
      }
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
      const { resolve, reject } = pending.get(m.id);
      pending.delete(m.id);
      if (m.error) reject(new Error(m.error.message));
      else resolve(m.result);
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
  if (r.exceptionDetails) {
    const desc = r.exceptionDetails.exception?.description || r.exceptionDetails.text;
    throw new Error(desc || 'Runtime.evaluate error');
  }
  return r.result ? r.result.value : undefined;
}

function toJsPracticeCase(tc) {
  const out = {
    schemaVersion: '1.0',
    testCaseId: tc.test_case_id,
    name: tc.name,
    stdin: tc.stdin,
    expectedStdout: tc.expected_stdout,
    comparisonMode: tc.comparison_mode,
    provenance: 'curated_verified',
  };
  if (tc.comparison_mode === 'floating_point' && tc.comparator_options) out.comparatorOptions = tc.comparator_options;
  if (tc.description) out.description = tc.description;
  return out;
}

async function main() {
  const manifest = JSON.parse(fs.readFileSync(path.join(PROB_DIR, 'manifest.json'), 'utf8'));
  const specs = manifest.problems.map((e) => JSON.parse(fs.readFileSync(path.join(PROB_DIR, e.filename), 'utf8')));
  const specMap = new Map(specs.map((s) => [s.problem_id, s]));

  // In smoke mode (Edge), run representative Easy + Medium + Hard problems across all 4 languages
  const targetSpecs = MODE === 'smoke'
    ? ['p01-running-total', 'p07-subarrays-target-sum', 'p11-shortest-binary-grid'].map((id) => specMap.get(id))
    : specs;

  const parentServer = await startParentServer();
  const runnerProc = spawn('node', [path.join(REPO_ROOT, 'browser_runner', 'serve_local.mjs')], {
    env: { ...process.env, ACE_PARENT_ORIGINS: PARENT_ORIGIN },
    stdio: ['ignore', 'pipe', 'pipe'],
  });

  let tmpProfile = null;
  let browserProc = null;
  let cdp = null;
  let exitCode = 0;

  try {
    await waitForHttp(`${RUNNER_ORIGIN}/index.html`, 15000);
    tmpProfile = fs.mkdtempSync(path.join(os.tmpdir(), `ace_p5e_${BROWSER}_`));
    const launched = await launchBrowser(tmpProfile);
    browserProc = launched.proc;
    cdp = createCdp(launched.page.webSocketDebuggerUrl);
    await cdp.ready();
    await cdp.send('Page.enable');
    await cdp.send('Runtime.enable');
    await cdp.send('Page.navigate', { url: `${PARENT_ORIGIN}/` });
    await sleep(400);

    const browserVersion = (await cdp.send('Browser.getVersion')).product;
    const languages = ['javascript', 'python', 'cpp', 'java'];
    const matrix = {};
    for (const s of targetSpecs) matrix[s.problem_id] = {};

    let totalExecutions = 0;
    let totalPassed = 0;
    const failures = [];

    for (const lang of languages) {
      console.log(`[${BROWSER}] Initializing ${lang} browser runtime...`);
      await evalJs(cdp, `window.__verifier.initLang(${JSON.stringify(lang)})`);

      for (const spec of targetSpecs) {
        const pid = spec.problem_id;
        const codePath = path.join(SOL_DIR, pid, EXT_BY_LANG[lang]);
        const code = fs.readFileSync(codePath, 'utf8');
        const caseResults = [];
        let passedCount = 0;
        let maxDurationMs = 0;
        let totalDurationMs = 0;

        for (const tc of spec.public_tests) {
          const jsCase = toJsPracticeCase(tc);
          const res = await evalJs(
            cdp,
            `window.__verifier.runCase(${JSON.stringify(lang)}, ${JSON.stringify(code)}, ${JSON.stringify(jsCase)}, ${TIMEOUT_BY_LANG[lang]})`
          );
          totalExecutions++;
          const ok = res.status === 'PASSED' && res.exitCode === 0 && !res.truncated;
          if (ok) {
            passedCount++;
            totalPassed++;
          } else {
            failures.push({
              problem_id: pid,
              language: lang,
              test_case_id: tc.test_case_id,
              status: res.status,
              exitCode: res.exitCode,
              truncated: res.truncated,
              expectedPreview: tc.expected_stdout.slice(0, 120),
              actualPreview: String(res.actualStdout || '').slice(0, 120),
              stderrPreview: String(res.stderr || '').slice(0, 200),
            });
          }
          const d = Number(res.durationMs || 0);
          if (d > maxDurationMs) maxDurationMs = d;
          totalDurationMs += d;
          caseResults.push({
            test_case_id: tc.test_case_id,
            status: res.status,
            exitCode: res.exitCode,
            truncated: res.truncated,
            durationMs: Math.round(d),
            cachedCompile: Boolean(res.cachedCompile),
          });
        }

        matrix[pid][lang] = {
          passed: passedCount,
          total: spec.public_tests.length,
          all_passed: passedCount === spec.public_tests.length,
          max_duration_ms: Math.round(maxDurationMs),
          total_duration_ms: Math.round(totalDurationMs),
          cases: caseResults,
        };
        const mark = passedCount === spec.public_tests.length ? 'OK' : 'FAIL';
        console.log(`  [${lang}] ${pid}: ${passedCount}/${spec.public_tests.length} ${mark} (${Math.round(totalDurationMs)}ms)`);
      }
    }

    // Mutation probes (full mode only, executed inside real JS browser Worker)
    let mutationSummary = null;
    if (MODE === 'full') {
      const mutFile = JSON.parse(fs.readFileSync(path.join(VER_DIR, 'mutation_probes.json'), 'utf8'));
      const mutResults = [];
      let killed = 0;
      for (const probe of mutFile.probes) {
        const spec = specMap.get(probe.problem_id);
        let caughtBy = [];
        for (const tc of spec.public_tests) {
          const jsCase = toJsPracticeCase(tc);
          const res = await evalJs(
            cdp,
            `window.__verifier.runCase(${JSON.stringify(probe.language)}, ${JSON.stringify(probe.code)}, ${JSON.stringify(jsCase)}, 3000)`
          );
          if (res.status !== 'PASSED') {
            caughtBy.push({ test_case_id: tc.test_case_id, status: res.status });
          }
        }
        const isKilled = caughtBy.length > 0;
        if (isKilled) killed++;
        mutResults.push({
          probe_id: probe.probe_id,
          problem_id: probe.problem_id,
          bug_class: probe.bug_class,
          killed: isKilled,
          caught_by: caughtBy,
        });
        console.log(`  [MUT] ${probe.probe_id}: ${isKilled ? 'KILLED' : 'SURVIVED'} (${caughtBy.length} tests failed)`);
      }
      mutationSummary = {
        total_probes: mutFile.probes.length,
        killed,
        survived: mutFile.probes.length - killed,
        results: mutResults,
      };
    }

    const report = {
      schema_version: '1.0',
      catalogue_version: manifest.catalogue_version,
      mode: MODE,
      browser: BROWSER,
      browser_version: browserVersion,
      verified_at: new Date().toISOString(),
      execution_environment: 'browser_runner isolated cross-origin iframes (real Web Workers)',
      total_problems_checked: targetSpecs.length,
      total_reference_solutions: targetSpecs.length * languages.length,
      total_executions: totalExecutions,
      total_passed: totalPassed,
      total_failed: failures.length,
      all_passed: failures.length === 0,
      failures,
      matrix,
      mutations: mutationSummary,
    };

    const outName = MODE === 'smoke' ? 'verification_edge_smoke_v1.json' : 'verification_report_v1.json';
    const outPath = path.join(VER_DIR, outName);
    fs.mkdirSync(VER_DIR, { recursive: true });
    fs.writeFileSync(outPath, JSON.stringify(report, null, 2) + '\n', 'utf8');
    console.log(`WROTE ${outPath}: ${totalPassed}/${totalExecutions} passed, ${failures.length} failures.`);
    if (failures.length > 0 || (mutationSummary && mutationSummary.survived > 0)) {
      exitCode = 1;
    }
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
