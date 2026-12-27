/**
 * AceInterview Browser Runner — Shared Cross-Origin Protocol Controller (v1.0)
 *
 * Mounted inside a strictly separate origin iframe (js.html, py.html, cpp.html, java.html).
 * Enforces:
 *   - Explicit ?parentOrigin=<origin> allowlist (never '*', never 'null')
 *   - ancestorOrigins check when supported by the browser
 *   - event.origin and event.source === window.parent verification
 *   - Exact message schema, field types, unknown-key rejection, payload size caps
 *   - Concurrency = 1 with opaque jobId stale-message rejection
 *   - External init / compile / execution timers terminating Workers immediately
 *   - Immediate RUN_CANCEL termination
 */

import { adaptJavaSourceForTeaVM, buildAceCompatJavaSource } from './compat/ace_java_compat.js';

const PROTOCOL_VERSION = '1.0';
const MAX_MESSAGE_BYTES = 524288; // 512 KiB
const MAX_CODE_CHARS = 10000;
const MAX_INPUT_CHARS = 262144;
const MAX_OUTPUT_BYTES = 65536;
const MAX_CPP_MEMORY_BYTES = 128 * 1024 * 1024;
const INIT_TIMEOUT_MS = 45000;
const COMPILE_TIMEOUT_MS = 30000;

const EXEC_TIMEOUT_LIMITS_MS = Object.freeze({
  javascript: 3000,
  python: 3000,
  cpp: 5000,
  java: 5000,
});

const ALLOWED_LANGUAGES = new Set(['javascript', 'python', 'cpp', 'java']);
const JOB_ID_RE = /^[A-Za-z0-9_-]{8,64}$/;
const ORIGIN_RE = /^https?:\/\/[A-Za-z0-9.-]+(?::\d{1,5})?$/;

const ALLOWED_INBOUND_KEYS = Object.freeze({
  INIT_RUNTIME: new Set(['protocolVersion', 'type', 'jobId', 'language']),
  RUN_CANCEL: new Set(['protocolVersion', 'type', 'jobId', 'language']),
  RUN_REQUEST: new Set([
    'protocolVersion',
    'type',
    'jobId',
    'language',
    'code',
    'stdin',
    'timeoutMs',
    'maxStdoutBytes',
    'maxStderrBytes',
    'maxWasmMemoryBytes',
    'isolateGlobal',
  ]),
});

const LANG = document.body.dataset.lang || '';
const statusEl = document.getElementById('runner-status');

function setStatus(text) {
  if (statusEl) statusEl.textContent = text;
}

function parseTrustedParentOrigin() {
  const params = new URLSearchParams(window.location.search);
  const raw = params.get('parentOrigin') || '';
  if (!ORIGIN_RE.test(raw)) return null;
  let parsed;
  try {
    parsed = new URL(raw);
  } catch (_) {
    return null;
  }
  if (parsed.origin !== raw) return null;
  if (parsed.origin === window.location.origin) {
    // Refuse same-origin embedding: runner must run on a separate origin.
    return null;
  }
  if (window.location.ancestorOrigins && window.location.ancestorOrigins.length > 0) {
    if (window.location.ancestorOrigins[0] !== parsed.origin) {
      return null;
    }
  }
  return parsed.origin;
}

const PARENT_ORIGIN = parseTrustedParentOrigin();

function sendToParent(payload) {
  if (!PARENT_ORIGIN || window.parent === window) return;
  window.parent.postMessage(
    {
      protocolVersion: PROTOCOL_VERSION,
      ...payload,
    },
    PARENT_ORIGIN
  );
}

function hasOnlyAllowedKeys(obj, allowedSet) {
  const keys = Object.keys(obj);
  for (let i = 0; i < keys.length; i++) {
    if (!allowedSet.has(keys[i])) return keys[i];
  }
  return null;
}

