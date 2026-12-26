/**
 * Local development static server for AceInterview Browser Runner.
 * Runs on a SEPARATE origin (default http://localhost:8766) from the local
 * Flask application (default http://127.0.0.1:5000).
 *
 * Usage:
 *   node browser_runner/serve_local.mjs
 *
 * Optional env vars:
 *   RUNNER_HOST          (default: localhost)
 *   RUNNER_PORT          (default: 8766)
 *   ACE_PARENT_ORIGINS   (comma-separated CSP frame-ancestors allowlist;
 *                         default: http://127.0.0.1:5000)
 */

import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const HOST = process.env.RUNNER_HOST || 'localhost';
const PORT = parseInt(process.env.RUNNER_PORT || '8766', 10);
const PARENT_ORIGINS = (process.env.ACE_PARENT_ORIGINS || 'http://127.0.0.1:5000')
  .split(',')
  .map((s) => s.trim())
  .filter((s) => /^https?:\/\/[A-Za-z0-9.-]+(?::\d{1,5})?$/.test(s));

const FRAME_ANCESTORS = PARENT_ORIGINS.length ? PARENT_ORIGINS.join(' ') : "'none'";

const MIME_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.md': 'text/plain; charset=utf-8',
  '.txt': 'text/plain; charset=utf-8',
  '.wasm': 'application/wasm',
  '.zip': 'application/zip',
  '.gz': 'application/gzip',
  '.tar': 'application/x-tar',
  '.bin': 'application/octet-stream',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
};

function safeResolve(urlPath) {
  let cleanPath;
  try {
    cleanPath = decodeURIComponent((urlPath || '/').split('?')[0]);
  } catch (_) {
    return null;
  }
  const rel = cleanPath === '/' ? 'index.html' : cleanPath.replace(/^\/+/, '');
  const full = path.resolve(__dirname, rel);
  const root = path.resolve(__dirname);
  if (!full.startsWith(root + path.sep) && full !== root) return null;
  // Never serve server script or hidden dotfiles
  const base = path.basename(full);
  if (base === 'serve_local.mjs' || base === 'package.json' || base.startsWith('.')) return null;
  return full;
}

function getSecurityHeaders(pathname) {
  const base = {
    'X-Content-Type-Options': 'nosniff',
    'Referrer-Policy': 'no-referrer',
    'Permissions-Policy': 'camera=(), microphone=(), geolocation=(), payment=()',
    'Cross-Origin-Resource-Policy': 'cross-origin',
  };

  if (pathname === '/js.html') {
    return {
      ...base,
      'Content-Security-Policy':
        `default-src 'none'; script-src 'self' 'unsafe-eval'; worker-src 'self'; connect-src 'none'; style-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors ${FRAME_ANCESTORS}`,
    };
  }
  if (pathname === '/py.html') {
    return {
      ...base,
      'Content-Security-Policy':
        `default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self'; connect-src 'self'; style-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors ${FRAME_ANCESTORS}`,
    };
  }
  if (pathname === '/cpp.html') {
    return {
      ...base,
      'Content-Security-Policy':
        `default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self'; connect-src 'self'; style-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors ${FRAME_ANCESTORS}`,
    };
  }
  if (pathname === '/java.html') {
    return {
      ...base,
      'Content-Security-Policy':
        `default-src 'none'; script-src 'self' 'unsafe-eval' 'wasm-unsafe-eval'; worker-src 'self'; connect-src 'self'; style-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors ${FRAME_ANCESTORS}`,
    };
  }
  if (pathname === '/workers/js-worker.js') {
    return {
      ...base,
      'Content-Security-Policy':
        "default-src 'none'; script-src 'self' 'unsafe-eval'; connect-src 'none'; object-src 'none'; base-uri 'none'",
    };
  }
  if (pathname === '/workers/py-worker.js') {
    return {
      ...base,
      'Content-Security-Policy':
        "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'; object-src 'none'; base-uri 'none'",
    };
  }
  if (pathname === '/workers/cpp-worker.js') {
    return {
      ...base,
      'Content-Security-Policy':
        "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'; object-src 'none'; base-uri 'none'",
    };
  }
  if (pathname === '/workers/teavm-worker.js') {
    return {
      ...base,
      'Content-Security-Policy':
        "default-src 'none'; script-src 'self' 'unsafe-eval' 'wasm-unsafe-eval'; connect-src 'self'; object-src 'none'; base-uri 'none'",
    };
  }
  if (pathname === '/workers/teavm-exec-worker.js') {
    return {
      ...base,
      'Content-Security-Policy':
        "default-src 'none'; script-src 'self' 'unsafe-eval' 'wasm-unsafe-eval'; connect-src 'none'; object-src 'none'; base-uri 'none'",
    };
  }
  return {
    ...base,
    'Content-Security-Policy':
      "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
  };
}

const server = http.createServer((req, res) => {
  if (req.method !== 'GET' && req.method !== 'HEAD') {
    res.writeHead(405, { 'Content-Type': 'text/plain; charset=utf-8' });
    res.end('Method Not Allowed');
    return;
  }
  const pathname = (req.url || '/').split('?')[0];
  const filePath = safeResolve(req.url || '/');
  const secHeaders = getSecurityHeaders(pathname);
  if (!filePath || !fs.existsSync(filePath) || fs.statSync(filePath).isDirectory()) {
    res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8', ...secHeaders });
    res.end('Not found');
    return;
  }

  const stat = fs.statSync(filePath);
  const ext = path.extname(filePath).toLowerCase();
  const isAsset = filePath.includes(`${path.sep}assets${path.sep}`);
  const headers = {
    'Content-Type': MIME_TYPES[ext] || 'application/octet-stream',
    'Accept-Ranges': 'bytes',
    'Cache-Control': isAsset ? 'public, max-age=86400, immutable' : 'no-cache',
    ...secHeaders,
  };

  const range = req.headers.range;
  if (range) {
    const match = /^bytes=(\d*)-(\d*)$/.exec(range);
    if (!match) {
      res.writeHead(416, { 'Content-Range': `bytes */${stat.size}`, ...headers });
      res.end();
      return;
    }
    let start = match[1] ? parseInt(match[1], 10) : 0;
    let end = match[2] ? parseInt(match[2], 10) : stat.size - 1;
    if (!match[1] && match[2]) {
      start = Math.max(0, stat.size - parseInt(match[2], 10));
      end = stat.size - 1;
    }
    if (start >= stat.size || end >= stat.size || start > end) {
      res.writeHead(416, { 'Content-Range': `bytes */${stat.size}`, ...headers });
      res.end();
      return;
    }
    res.writeHead(206, {
      ...headers,
      'Content-Range': `bytes ${start}-${end}/${stat.size}`,
      'Content-Length': end - start + 1,
    });
    if (req.method === 'HEAD') { res.end(); return; }
    fs.createReadStream(filePath, { start, end }).pipe(res);
    return;
  }

  res.writeHead(200, { ...headers, 'Content-Length': stat.size });
  if (req.method === 'HEAD') { res.end(); return; }
  fs.createReadStream(filePath).pipe(res);
});

server.listen(PORT, HOST, () => {
  console.log(`AceInterview Browser Runner listening at http://${HOST}:${PORT} (frame-ancestors: ${FRAME_ANCESTORS})`);
});
