'use strict';

// Self-hosted Pyodide 0.29.5 (MPL-2.0) — zero external CDN dependency.
// Relative to workers/py-worker.js -> ../assets/pyodide/
const PYODIDE_INDEX = new URL('../assets/pyodide/', self.location.href).href;
const MAX_OUTPUT_BYTES = 65536;
const MAX_CODE_CHARS = 10000;
const MAX_INPUT_CHARS = 262144;
const encoder = new TextEncoder();

let pyodidePromise = null;
let pyodideInstance = null;
const _origImportScripts = self.importScripts.bind(self);
let _networkDisabled = false;

class OutputLimitAbort extends Error {
  constructor(stream) {
    super(`ACE_OUTPUT_LIMIT_EXCEEDED:${stream}`);
    this.stream = stream;
  }
}

function disableNetworkPermanently() {
  if (_networkDisabled) return;
  _networkDisabled = true;
  const blocked = (name) => () => {
    throw new Error(`Network access blocked in Python sandbox (${name})`);
  };
  for (const api of ['fetch', 'XMLHttpRequest', 'WebSocket', 'EventSource', 'importScripts', 'Worker', 'SharedWorker', 'BroadcastChannel']) {
    try {
      Object.defineProperty(self, api, { value: blocked(api), writable: false, configurable: false });
    } catch (_) {}
  }
}

function makeBoundedByteBuffer(streamName, limitBytes) {
  const buf = new Uint8Array(limitBytes);
  let written = 0;
  let dropped = 0;
  let truncated = false;
  return {
    append(chunk) {
      const bytes = encoder.encode(String(chunk));
      if (bytes.byteLength === 0) return;
      const remaining = limitBytes - written;
      if (remaining <= 0) {
        truncated = true;
        dropped += bytes.byteLength;
        throw new OutputLimitAbort(streamName);
      }
      if (bytes.byteLength > remaining) {
        buf.set(bytes.subarray(0, remaining), written);
        written += remaining;
        dropped += bytes.byteLength - remaining;
        truncated = true;
        throw new OutputLimitAbort(streamName);
      }
      buf.set(bytes, written);
      written += bytes.byteLength;
    },
    get bytesWritten() { return written; },
    get droppedBytes() { return dropped; },
    get truncated() { return truncated; },
    getText() {
      return new TextDecoder('utf-8', { fatal: false, ignoreBOM: true }).decode(buf.subarray(0, written));
    },
  };
}

async function ensurePyodide() {
  if (pyodideInstance) return { pyodide: pyodideInstance, startupMs: 0 };
  if (!pyodidePromise) {
    const t0 = performance.now();
    pyodidePromise = (async () => {
      if (typeof loadPyodide !== 'function') {
        _origImportScripts(`${PYODIDE_INDEX}pyodide.js`);
      }
      const py = await loadPyodide({ indexURL: PYODIDE_INDEX });
      pyodideInstance = py;
      disableNetworkPermanently();
      return { pyodide: py, startupMs: performance.now() - t0 };
    })().catch((err) => {
      pyodidePromise = null;
      throw err;
    });
  }
  return pyodidePromise;
}

