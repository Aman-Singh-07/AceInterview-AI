'use strict';

/**
 * Hardened C++ (Clang 22.1.8 WASM) Worker — Phase 5D-B
 *
 * Reuses the validated Phase 5D-A3 implementation using @live-codes/clang-wasm 0.3.0:
 *   - Hard stdout/stderr byte caps directly inside wasi_snapshot_preview1.fd_write
 *     (pre-allocated fixed Uint8Array(65536), counts BEFORE copying, instant abort)
 *   - Mandatory wasm-ld --max-memory=<bytes> injection (default & ceiling 128 MiB)
 *   - Fail-closed WASM memory section (id=5) verification prior to instantiation
 *   - Posts stage='running' right before _start() so parent arms external 5 s exec timer
 *   - Blocks network APIs permanently after toolchain assets load
 */

const MAX_STDOUT_BYTES = 65536;
const MAX_STDERR_BYTES = 65536;
const MAX_CODE_CHARS = 10000;
const MAX_INPUT_CHARS = 262144;
const MAX_WASM_MEMORY_DEFAULT = 128 * 1024 * 1024; // 128 MiB
const WASM_PAGE_BYTES = 65536;

let toolchainPromise = null;
let toolchainInstance = null;
let startupMs = 0;
let lastCompiledKey = null;
let lastCompiledBytes = null;

const _origImportScripts = self.importScripts.bind(self);
let _networkDisabled = false;

function normalizeMaxMemory(raw) {
  const val = Number.isInteger(raw) && raw >= WASM_PAGE_BYTES
    ? Math.min(raw, MAX_WASM_MEMORY_DEFAULT)
    : MAX_WASM_MEMORY_DEFAULT;
  return Math.floor(val / WASM_PAGE_BYTES) * WASM_PAGE_BYTES;
}

function disableNetworkPermanently() {
  if (_networkDisabled) return;
  _networkDisabled = true;
  const blocked = (name) => () => {
    throw new Error(`Network access blocked in C++ sandbox (${name})`);
  };
  for (const api of ['fetch', 'XMLHttpRequest', 'WebSocket', 'EventSource', 'importScripts', 'Worker', 'SharedWorker', 'BroadcastChannel']) {
    try {
      Object.defineProperty(self, api, { value: blocked(api), writable: false, configurable: false });
    } catch (_) {}
  }
}

class ProcExit {
  constructor(code) { this.code = code; }
}

class OutputLimitAbort {
  constructor(stream, limit, attemptedBytes) {
    this.stream = stream;
    this.limit = limit;
    this.attemptedBytes = attemptedBytes;
  }
}

function makeBoundedByteSink(streamName, limitBytes) {
  const buf = new Uint8Array(limitBytes);
  let written = 0;
  let dropped = 0;
  let truncated = false;
  return {
    write(srcBytes) {
      const len = srcBytes.byteLength;
      if (len === 0) return { copied: 0, overflowed: false };
      const remaining = limitBytes - written;
      if (remaining <= 0) {
        truncated = true;
        dropped += len;
        return { copied: 0, overflowed: true };
      }
      if (len > remaining) {
        buf.set(srcBytes.subarray(0, remaining), written);
        written += remaining;
        dropped += len - remaining;
        truncated = true;
        return { copied: remaining, overflowed: true };
      }
      buf.set(srcBytes, written);
      written += len;
      return { copied: len, overflowed: false };
    },
    get bytesWritten() { return written; },
    get droppedBytes() { return dropped; },
    get truncated() { return truncated; },
    getText() {
      return new TextDecoder('utf-8', { fatal: false, ignoreBOM: true }).decode(buf.subarray(0, written));
    },
    get streamName() { return streamName; },
    get limit() { return limitBytes; },
  };
}