function validateInbound(event) {
  if (!PARENT_ORIGIN) return { ok: false, errorCode: 'UNTRUSTED_PARENT', message: 'Runner parentOrigin missing or invalid.' };
  if (event.origin !== PARENT_ORIGIN) return { ok: false, errorCode: 'BAD_ORIGIN', message: 'Origin mismatch.' };
  if (event.source !== window.parent) return { ok: false, errorCode: 'BAD_SOURCE', message: 'Source window mismatch.' };

  const msg = event.data;
  if (!msg || typeof msg !== 'object' || Array.isArray(msg)) {
    return { ok: false, errorCode: 'INVALID_SCHEMA', message: 'Message must be a plain object.' };
  }

  let serializedLen = 0;
  try {
    serializedLen = new TextEncoder().encode(JSON.stringify(msg)).byteLength;
  } catch (_) {
    return { ok: false, errorCode: 'INVALID_SCHEMA', message: 'Message is not serializable.' };
  }
  if (serializedLen > MAX_MESSAGE_BYTES) {
    return { ok: false, errorCode: 'PAYLOAD_TOO_LARGE', message: `Message exceeds ${MAX_MESSAGE_BYTES} bytes.` };
  }

  if (msg.protocolVersion !== PROTOCOL_VERSION) {
    return { ok: false, errorCode: 'PROTOCOL_MISMATCH', message: `Unsupported protocolVersion: ${String(msg.protocolVersion)}` };
  }
  const type = msg.type;
  if (typeof type !== 'string' || !Object.prototype.hasOwnProperty.call(ALLOWED_INBOUND_KEYS, type)) {
    return { ok: false, errorCode: 'UNKNOWN_TYPE', message: `Unsupported message type: ${String(type)}` };
  }
  const badKey = hasOnlyAllowedKeys(msg, ALLOWED_INBOUND_KEYS[type]);
  if (badKey !== null) {
    return { ok: false, errorCode: 'UNKNOWN_FIELD', message: `Unexpected field: ${badKey}` };
  }
  if (typeof msg.jobId !== 'string' || !JOB_ID_RE.test(msg.jobId)) {
    return { ok: false, errorCode: 'INVALID_JOB_ID', message: 'Invalid jobId format.' };
  }
  if (msg.language !== LANG || !ALLOWED_LANGUAGES.has(msg.language)) {
    return { ok: false, errorCode: 'LANGUAGE_MISMATCH', message: `Runner only accepts language=${LANG}.` };
  }

  if (type === 'RUN_REQUEST') {
    if (typeof msg.code !== 'string' || msg.code.length === 0 || msg.code.length > MAX_CODE_CHARS) {
      return { ok: false, errorCode: 'INVALID_CODE', message: `Source code must be 1..${MAX_CODE_CHARS} characters.` };
    }
    if (typeof msg.stdin !== 'string' || msg.stdin.length > MAX_INPUT_CHARS) {
      return { ok: false, errorCode: 'INVALID_STDIN', message: `stdin must be a string <= ${MAX_INPUT_CHARS} characters.` };
    }
    const maxExec = EXEC_TIMEOUT_LIMITS_MS[LANG];
    if (msg.timeoutMs !== undefined && (!Number.isInteger(msg.timeoutMs) || msg.timeoutMs < 100 || msg.timeoutMs > maxExec)) {
      return { ok: false, errorCode: 'INVALID_TIMEOUT', message: `timeoutMs must be an integer in [100, ${maxExec}].` };
    }
    if (msg.maxStdoutBytes !== undefined && (!Number.isInteger(msg.maxStdoutBytes) || msg.maxStdoutBytes < 64 || msg.maxStdoutBytes > MAX_OUTPUT_BYTES)) {
      return { ok: false, errorCode: 'INVALID_QUOTA', message: `maxStdoutBytes must be an integer in [64, ${MAX_OUTPUT_BYTES}].` };
    }
    if (msg.maxStderrBytes !== undefined && (!Number.isInteger(msg.maxStderrBytes) || msg.maxStderrBytes < 64 || msg.maxStderrBytes > MAX_OUTPUT_BYTES)) {
      return { ok: false, errorCode: 'INVALID_QUOTA', message: `maxStderrBytes must be an integer in [64, ${MAX_OUTPUT_BYTES}].` };
    }
    if (msg.maxWasmMemoryBytes !== undefined) {
      if (LANG !== 'cpp' || !Number.isInteger(msg.maxWasmMemoryBytes) || msg.maxWasmMemoryBytes < 65536 || msg.maxWasmMemoryBytes > MAX_CPP_MEMORY_BYTES) {
        return { ok: false, errorCode: 'INVALID_MEMORY_LIMIT', message: `maxWasmMemoryBytes is C++-only and must be in [65536, ${MAX_CPP_MEMORY_BYTES}].` };
      }
    }
    if (msg.isolateGlobal !== undefined && (LANG !== 'javascript' || typeof msg.isolateGlobal !== 'boolean')) {
      return { ok: false, errorCode: 'INVALID_ISOLATION_FLAG', message: 'isolateGlobal is JavaScript-only and must be a boolean.' };
    }
  }

  return { ok: true, msg };
}