self.onmessage = async (event) => {
  const msg = event.data || {};
  if (msg.type === 'init') {
    try {
      const { startupMs } = await ensurePyodide();
      self.postMessage({
        type: 'ready',
        jobId: msg.jobId || null,
        lang: 'python',
        startupMs,
        runtimeVersion: `Pyodide ${pyodideInstance.version}`,
        selfHosted: true,
      });
    } catch (err) {
      self.postMessage({
        type: 'init_error',
        jobId: msg.jobId || null,
        lang: 'python',
        error: String(err && err.message ? err.message : err),
      });
    }
    return;
  }

  if (msg.type !== 'run') return;
  const { jobId, code, stdin, maxStdoutBytes, maxStderrBytes } = msg;
  const outLimit = Number.isInteger(maxStdoutBytes) && maxStdoutBytes > 0 ? Math.min(maxStdoutBytes, MAX_OUTPUT_BYTES) : MAX_OUTPUT_BYTES;
  const errLimit = Number.isInteger(maxStderrBytes) && maxStderrBytes > 0 ? Math.min(maxStderrBytes, MAX_OUTPUT_BYTES) : MAX_OUTPUT_BYTES;

  if (typeof code !== 'string' || code.length > MAX_CODE_CHARS) {
    self.postMessage({
      type: 'result', jobId, status: 'INVALID_REQUEST', stdout: '',
      stderr: `Source code missing or exceeds ${MAX_CODE_CHARS} characters.`,
      stdoutBytes: 0, stderrBytes: 0, stdoutDroppedBytes: 0, stderrDroppedBytes: 0,
      truncated: false, compileMs: 0, runMs: 0, exitCode: null,
    });
    return;
  }
  const inputText = typeof stdin === 'string' ? stdin : '';
  if (inputText.length > MAX_INPUT_CHARS) {
    self.postMessage({
      type: 'result', jobId, status: 'INVALID_REQUEST', stdout: '',
      stderr: `Input exceeds ${MAX_INPUT_CHARS} characters.`,
      stdoutBytes: 0, stderrBytes: 0, stdoutDroppedBytes: 0, stderrDroppedBytes: 0,
      truncated: false, compileMs: 0, runMs: 0, exitCode: null,
    });
    return;
  }

  try {
    if (!pyodideInstance) {
      self.postMessage({ type: 'stage', jobId, stage: 'loading_runtime' });
    }
    const { pyodide } = await ensurePyodide();
    const outBuf = makeBoundedByteBuffer('stdout', outLimit);
    const errBuf = makeBoundedByteBuffer('stderr', errLimit);

    const lines = inputText.length ? inputText.replace(/\r\n/g, '\n').split('\n') : [];
    if (lines.length && inputText.endsWith('\n')) lines.pop();
    let idx = 0;
    pyodide.setStdin({ stdin: () => (idx < lines.length ? lines[idx++] : null) });
    pyodide.setStdout({ batched: (s) => outBuf.append(s + '\n') });
    pyodide.setStderr({ batched: (s) => errBuf.append(s + '\n') });

    self.postMessage({ type: 'stage', jobId, stage: 'compiling' });
    const compileStart = performance.now();
    pyodide.globals.set('_ace_user_src', code);
    pyodide.globals.set('_ace_user_stdin', inputText);
    const syntaxResult = pyodide.runPython(`
import json
_ace_cache_hit = False
if globals().get("_ace_last_src") == _ace_user_src and globals().get("_ace_last_compiled") is not None:
    _ace_compiled = globals()["_ace_last_compiled"]
    _ace_cache_hit = True
    _ace_res = json.dumps({"ok": True, "cached": True})
else:
    try:
        _ace_compiled = compile(_ace_user_src, "<candidate.py>", "exec")
        _ace_last_src = _ace_user_src
        _ace_last_compiled = _ace_compiled
        _ace_res = json.dumps({"ok": True, "cached": False})
    except SyntaxError as _e:
        _ace_last_src = None
        _ace_last_compiled = None
        _ace_res = json.dumps({"ok": False, "error": f"SyntaxError: {_e.msg} (line {_e.lineno}, col {_e.offset})", "cached": False})
try:
    del _ace_user_src
except Exception:
    pass
_ace_res
`);
    const compileMs = performance.now() - compileStart;
    const parsedSyntax = JSON.parse(syntaxResult);
    const cachedCompile = Boolean(parsedSyntax.cached);
    if (!parsedSyntax.ok) {
      try { pyodide.globals.delete('_ace_user_stdin'); } catch (_) {}
      self.postMessage({
        type: 'result', jobId, status: 'COMPILATION_ERROR', stdout: '',
        stderr: parsedSyntax.error.slice(0, errLimit),
        stdoutBytes: 0, stderrBytes: Math.min(encoder.encode(parsedSyntax.error).byteLength, errLimit),
        stdoutDroppedBytes: 0, stderrDroppedBytes: 0,
        truncated: false, compileMs, runMs: 0, cachedCompile: false, exitCode: null,
      });
      return;
    }

    // Signal execution start so parent runner arms the hard execution timeout now.
    self.postMessage({ type: 'stage', jobId, stage: 'running' });

    const runStart = performance.now();
    let status = 'OK';
    let exitCode = 0;
    try {
      await pyodide.runPythonAsync(`
import io, sys
_ace_old_stdin = sys.stdin
_ace_old_argv = sys.argv
sys.stdin = io.StringIO(_ace_user_stdin)
sys.argv = ["<candidate.py>"]
_ace_ns = {"__name__": "__main__"}
try:
    exec(_ace_compiled, _ace_ns)
except SystemExit as _se:
    if _se.code not in (None, 0):
        raise RuntimeError(f"SystemExit: {_se.code}")
finally:
    sys.stdin = _ace_old_stdin
    sys.argv = _ace_old_argv
    del _ace_ns
    try:
        del _ace_user_stdin
    except Exception:
        pass
`);
    } catch (err) {
      if (outBuf.truncated || errBuf.truncated || String(err).includes('ACE_OUTPUT_LIMIT_EXCEEDED')) {
        status = 'OUTPUT_LIMIT_EXCEEDED';
        exitCode = null;
      } else {
        status = 'RUNTIME_ERROR';
        exitCode = 1;
        try { errBuf.append(String(err && err.message ? err.message : err) + '\n'); } catch (_) {}
      }
    }
    const runMs = performance.now() - runStart;
    if (status === 'OK' && (outBuf.truncated || errBuf.truncated)) {
      status = 'OUTPUT_LIMIT_EXCEEDED';
      exitCode = null;
    }

    self.postMessage({
      type: 'result',
      jobId,
      status,
      stdout: outBuf.getText(),
      stderr: errBuf.getText(),
      stdoutBytes: outBuf.bytesWritten,
      stderrBytes: errBuf.bytesWritten,
      stdoutDroppedBytes: outBuf.droppedBytes,
      stderrDroppedBytes: errBuf.droppedBytes,
      truncated: outBuf.truncated || errBuf.truncated,
      compileMs,
      runMs,
      cachedCompile,
      exitCode,
    });
  } catch (err) {
    self.postMessage({
      type: 'result', jobId, status: 'INTERNAL_ERROR', stdout: '',
      stderr: String(err && err.message ? err.message : err),
      stdoutBytes: 0, stderrBytes: 0, stdoutDroppedBytes: 0, stderrDroppedBytes: 0,
      truncated: false, compileMs: 0, runMs: 0, exitCode: null,
    });
  }
};