// Inspect compiled wasm32 memory section (id=5) to verify the hard max exists.
function inspectWasmMemoryDeclaration(wasmBytes) {
  let offset = 8;
  const endAll = wasmBytes.length;
  const readU32 = (limit) => {
    let value = 0;
    for (let shift = 0; shift < 35; shift += 7) {
      if (offset >= limit) return null;
      const b = wasmBytes[offset++];
      value += (b & 127) * (2 ** shift);
      if (!(b & 128)) return value;
    }
    return null;
  };
  while (offset < endAll) {
    const id = wasmBytes[offset++];
    const len = readU32(endAll);
    if (len === null) break;
    const secEnd = offset + len;
    if (id === 5) {
      const count = readU32(secEnd);
      if (!count || count < 1) return { declared: false, hasMax: false, maxBytes: null, initialBytes: null };
      const flags = readU32(secEnd);
      const initialPages = readU32(secEnd);
      const hasMax = Boolean(flags & 1);
      const maxPages = hasMax ? readU32(secEnd) : null;
      return {
        declared: true,
        initialBytes: initialPages !== null ? initialPages * WASM_PAGE_BYTES : null,
        hasMax,
        maxBytes: maxPages !== null ? maxPages * WASM_PAGE_BYTES : null,
      };
    }
    offset = secEnd;
  }
  return { declared: false, hasMax: false, maxBytes: null, initialBytes: null };
}