// Runtime worker management
let primaryWorker = null;      // js-worker, py-worker, cpp-worker, or teavm-worker (compiler)
let javaExecWorker = null;     // teavm-exec-worker (fresh per Java run, always terminated)
let runtimeReady = LANG === 'javascript';
let runtimeVersion = LANG === 'javascript' ? 'Native Browser Web Worker' : LANG;
let activeJobId = null;
let activeJobStart = 0;
let activeTimer = null;
let activePhase = null; // 'loading_runtime' | 'compiling' | 'execution'
let activeTimeoutMs = 0;
let workerEpoch = 0;

function clearActiveTimer() {
  if (activeTimer !== null) {
    clearTimeout(activeTimer);
    activeTimer = null;
  }
}

function terminatePrimaryWorker() {
  workerEpoch++;
  if (primaryWorker) {
    try { primaryWorker.terminate(); } catch (_) {}
    primaryWorker = null;
  }
  if (LANG !== 'javascript') runtimeReady = false;
}

function terminateJavaExecWorker() {
  if (javaExecWorker) {
    try { javaExecWorker.terminate(); } catch (_) {}
    javaExecWorker = null;
  }
}

function finishJob() {
  clearActiveTimer();
  activeJobId = null;
  activePhase = null;
  activeTimeoutMs = 0;
  activeJobStart = 0;
}

function armTimer(jobId, phase, timeoutMs, onTimeout) {
  clearActiveTimer();
  activePhase = phase;
  activeTimeoutMs = timeoutMs;
  activeTimer = setTimeout(() => {
    if (activeJobId !== jobId) return;
    onTimeout();
  }, timeoutMs);
}

function createPrimaryWorker() {
  terminatePrimaryWorker();
  const epoch = workerEpoch;
  if (LANG === 'javascript') {
    primaryWorker = new Worker('./workers/js-worker.js');
  } else if (LANG === 'python') {
    primaryWorker = new Worker('./workers/py-worker.js');
  } else if (LANG === 'cpp') {
    primaryWorker = new Worker('./workers/cpp-worker.js');
  } else if (LANG === 'java') {
    primaryWorker = new Worker('./workers/teavm-worker.js', { type: 'module' });
  }
  primaryWorker._epoch = epoch;
  primaryWorker.onerror = (err) => {
    if (!primaryWorker || primaryWorker._epoch !== epoch) return;
    const jobId = activeJobId;
    const dur = jobId ? performance.now() - activeJobStart : 0;
    terminatePrimaryWorker();
    terminateJavaExecWorker();
    if (jobId) {
      finishJob();
      sendToParent({
        type: 'RUN_ERROR',
        jobId,
        language: LANG,
        errorCode: 'WORKER_CRASH',
        message: err.message || 'Runtime worker failed unexpectedly.',
        stderr: err.message || 'Runtime worker failed unexpectedly.',
        diagnostics: [],
        compileMs: 0,
        runMs: 0,
        durationMs: dur,
        exitCode: null,
      });
    }
  };
  return primaryWorker;
}

