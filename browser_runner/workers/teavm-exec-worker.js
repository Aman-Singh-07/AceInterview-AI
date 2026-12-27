import { load } from '../assets/teavm/compiler.wasm-runtime.js';

// Dedicated execution worker for TeaVM-compiled Java Wasm-GC modules.
// Enforces hard UTF-8 byte caps directly in teavmConsole.putcharStdout/Stderr
// and permanently blocks network APIs before executing candidate bytecode.
const MAX_OUTPUT_BYTES = 65536;

class OutputLimitAbort {
  constructor(stream) { this.stream = stream; }
}

const blocked = (name) => () => {
  throw new Error(`Network access blocked in Java execution worker (${name})`);
};
for (const api of ['fetch', 'XMLHttpRequest', 'WebSocket', 'EventSource', 'importScripts', 'Worker', 'SharedWorker', 'BroadcastChannel']) {
  try {
    Object.defineProperty(self, api, { value: blocked(api), writable: false, configurable: false });
  } catch (_) {}
}

function makeBoundedConsoleSink(limitBytes) {
  const buf = new Uint8Array(limitBytes);
  let written = 0;
  let dropped = 0;
  let truncated = false;
  return {
    putchar(codeUnit) {
      let b1, b2, b3, need;
      if (codeUnit < 0x80) { need = 1; b1 = codeUnit; }
      else if (codeUnit < 0x800) { need = 2; b1 = 0xc0 | (codeUnit >> 6); b2 = 0x80 | (codeUnit & 0x3f); }
      else { need = 3; b1 = 0xe0 | (codeUnit >> 12); b2 = 0x80 | ((codeUnit >> 6) & 0x3f); b3 = 0x80 | (codeUnit & 0x3f); }
      if (written + need > limitBytes) {
        truncated = true;
        dropped += need;
        return false;
      }
      buf[written++] = b1;
      if (need >= 2) buf[written++] = b2;
      if (need === 3) buf[written++] = b3;
      return true;
    },
    get bytesWritten() { return written; },
    get droppedBytes() { return dropped; },
    get truncated() { return truncated; },
    getText() {
      return new TextDecoder('utf-8', { fatal: false }).decode(buf.subarray(0, written));
    },
  };
}

self.onmessage = async (event) => {
  const msg = event.data || {};
  if (msg.type !== 'exec') return;
  const { jobId, wasm, maxStdoutBytes, maxStderrBytes } = msg;
  const outLimit = Number.isInteger(maxStdoutBytes) && maxStdoutBytes > 0 ? Math.min(maxStdoutBytes, MAX_OUTPUT_BYTES) : MAX_OUTPUT_BYTES;
  const errLimit = Number.isInteger(maxStderrBytes) && maxStderrBytes > 0 ? Math.min(maxStderrBytes, MAX_OUTPUT_BYTES) : MAX_OUTPUT_BYTES;
  const outSink = makeBoundedConsoleSink(outLimit);
  const errSink = makeBoundedConsoleSink(errLimit);
  let abortedStream = null;

  const t0 = performance.now();
  let status = 'OK';
  let exitCode = 0;

  try {
    const app = await load(new Uint8Array(wasm), {
      installImports(imports) {
        imports.teavmConsole = {
          putcharStdout(c) {
            if (!outSink.putchar(c)) {
              abortedStream = 'stdout';
              throw new OutputLimitAbort('stdout');
            }
          },
          putcharStderr(c) {
            if (!errSink.putchar(c)) {
              abortedStream = 'stderr';
              throw new OutputLimitAbort('stderr');
            }
          },
        };
      },
    });
    app.exports.main([]);
  } catch (err) {
    if (err instanceof OutputLimitAbort) {
      status = 'OUTPUT_LIMIT_EXCEEDED';
      exitCode = null;
    } else {
      status = 'RUNTIME_ERROR';
      exitCode = 1;
      const errMsg = String(err && err.stack ? err.stack : err) + '\n';
      for (let i = 0; i < errMsg.length; i++) {
        if (!errSink.putchar(errMsg.charCodeAt(i))) break;
      }
    }
  }
  const runMs = performance.now() - t0;

  self.postMessage({
    type: 'exec_result',
    jobId,
    status,
    stdout: outSink.getText(),
    stderr: errSink.getText(),
    stdoutBytes: outSink.bytesWritten,
    stderrBytes: errSink.bytesWritten,
    stdoutDroppedBytes: outSink.droppedBytes,
    stderrDroppedBytes: errSink.droppedBytes,
    truncated: outSink.truncated || errSink.truncated,
    outputAbortedStream: abortedStream,
    runMs,
    exitCode,
  });
};