async function executeWasiBounded(wasmBytes, inputText, stdoutLimit, stderrLimit, memoryLimit) {
  const memDecl = inspectWasmMemoryDeclaration(wasmBytes);
  // Fail closed: refuse to execute any compiled module missing an enforced max memory ceiling.
  if (!memDecl.declared || !memDecl.hasMax || memDecl.maxBytes === null || memDecl.maxBytes > memoryLimit) {
    throw new Error(
      `Compiled WebAssembly module failed memory-ceiling check (hasMax=${memDecl.hasMax}, maxBytes=${memDecl.maxBytes}, limit=${memoryLimit}).`
    );
  }

  const stdinBytes = new TextEncoder().encode(inputText);
  let stdinOffset = 0;
  const stdoutSink = makeBoundedByteSink('stdout', stdoutLimit);
  const stderrSink = makeBoundedByteSink('stderr', stderrLimit);
  const enc = new TextEncoder();
  const argBytes = [enc.encode('main.wasm\0')];
  const envBytes = [enc.encode('PWD=/\0')];

  const ESUCCESS = 0;
  const EBADF = 8;
  const EINVAL = 28;
  const ENOSYS = 52;
  const FILETYPE_CHARACTER_DEVICE = 2;
  const RIGHTS_READ = 1n << 1n;
  const RIGHTS_WRITE = 1n << 6n;

  let memory = null;
  const view = () => new DataView(memory.buffer);
  const u8 = () => new Uint8Array(memory.buffer);

  const wasiImport = {
    args_sizes_get(argcPtr, bufSizePtr) {
      const dv = view();
      dv.setUint32(argcPtr, argBytes.length, true);
      dv.setUint32(bufSizePtr, argBytes.reduce((s, b) => s + b.length, 0), true);
      return ESUCCESS;
    },
    args_get(argvPtr, bufPtr) {
      const dv = view();
      const mem = u8();
      let cur = bufPtr;
      for (let i = 0; i < argBytes.length; i++) {
        dv.setUint32(argvPtr + i * 4, cur, true);
        mem.set(argBytes[i], cur);
        cur += argBytes[i].length;
      }
      return ESUCCESS;
    },
    environ_sizes_get(cntPtr, bufSizePtr) {
      const dv = view();
      dv.setUint32(cntPtr, envBytes.length, true);
      dv.setUint32(bufSizePtr, envBytes.reduce((s, b) => s + b.length, 0), true);
      return ESUCCESS;
    },
    environ_get(envPtr, bufPtr) {
      const dv = view();
      const mem = u8();
      let cur = bufPtr;
      for (let i = 0; i < envBytes.length; i++) {
        dv.setUint32(envPtr + i * 4, cur, true);
        mem.set(envBytes[i], cur);
        cur += envBytes[i].length;
      }
      return ESUCCESS;
    },
    fd_fdstat_get(fd, bufPtr) {
      const dv = view();
      if (fd === 0) {
        dv.setUint8(bufPtr, FILETYPE_CHARACTER_DEVICE);
        dv.setUint16(bufPtr + 2, 0, true);
        dv.setBigUint64(bufPtr + 8, RIGHTS_READ, true);
        dv.setBigUint64(bufPtr + 16, RIGHTS_READ, true);
        return ESUCCESS;
      }
      if (fd === 1 || fd === 2) {
        dv.setUint8(bufPtr, FILETYPE_CHARACTER_DEVICE);
        dv.setUint16(bufPtr + 2, 0, true);
        dv.setBigUint64(bufPtr + 8, RIGHTS_WRITE, true);
        dv.setBigUint64(bufPtr + 16, RIGHTS_WRITE, true);
        return ESUCCESS;
      }
      return EBADF;
    },
    fd_fdstat_set_flags() { return ESUCCESS; },
    fd_filestat_get(fd, bufPtr) {
      if (fd !== 0 && fd !== 1 && fd !== 2) return EBADF;
      const mem = u8();
      mem.fill(0, bufPtr, bufPtr + 64);
      view().setUint8(bufPtr + 16, FILETYPE_CHARACTER_DEVICE);
      return ESUCCESS;
    },
    fd_prestat_get() { return EBADF; },
    fd_prestat_dir_name() { return EBADF; },
    fd_close() { return ESUCCESS; },
    fd_seek(_fd, _off, _whence, newOffPtr) {
      view().setBigUint64(newOffPtr, 0n, true);
      return EINVAL;
    },
    fd_read(fd, iovsPtr, iovsLen, nreadPtr) {
      if (fd !== 0) return EBADF;
      const dv = view();
      const mem = u8();
      let total = 0;
      for (let i = 0; i < iovsLen; i++) {
        const ptr = dv.getUint32(iovsPtr + i * 8, true);
        const len = dv.getUint32(iovsPtr + i * 8 + 4, true);
        const remaining = stdinBytes.byteLength - stdinOffset;
        if (remaining <= 0) break;
        const n = Math.min(len, remaining);
        mem.set(stdinBytes.subarray(stdinOffset, stdinOffset + n), ptr);
        stdinOffset += n;
        total += n;
        if (n < len) break;
      }
      dv.setUint32(nreadPtr, total, true);
      return ESUCCESS;
    },
    fd_write(fd, iovsPtr, iovsLen, nwrittenPtr) {
      if (fd !== 1 && fd !== 2) return EBADF;
      const sink = fd === 1 ? stdoutSink : stderrSink;
      const dv = view();
      const mem = u8();
      let reported = 0;
      let overflowed = false;
      for (let i = 0; i < iovsLen; i++) {
        const ptr = dv.getUint32(iovsPtr + i * 8, true);
        const len = dv.getUint32(iovsPtr + i * 8 + 4, true);
        const res = sink.write(mem.subarray(ptr, ptr + len));
        reported += res.copied;
        if (res.overflowed) {
          overflowed = true;
          break;
        }
      }
      dv.setUint32(nwrittenPtr, reported, true);
      if (overflowed) {
        throw new OutputLimitAbort(sink.streamName, sink.limit, sink.bytesWritten + sink.droppedBytes);
      }
      return ESUCCESS;
    },
    clock_time_get(_id, _precision, timePtr) {
      view().setBigUint64(timePtr, BigInt(Math.floor(performance.now() * 1e6)), true);
      return ESUCCESS;
    },
    clock_res_get(_id, resPtr) {
      view().setBigUint64(resPtr, 1000n, true);
      return ESUCCESS;
    },
    random_get(bufPtr, bufLen) {
      const mem = u8();
      const sub = mem.subarray(bufPtr, bufPtr + bufLen);
      for (let off = 0; off < sub.length; off += 65536) {
        crypto.getRandomValues(sub.subarray(off, Math.min(off + 65536, sub.length)));
      }
      return ESUCCESS;
    },
    poll_oneoff() { return ENOSYS; },
    path_open() { return EBADF; },
    proc_exit(code) { throw new ProcExit(code); },
    sched_yield() { return ESUCCESS; },
  };

  const module = await WebAssembly.compile(wasmBytes);
  const instance = await WebAssembly.instantiate(module, {
    wasi_snapshot_preview1: wasiImport,
    wasi_unstable: wasiImport,
  });
  memory = instance.exports.memory;

  let exitCode = 0;
  let outputAborted = null;
  const runStart = performance.now();
  try {
    instance.exports._start();
  } catch (err) {
    if (err instanceof ProcExit) {
      exitCode = err.code;
    } else if (err instanceof OutputLimitAbort) {
      outputAborted = err;
      exitCode = null;
    } else {
      const msg = String(err && err.message ? err.message : err);
      stderrSink.write(new TextEncoder().encode(`Runtime trap: ${msg}\n`));
      exitCode = 1;
    }
  }
  const runMs = performance.now() - runStart;
  const wasmMemoryBytes = memory ? memory.buffer.byteLength : 0;

  return {
    exitCode,
    runMs,
    stdout: stdoutSink.getText(),
    stderr: stderrSink.getText(),
    stdoutBytes: stdoutSink.bytesWritten,
    stderrBytes: stderrSink.bytesWritten,
    stdoutDroppedBytes: stdoutSink.droppedBytes,
    stderrDroppedBytes: stderrSink.droppedBytes,
    truncated: stdoutSink.truncated || stderrSink.truncated,
    outputAbortedStream: outputAborted ? outputAborted.stream : null,
    wasmMemoryBytes,
    memDeclaration: memDecl,
  };
}