function handleInit(msg) {
  const { jobId } = msg;
  if (activeJobId) {
    sendToParent({
      type: 'RUN_ERROR', jobId, language: LANG, errorCode: 'BUSY',
      message: 'Another operation is already running.', stderr: '', diagnostics: [],
      compileMs: 0, runMs: 0, durationMs: 0, exitCode: null,
    });
    return;
  }
  if (runtimeReady) {
    setStatus(`${LANG} runtime ready (${runtimeVersion}).`);
    sendToParent({
      type: 'RUNNER_READY',
      jobId,
      language: LANG,
      runtimeReady: true,
      runtimeVersion,
      lazyLoaded: LANG !== 'javascript',
      selfHosted: true,
    });
    return;
  }
  activeJobId = jobId;
  activeJobStart = performance.now();
  setStatus(`Loading ${LANG} runtime assets...`);
  sendToParent({ type: 'RUN_STARTED', jobId, language: LANG, stage: 'loading_runtime' });

  const worker = (LANG === 'javascript' && msg.isolateGlobal === true)
    ? createPrimaryWorker()
    : (primaryWorker || createPrimaryWorker());
  const epoch = worker._epoch;

  armTimer(jobId, 'loading_runtime', INIT_TIMEOUT_MS, () => {
    const dur = performance.now() - activeJobStart;
    terminatePrimaryWorker();
    finishJob();
    setStatus(`${LANG} runtime load timed out.`);
    sendToParent({
      type: 'RUN_TIMEOUT', jobId, language: LANG, phase: 'compile',
      timeoutMs: INIT_TIMEOUT_MS, durationMs: dur,
      message: `Runtime initialization timed out after ${INIT_TIMEOUT_MS} ms.`,
    });
  });

  worker.onmessage = (ev) => {
    if (workerEpoch !== epoch || activeJobId !== jobId) return;
    const d = ev.data || {};
    if (d.type === 'ready') {
      runtimeReady = true;
      runtimeVersion = d.runtimeVersion || LANG;
      finishJob();
      setStatus(`${runtimeVersion} ready (self-hosted, ${Math.round(d.startupMs || 0)} ms).`);
      sendToParent({
        type: 'RUNNER_READY',
        jobId,
        language: LANG,
        runtimeReady: true,
        runtimeVersion,
        lazyLoaded: true,
        selfHosted: true,
      });
    } else if (d.type === 'init_error') {
      terminatePrimaryWorker();
      finishJob();
      setStatus(`${LANG} runtime failed to load.`);
      sendToParent({
        type: 'RUN_ERROR',
        jobId,
        language: LANG,
        errorCode: 'RUNTIME_INIT_ERROR',
        message: d.error || 'Failed to load runtime assets.',
        stderr: d.error || 'Failed to load runtime assets.',
        diagnostics: [],
        compileMs: 0,
        runMs: 0,
        durationMs: 0,
        exitCode: null,
      });
    }
  };
  worker.postMessage({ type: 'init', jobId });
}

function emitCompletedFromWorker(jobId, d, extra = {}) {
  const durationMs = extra.durationMs !== undefined ? extra.durationMs : (performance.now() - activeJobStart);
  sendToParent({
    type: 'RUN_OUTPUT',
    jobId,
    language: LANG,
    stdout: d.stdout || '',
    stderr: d.stderr || '',
    truncated: Boolean(d.truncated),
    stdoutBytes: d.stdoutBytes || 0,
    stderrBytes: d.stderrBytes || 0,
    stdoutDroppedBytes: d.stdoutDroppedBytes || 0,
    stderrDroppedBytes: d.stderrDroppedBytes || 0,
  });
  sendToParent({
    type: 'RUN_COMPLETED',
    jobId,
    language: LANG,
    status: d.status || 'OK',
    stdout: d.stdout || '',
    stderr: d.stderr || '',
    truncated: Boolean(d.truncated),
    stdoutBytes: d.stdoutBytes || 0,
    stderrBytes: d.stderrBytes || 0,
    stdoutDroppedBytes: d.stdoutDroppedBytes || 0,
    stderrDroppedBytes: d.stderrDroppedBytes || 0,
    compileMs: extra.compileMs ?? d.compileMs ?? 0,
    runMs: d.runMs ?? 0,
    durationMs,
    exitCode: d.exitCode !== undefined ? d.exitCode : null,
    diagnostics: extra.diagnostics || d.diagnostics || [],
    wasmMemoryBytes: d.wasmMemoryBytes ?? null,
    memDeclaration: d.memDeclaration ?? null,
    compatLayerUsed: extra.compatLayerUsed ?? false,
    cachedCompile: Boolean(extra.cachedCompile ?? d.cachedCompile),
  });
}

