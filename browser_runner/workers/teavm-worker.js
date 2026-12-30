import { load } from '../assets/teavm/compiler.wasm-runtime.js';

// Source-built TeaVM-Javac compiler worker (b414fa1f + teavm 0.13.0-dev-2 + openjdk/jdk21 890adb64).
// Separate licenses apply: TeaVM/HPPC (Apache-2.0), OpenJDK javac (GPLv2+CE),
// relocated Mozilla Rhino (MPL-2.0), ASM 9.8 & JZlib 1.1.3 (BSD-3-Clause), Unicode CLDR.
let compilerPromise = null;
let compiler = null;
let startupMs = 0;
// Bounded FIFO cache keyed by (mainClass + source files including AceCompat stdin).
// Reuses compiled Wasm-GC bytes on repeated identical (code, stdin) runs while
// keeping distinct stdin runs 100% correct without @JSBody compiler crashes.
const MAX_WASM_CACHE_ENTRIES = 10;
const wasmCache = new Map();

async function ensureCompiler() {
  if (compiler) return { compiler, startupMs: 0 };
  if (!compilerPromise) {
    const t0 = performance.now();
    compilerPromise = (async () => {
      const base = new URL('../assets/teavm/', self.location.href);
      const [teavm, sdkResp, rtResp] = await Promise.all([
        load(new URL('compiler.wasm', base).href),
        fetch(new URL('compile-classlib-teavm.bin', base).href),
        fetch(new URL('runtime-classlib-teavm.bin', base).href),
      ]);
      if (!sdkResp.ok || !rtResp.ok) {
        throw new Error(`Failed loading Java classlibs: sdk=${sdkResp.status} rt=${rtResp.status}`);
      }
      const [sdkBuf, rtBuf] = await Promise.all([sdkResp.arrayBuffer(), rtResp.arrayBuffer()]);
      const c = teavm.exports.createCompiler();
      c.setSdk(new Int8Array(sdkBuf));
      c.setTeaVMClasslib(new Int8Array(rtBuf));
      compiler = c;
      startupMs = performance.now() - t0;
      return { compiler: c, startupMs };
    })().catch((err) => {
      compilerPromise = null;
      throw err;
    });
  }
  return compilerPromise;
}

self.onmessage = async (event) => {
  const msg = event.data || {};
  if (msg.type === 'init') {
    try {
      const res = await ensureCompiler();
      self.postMessage({
        type: 'ready',
        jobId: msg.jobId || null,
        lang: 'java',
        startupMs: res.startupMs,
        runtimeVersion: 'TeaVM-Javac 0.13.0-dev-2 (source-built) + AceCompat',
        selfHosted: true,
      });
    } catch (err) {
      self.postMessage({
        type: 'init_error',
        jobId: msg.jobId || null,
        lang: 'java',
        error: String(err && err.message ? err.message : err),
      });
    }
    return;
  }

  if (msg.type !== 'compile') return;
  const { jobId, files, mainClass } = msg;
  try {
    if (!compiler) {
      self.postMessage({ type: 'stage', jobId, stage: 'loading_runtime' });
    }
    const cacheKey = `${mainClass || ''}\x00${files.map((f) => `${f.name}\x00${f.content}`).join('\x1f')}`;
    const cached = wasmCache.get(cacheKey);
    if (cached) {
      const copy = cached.bytes.slice(0);
      self.postMessage(
        {
          type: 'compiled',
          jobId,
          successful: true,
          stage: 'done',
          diagnostics: cached.diagnostics,
          javacMs: 0,
          wasmGenMs: 0,
          cachedCompile: true,
          mainClass: cached.mainClass,
          wasmByteLength: copy.byteLength,
          wasm: copy.buffer,
        },
        [copy.buffer]
      );
      return;
    }
    const { compiler: c } = await ensureCompiler();
    self.postMessage({ type: 'stage', jobId, stage: 'compiling' });

    c.clearSourceFiles();
    c.clearInputClassFiles();
    c.clearOutputFiles();

    const diagnostics = [];
    const reg = c.onDiagnostic((d) => {
      diagnostics.push({
        type: d.type,
        severity: d.severity,
        fileName: d.fileName,
        lineNumber: d.lineNumber,
        columnNumber: d.columnNumber ?? -1,
        message: d.message,
      });
    });

    try {
      for (const f of files) {
        c.addSourceFile(f.name, f.content);
      }

      const cStart = performance.now();
      const javacOk = c.compile();
      const javacMs = performance.now() - cStart;
      if (!javacOk) {
        self.postMessage({
          type: 'compiled', jobId, successful: false, stage: 'javac',
          diagnostics, javacMs, wasmGenMs: 0, wasm: null,
        });
        return;
      }

      let targetMain = mainClass;
      if (!targetMain) {
        const mains = c.detectMainClasses();
        targetMain = mains && mains.length > 0 ? mains[0] : 'Main';
      }

      const wStart = performance.now();
      const wasmOk = await c.generateWebAssembly({
        outputName: 'app',
        mainClass: targetMain,
        strictMode: true,
        obfuscated: false,
        assertionsRemoved: false,
        asyncEnabled: false,
      });
      const wasmGenMs = performance.now() - wStart;

      if (!wasmOk) {
        self.postMessage({
          type: 'compiled', jobId, successful: false, stage: 'teavm',
          diagnostics, javacMs, wasmGenMs, wasm: null,
        });
        return;
      }

      const wasmArr = c.getWebAssemblyOutputFile('app.wasm');
      const bytes = wasmArr ? Uint8Array.from(wasmArr) : null;
      if (bytes && bytes.byteLength > 0) {
        if (wasmCache.size >= MAX_WASM_CACHE_ENTRIES) {
          const oldestKey = wasmCache.keys().next().value;
          wasmCache.delete(oldestKey);
        }
        wasmCache.set(cacheKey, { bytes: bytes.slice(0), diagnostics: [...diagnostics], mainClass: targetMain });
      }
      self.postMessage(
        {
          type: 'compiled',
          jobId,
          successful: Boolean(bytes && bytes.byteLength > 0),
          stage: 'done',
          diagnostics,
          javacMs,
          wasmGenMs,
          cachedCompile: false,
          mainClass: targetMain,
          wasmByteLength: bytes ? bytes.byteLength : 0,
          wasm: bytes ? bytes.buffer : null,
        },
        bytes ? [bytes.buffer] : []
      );
    } finally {
      if (reg && typeof reg.destroy === 'function') reg.destroy();
    }
  } catch (err) {
    self.postMessage({
      type: 'compiled',
      jobId,
      successful: false,
      stage: 'internal',
      diagnostics: [{
        type: 'teavm',
        severity: 'error',
        fileName: null,
        lineNumber: -1,
        columnNumber: -1,
        message: String(err && err.message ? err.message : err),
      }],
      javacMs: 0,
      wasmGenMs: 0,
      wasm: null,
    });
  }
};
