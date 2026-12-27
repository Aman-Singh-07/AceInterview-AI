'use strict';

// Browser-local JavaScript execution worker (NOT Node.js).
// Supported input helpers: readline(), readAll(), STDIN.
// Hard caps: 10,000 source chars, 262,144 stdin chars, 65,536 UTF-8 bytes stdout/stderr.
const MAX_OUTPUT_BYTES = 65536;
const MAX_CODE_CHARS = 10000;
const MAX_INPUT_CHARS = 262144;
const encoder = new TextEncoder();

class OutputLimitAbort extends Error {
  constructor(stream) {
    super(`Output limit exceeded (${stream})`);
    this.stream = stream;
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

// Permanently block network, nested-worker, cross-tab, and script-loading globals before candidate code executes.
const _blockNet = (name) => () => {
  throw new Error(`Network access blocked in JavaScript sandbox (${name})`);
};
for (const api of ['fetch', 'XMLHttpRequest', 'WebSocket', 'EventSource', 'importScripts', 'Worker', 'SharedWorker', 'BroadcastChannel']) {
  try {
    Object.defineProperty(self, api, { value: _blockNet(api), writable: false, configurable: false });
  } catch (_) {}
}

self.onmessage = (event) => {
  const msg = event.data || {};
  if (msg.type !== 'run') return;

  const { jobId, code, stdin, maxStdoutBytes, maxStderrBytes } = msg;
  const outLimit = Number.isInteger(maxStdoutBytes) && maxStdoutBytes > 0 ? Math.min(maxStdoutBytes, MAX_OUTPUT_BYTES) : MAX_OUTPUT_BYTES;
  const errLimit = Number.isInteger(maxStderrBytes) && maxStderrBytes > 0 ? Math.min(maxStderrBytes, MAX_OUTPUT_BYTES) : MAX_OUTPUT_BYTES;

  if (typeof code !== 'string' || code.length > MAX_CODE_CHARS) {
    self.postMessage({
      type: 'result',
      jobId,
      status: 'INVALID_REQUEST',
      stdout: '',
      stderr: `Source code missing or exceeds ${MAX_CODE_CHARS} characters.`,
      stdoutBytes: 0,
      stderrBytes: 0,
      stdoutDroppedBytes: 0,
      stderrDroppedBytes: 0,
      truncated: false,
      compileMs: 0,
      runMs: 0,
      exitCode: null,
    });
    return;
  }

  const inputText = typeof stdin === 'string' ? stdin : '';
  if (inputText.length > MAX_INPUT_CHARS) {
    self.postMessage({
      type: 'result',
      jobId,
      status: 'INVALID_REQUEST',
      stdout: '',
      stderr: `Input exceeds ${MAX_INPUT_CHARS} characters.`,
      stdoutBytes: 0,
      stderrBytes: 0,
      stdoutDroppedBytes: 0,
      stderrDroppedBytes: 0,
      truncated: false,
      compileMs: 0,
      runMs: 0,
      exitCode: null,
    });
    return;
  }

  const outBuf = makeBoundedByteBuffer('stdout', outLimit);
  const errBuf = makeBoundedByteBuffer('stderr', errLimit);
  const lines = inputText.length ? inputText.replace(/\r\n/g, '\n').split('\n') : [];
  if (lines.length && inputText.endsWith('\n')) lines.pop();
  let lineIdx = 0;

  const readline = () => (lineIdx < lines.length ? lines[lineIdx++] : '');
  const readAll = () => inputText;

  const formatArgs = (args) =>
    args
      .map((a) => {
        if (typeof a === 'string') return a;
        try {
          return JSON.stringify(a);
        } catch (_) {
          return String(a);
        }
      })
      .join(' ');

  const sandboxConsole = {
    log: (...args) => outBuf.append(formatArgs(args) + '\n'),
    info: (...args) => outBuf.append(formatArgs(args) + '\n'),
    warn: (...args) => errBuf.append(formatArgs(args) + '\n'),
    error: (...args) => errBuf.append(formatArgs(args) + '\n'),
  };

  let fn;
  const compileStart = performance.now();
  try {
    fn = new Function(
      'console',
      'readline',
      'readAll',
      'STDIN',
      'process',
      'require',
      'fetch',
      'XMLHttpRequest',
      'WebSocket',
      'EventSource',
      'importScripts',
      'document',
      'window',
      'localStorage',
      'sessionStorage',
      'parent',
      `"use strict";\n${code}`
    );
  } catch (err) {
    const compileMs = performance.now() - compileStart;
    self.postMessage({
      type: 'result',
      jobId,
      status: 'COMPILATION_ERROR',
      stdout: '',
      stderr: String(err && err.stack ? err.stack : err).slice(0, errLimit),
      stdoutBytes: 0,
      stderrBytes: Math.min(encoder.encode(String(err && err.stack ? err.stack : err)).byteLength, errLimit),
      stdoutDroppedBytes: 0,
      stderrDroppedBytes: 0,
      truncated: false,
      compileMs,
      runMs: 0,
      exitCode: null,
    });
    return;
  }
  const compileMs = performance.now() - compileStart;

  self.postMessage({ type: 'stage', jobId, stage: 'running' });

  const runStart = performance.now();
  let status = 'OK';
  let exitCode = 0;
  try {
    fn(
      sandboxConsole,
      readline,
      readAll,
      inputText,
      undefined, // process (not Node.js)
      undefined, // require (not Node.js)
      _blockNet('fetch'),
      _blockNet('XMLHttpRequest'),
      _blockNet('WebSocket'),
      _blockNet('EventSource'),
      _blockNet('importScripts'),
      undefined,
      undefined,
      undefined,
      undefined,
      undefined
    );
  } catch (err) {
    if (err instanceof OutputLimitAbort || outBuf.truncated || errBuf.truncated) {
      status = 'OUTPUT_LIMIT_EXCEEDED';
      exitCode = null;
    } else {
      status = 'RUNTIME_ERROR';
      exitCode = 1;
      try {
        errBuf.append(`${err && err.name ? err.name : 'Error'}: ${err && err.message ? err.message : String(err)}\n`);
      } catch (_) {}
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
    cachedCompile: false,
    exitCode,
  });
};