function handleTimeout(jobId, phase, timeoutMs, shouldTerminatePrimary) {
  const dur = performance.now() - activeJobStart;
  terminateJavaExecWorker();
  if (shouldTerminatePrimary) terminatePrimaryWorker();
  finishJob();
  setStatus(`${LANG} timed out during ${phase} (${timeoutMs} ms). Worker terminated.`);
  sendToParent({
    type: 'RUN_TIMEOUT',
    jobId,
    language: LANG,
    phase,
    timeoutMs,
    durationMs: dur,
    message: phase === 'compile'
      ? `Compilation exceeded timeout (${timeoutMs} ms); worker terminated.`
      : `Execution exceeded timeout (${timeoutMs} ms); worker terminated.`,
  });
}

function handleRun(msg) {
  const { jobId, code, stdin } = msg;
  if (activeJobId) {
    sendToParent({
      type: 'RUN_ERROR', jobId, language: LANG, errorCode: 'BUSY',
      message: 'Another execution is already in progress.', stderr: '', diagnostics: [],
      compileMs: 0, runMs: 0, durationMs: 0, exitCode: null,
    });
    return;
  }

  const execTimeoutMs = msg.timeoutMs || EXEC_TIMEOUT_LIMITS_MS[LANG];
  const maxStdoutBytes = msg.maxStdoutBytes || MAX_OUTPUT_BYTES;
  const maxStderrBytes = msg.maxStderrBytes || MAX_OUTPUT_BYTES;

  activeJobId = jobId;
  activeJobStart = performance.now();

  if (LANG === 'java') {
    runJava(msg, execTimeoutMs, maxStdoutBytes, maxStderrBytes);
    return;
  }

  const worker = (LANG === 'javascript' && msg.isolateGlobal === true)
    ? createPrimaryWorker()
    : (primaryWorker || createPrimaryWorker());
  const epoch = worker._epoch;

  const initialStage = LANG === 'javascript' ? 'running' : (runtimeReady ? 'compiling' : 'loading_runtime');
  const initialTimeout = LANG === 'javascript' ? execTimeoutMs : (runtimeReady ? COMPILE_TIMEOUT_MS : INIT_TIMEOUT_MS);
  const initialPhase = LANG === 'javascript' ? 'execution' : 'compile';

  sendToParent({ type: 'RUN_STARTED', jobId, language: LANG, stage: initialStage });
  setStatus(initialStage === 'running' ? `Running ${LANG}...` : `Preparing ${LANG} (${initialStage})...`);

  armTimer(jobId, initialPhase, initialTimeout, () => handleTimeout(jobId, activePhase || initialPhase, activeTimeoutMs || initialTimeout, true));

  worker.onmessage = (ev) => {
    if (workerEpoch !== epoch || activeJobId !== jobId) return;
    const d = ev.data || {};
    if (d.jobId && d.jobId !== jobId) return;

    if (d.type === 'stage') {
      if (d.stage === 'loading_runtime') {
        sendToParent({ type: 'RUN_STARTED', jobId, language: LANG, stage: 'loading_runtime' });
        armTimer(jobId, 'compile', INIT_TIMEOUT_MS, () => handleTimeout(jobId, 'compile', INIT_TIMEOUT_MS, true));
      } else if (d.stage === 'compiling') {
        runtimeReady = true;
        sendToParent({ type: 'RUN_STARTED', jobId, language: LANG, stage: 'compiling' });
        armTimer(jobId, 'compile', COMPILE_TIMEOUT_MS, () => handleTimeout(jobId, 'compile', COMPILE_TIMEOUT_MS, true));
      } else if (d.stage === 'running') {
        runtimeReady = true;
        sendToParent({ type: 'RUN_STARTED', jobId, language: LANG, stage: 'running' });
        armTimer(jobId, 'execution', execTimeoutMs, () => handleTimeout(jobId, 'execution', execTimeoutMs, true));
      }
      return;
    }

    if (d.type === 'result') {
      const durationMs = performance.now() - activeJobStart;
      finishJob();
      setStatus(`${LANG} finished (${d.status}, ${Math.round(d.runMs || 0)} ms run).`);
      emitCompletedFromWorker(jobId, d, { durationMs });
    }
  };

  const payload = {
    type: 'run',
    jobId,
    code,
    stdin,
    maxStdoutBytes,
    maxStderrBytes,
  };
  if (LANG === 'cpp' && msg.maxWasmMemoryBytes) {
    payload.maxWasmMemoryBytes = msg.maxWasmMemoryBytes;
  }
  worker.postMessage(payload);
}