async function ensureToolchain() {
  if (toolchainInstance) return { toolchain: toolchainInstance, startupMs: 0 };
  if (!toolchainPromise) {
    const t0 = performance.now();
    toolchainPromise = (async () => {
      if (!self.clangWasmToolchain) {
        _origImportScripts('../assets/clang-js/clang-wasm-toolchain.global.js');
      }
      const baseUrl = new URL('../assets/clang/', self.location.href);
      const tc = await self.clangWasmToolchain.createToolchain({ baseUrl });
      toolchainInstance = tc;
      startupMs = performance.now() - t0;
      disableNetworkPermanently();
      return { toolchain: tc, startupMs };
    })().catch((err) => {
      toolchainPromise = null;
      throw err;
    });
  }
  return toolchainPromise;
}

self.onmessage = async (event) => {
  const msg = event.data || {};
  if (msg.type === 'init') {
    try {
      const res = await ensureToolchain();
      self.postMessage({
        type: 'ready',
        jobId: msg.jobId || null,
        lang: 'cpp',
        startupMs: res.startupMs,
        runtimeVersion: 'Clang 22.1.8 / WASI Preview 1',
        selfHosted: true,
        maxWasmMemoryBytes: MAX_WASM_MEMORY_DEFAULT,
      });
    } catch (err) {
      self.postMessage({
        type: 'init_error',
        jobId: msg.jobId || null,
        lang: 'cpp',
        error: String(err && err.message ? err.message : err),
      });
    }
    return;
  }

  if (msg.type !== 'run') return;
  const { jobId, code, stdin, maxStdoutBytes, maxStderrBytes, maxWasmMemoryBytes } = msg;
  const stdoutLimit = Number.isInteger(maxStdoutBytes) && maxStdoutBytes > 0 ? Math.min(maxStdoutBytes, MAX_STDOUT_BYTES) : MAX_STDOUT_BYTES;
  const stderrLimit = Number.isInteger(maxStderrBytes) && maxStderrBytes > 0 ? Math.min(maxStderrBytes, MAX_STDERR_BYTES) : MAX_STDERR_BYTES;
  const memoryLimit = normalizeMaxMemory(maxWasmMemoryBytes);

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
    if (!toolchainInstance) {
      self.postMessage({ type: 'stage', jobId, stage: 'loading_runtime' });
    }
    const { toolchain } = await ensureToolchain();
    const compileKey = `${memoryLimit}\n${code}`;
    let wasmBytes = null;
    let compileMs = 0;
    let cachedCompile = false;

    if (lastCompiledKey === compileKey && lastCompiledBytes) {
      wasmBytes = lastCompiledBytes;
      cachedCompile = true;
    } else {
      self.postMessage({ type: 'stage', jobId, stage: 'compiling' });
      const cStart = performance.now();
      const captured = await toolchain.lock(() =>
        toolchain.captureCompilerOutput(async () => {
          const rt = toolchain.runtime;
          // Locked wrapper: prebuilt @live-codes/clang-wasm 0.3.0 IIFE bundle omits
          // maxWasmMemoryBytes forwarding; inject LLVM wasm-ld --max-memory explicitly.
          const origRun = rt.run.bind(rt);
          rt.run = (mod, out, ...args) => {
            if (args[0] === 'wasm-ld' && !args.some((a) => String(a).startsWith('--max-memory'))) {
              const outIdx = args.indexOf('-o');
              if (outIdx >= 0) args = [...args.slice(0, outIdx), `--max-memory=${memoryLimit}`, ...args.slice(outIdx)];
              else args = [...args, `--max-memory=${memoryLimit}`];
            }
            return origRun(mod, out, ...args);
          };
          try {
            return await rt.compileArtifact(code, {
              language: 'c++',
              // Include memoryLimit in virtual filename so upstream compile cache
              // never returns a binary linked with a different --max-memory ceiling.
              fileName: memoryLimit === MAX_WASM_MEMORY_DEFAULT ? 'main.cpp' : `main_${memoryLimit}.cpp`,
              bytesOnly: true,
              compileArgs: [
                ...self.clangWasmToolchain.CLANG_DRIVER_DEFAULT_ARGS,
                '-std=gnu++17',
              ],
            });
          } finally {
            rt.run = origRun;
          }
        })
      );
      compileMs = performance.now() - cStart;

      if (captured.error || !captured.result || !captured.result.bytes) {
        const diag =
          self.clangWasmToolchain.compilerDiagnostics(captured.raw).join('\n') ||
          String(captured.error && captured.error.message ? captured.error.message : captured.error);
        const clipped = diag.slice(0, stderrLimit);
        self.postMessage({
          type: 'result', jobId, status: 'COMPILATION_ERROR', stdout: '',
          stderr: clipped,
          stdoutBytes: 0,
          stderrBytes: new TextEncoder().encode(clipped).byteLength,
          stdoutDroppedBytes: 0, stderrDroppedBytes: 0,
          truncated: false, compileMs, runMs: 0, exitCode: null,
        });
        return;
      }
      wasmBytes = Uint8Array.from(captured.result.bytes);
      lastCompiledKey = compileKey;
      lastCompiledBytes = wasmBytes;
    }

    // Signal execution start so parent runner arms the hard 5 s execution timeout now.
    self.postMessage({ type: 'stage', jobId, stage: 'running' });

    const exec = await executeWasiBounded(wasmBytes, inputText, stdoutLimit, stderrLimit, memoryLimit);
    let status = 'OK';
    if (exec.outputAbortedStream) {
      status = 'OUTPUT_LIMIT_EXCEEDED';
    } else if (exec.exitCode !== 0) {
      status = 'RUNTIME_ERROR';
    }

    self.postMessage({
      type: 'result',
      jobId,
      status,
      stdout: exec.stdout,
      stderr: exec.stderr,
      stdoutBytes: exec.stdoutBytes,
      stderrBytes: exec.stderrBytes,
      stdoutDroppedBytes: exec.stdoutDroppedBytes,
      stderrDroppedBytes: exec.stderrDroppedBytes,
      truncated: exec.truncated,
      outputAbortedStream: exec.outputAbortedStream,
      wasmMemoryBytes: exec.wasmMemoryBytes,
      memDeclaration: exec.memDeclaration,
      compileMs,
      runMs: exec.runMs,
      cachedCompile,
      exitCode: exec.exitCode,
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