function runJava(msg, execTimeoutMs, maxStdoutBytes, maxStderrBytes) {
  const { jobId, code, stdin } = msg;
  const compiler = primaryWorker || createPrimaryWorker();
  const epoch = compiler._epoch;

  const initialStage = runtimeReady ? 'compiling' : 'loading_runtime';
  const initialTimeout = runtimeReady ? COMPILE_TIMEOUT_MS : INIT_TIMEOUT_MS;
  sendToParent({ type: 'RUN_STARTED', jobId, language: 'java', stage: initialStage });
  setStatus(runtimeReady ? 'Compiling Java with TeaVM-Javac...' : 'Loading TeaVM-Javac compiler...');

  armTimer(jobId, 'compile', initialTimeout, () => handleTimeout(jobId, 'compile', initialTimeout, true));

  const srcFiles = [
    { name: 'Main.java', content: adaptJavaSourceForTeaVM(code) },
    { name: '__AceCompat.java', content: buildAceCompatJavaSource(stdin) },
  ];

  compiler.onmessage = (ev) => {
    if (workerEpoch !== epoch || activeJobId !== jobId) return;
    const d = ev.data || {};
    if (d.jobId && d.jobId !== jobId) return;

    if (d.type === 'stage') {
      if (d.stage === 'loading_runtime') {
        sendToParent({ type: 'RUN_STARTED', jobId, language: 'java', stage: 'loading_runtime' });
        armTimer(jobId, 'compile', INIT_TIMEOUT_MS, () => handleTimeout(jobId, 'compile', INIT_TIMEOUT_MS, true));
      } else if (d.stage === 'compiling') {
        runtimeReady = true;
        sendToParent({ type: 'RUN_STARTED', jobId, language: 'java', stage: 'compiling' });
        armTimer(jobId, 'compile', COMPILE_TIMEOUT_MS, () => handleTimeout(jobId, 'compile', COMPILE_TIMEOUT_MS, true));
      }
      return;
    }

    if (d.type !== 'compiled') return;
    runtimeReady = true;
    const totalCompileMs = (d.javacMs || 0) + (d.wasmGenMs || 0);
    if (!d.successful || !d.wasm) {
      const durationMs = performance.now() - activeJobStart;
      finishJob();
      const diagText = (d.diagnostics || [])
        .map((item) => `${item.type}/${item.severity} ${item.fileName || ''}:${item.lineNumber >= 0 ? item.lineNumber : ''}${item.columnNumber >= 0 ? ':' + item.columnNumber : ''} ${item.message}`)
        .join('\n');
      setStatus('Java compilation failed.');
      emitCompletedFromWorker(jobId, {
        status: 'COMPILATION_ERROR',
        stdout: '',
        stderr: diagText || 'Compilation failed.',
        stdoutBytes: 0,
        stderrBytes: new TextEncoder().encode(diagText || 'Compilation failed.').byteLength,
        truncated: false,
        runMs: 0,
        exitCode: null,
      }, { durationMs, compileMs: totalCompileMs, diagnostics: d.diagnostics || [], compatLayerUsed: true });
      return;
    }

    // Spawn dedicated fresh execution worker for Java Wasm-GC binary
    terminateJavaExecWorker();
    const execWorker = new Worker('./workers/teavm-exec-worker.js', { type: 'module' });
    javaExecWorker = execWorker;
    sendToParent({ type: 'RUN_STARTED', jobId, language: 'java', stage: 'running' });
    setStatus('Executing compiled Java WebAssembly...');
    armTimer(jobId, 'execution', execTimeoutMs, () => handleTimeout(jobId, 'execution', execTimeoutMs, false));

    execWorker.onmessage = (xe) => {
      if (activeJobId !== jobId || javaExecWorker !== execWorker) return;
      const xd = xe.data || {};
      if (xd.type !== 'exec_result' || xd.jobId !== jobId) return;
      const durationMs = performance.now() - activeJobStart;
      terminateJavaExecWorker();
      finishJob();
      setStatus(`Java finished (${xd.status}, ${Math.round(xd.runMs || 0)} ms run).`);
      emitCompletedFromWorker(jobId, xd, {
        durationMs,
        compileMs: totalCompileMs,
        diagnostics: d.diagnostics || [],
        compatLayerUsed: true,
        cachedCompile: Boolean(d.cachedCompile),
      });
    };
    execWorker.onerror = (err) => {
      if (activeJobId !== jobId || javaExecWorker !== execWorker) return;
      const durationMs = performance.now() - activeJobStart;
      terminateJavaExecWorker();
      finishJob();
      emitCompletedFromWorker(jobId, {
        status: 'RUNTIME_ERROR',
        stdout: '',
        stderr: err.message || 'Java execution worker crashed.',
        stdoutBytes: 0,
        stderrBytes: 0,
        truncated: false,
        runMs: 0,
        exitCode: 1,
      }, { durationMs, compileMs: totalCompileMs, diagnostics: d.diagnostics || [], compatLayerUsed: true });
    };
    execWorker.postMessage({ type: 'exec', jobId, wasm: d.wasm, maxStdoutBytes, maxStderrBytes }, [d.wasm]);
  };

  compiler.postMessage({ type: 'compile', jobId, files: srcFiles, mainClass: 'Main' });
}

function handleCancel(msg) {
  const { jobId } = msg;
  if (!activeJobId || activeJobId !== jobId) {
    // Stale or unknown cancel ignored safely.
    return;
  }
  const dur = performance.now() - activeJobStart;
  const wasCompilePhase = activePhase !== 'execution';
  terminateJavaExecWorker();
  if (LANG !== 'java' || wasCompilePhase) {
    terminatePrimaryWorker();
  }
  finishJob();
  setStatus(`${LANG} execution cancelled.`);
  sendToParent({
    type: 'RUN_CANCEL',
    jobId,
    language: LANG,
    durationMs: dur,
    message: 'Execution cancelled by user.',
  });
}

window.addEventListener('message', (event) => {
  const result = validateInbound(event);
  if (!result.ok) {
    // Reply only if event.origin matches our trusted parent and event.source is parent;
    // never broadcast errors to untrusted origins.
    if (PARENT_ORIGIN && event.origin === PARENT_ORIGIN && event.source === window.parent) {
      const candidateJobId = (event.data && typeof event.data === 'object' && typeof event.data.jobId === 'string' && JOB_ID_RE.test(event.data.jobId))
        ? event.data.jobId
        : 'invalid0';
      sendToParent({
        type: 'RUN_ERROR',
        jobId: candidateJobId,
        language: ALLOWED_LANGUAGES.has(LANG) ? LANG : 'unknown',
        errorCode: result.errorCode,
        message: result.message,
        stderr: result.message,
        diagnostics: [],
        compileMs: 0,
        runMs: 0,
        durationMs: 0,
        exitCode: null,
      });
    }
    return;
  }

  const { msg } = result;
  if (msg.type === 'INIT_RUNTIME') handleInit(msg);
  else if (msg.type === 'RUN_REQUEST') handleRun(msg);
  else if (msg.type === 'RUN_CANCEL') handleCancel(msg);
});

// Terminate active workers cleanly when iframe navigates away or tab closes.
function cleanupWorkersOnUnload() {
  terminateJavaExecWorker();
  terminatePrimaryWorker();
  finishJob();
}
window.addEventListener('pagehide', cleanupWorkersOnUnload);
window.addEventListener('beforeunload', cleanupWorkersOnUnload);

// Announce readiness strictly to validated parent origin (never '*')
if (PARENT_ORIGIN && ALLOWED_LANGUAGES.has(LANG)) {
  if (LANG === 'javascript') {
    createPrimaryWorker();
    setStatus('JavaScript runner ready (native Web Worker).');
  } else {
    setStatus(`${LANG} runner ready (lazy load on selection).`);
  }
  sendToParent({
    type: 'RUNNER_READY',
    jobId: null,
    language: LANG,
    runtimeReady,
    runtimeVersion,
    lazyLoaded: LANG !== 'javascript',
    selfHosted: true,
  });
} else {
  setStatus('Runner disabled: missing or untrusted parentOrigin.');
}
