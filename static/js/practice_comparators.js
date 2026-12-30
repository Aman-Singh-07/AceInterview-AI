/**
 * AceInterview AI — Deterministic Local Practice Output Comparators (Phase 5D-C)
 *
 * Pure ES module: ZERO DOM dependencies, ZERO network calls, ZERO eval.
 * Shared directly between the coding workspace UI and automated test harnesses.
 *
 * Supported comparison modes:
 *   - exact:            UTF-8 byte-for-byte equality after valid decoding (no trimming).
 *   - normalized_lines: CRLF/CR -> LF, strip trailing spaces/tabs per line,
 *                       drop a single optional final LF at EOF. Preserves
 *                       leading indentation and internal blank lines/spaces.
 *   - tokens:           Whitespace-delimited ordered token equality (never sorted).
 *   - floating_point:   Ordered whitespace tokens where numeric pairs compare by
 *                       |a - e| <= max(absTol, relTol * |e|), rejecting NaN/Inf
 *                       and out-of-bounds tolerances. Non-numeric tokens must
 *                       match verbatim. Never inferred automatically.
 */

export const COMPARISON_MODES = Object.freeze([
  'exact',
  'normalized_lines',
  'tokens',
  'floating_point',
]);

export const DEFAULT_FLOAT_ABS_TOL = 1e-6;
export const DEFAULT_FLOAT_REL_TOL = 1e-6;
export const MIN_FLOAT_TOL = 0;
export const MAX_FLOAT_TOL = 1e-1;

const ALLOWED_MODES_SET = new Set(COMPARISON_MODES);
const ALLOWED_OPTION_KEYS = new Set(['absTol', 'relTol']);
const FINITE_NUMBER_TOKEN_RE = /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/;
const NON_FINITE_LITERAL_RE = /^[+-]?(?:nan|inf|infinity)$/i;
const LONE_SURROGATE_RE = /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/;
const utf8Encoder = new TextEncoder();

export function hasInvalidUnicodeSurrogate(value) {
  return typeof value === 'string' && LONE_SURROGATE_RE.test(value);
}

export function utf8ByteLength(value) {
  return utf8Encoder.encode(String(value)).byteLength;
}

function clipPreview(value, maxLen = 120) {
  const s = String(value ?? '');
  if (s.length <= maxLen) return s;
  return `${s.slice(0, maxLen)}…`;
}

export function validateComparatorOptions(mode, rawOptions) {
  if (!ALLOWED_MODES_SET.has(mode)) {
    return {
      ok: false,
      errorCode: 'INVALID_COMPARISON_MODE',
      message: `Unsupported comparison mode: ${String(mode)}.`,
    };
  }
  if (rawOptions === undefined || rawOptions === null) {
    if (mode === 'floating_point') {
      return {
        ok: true,
        options: { absTol: DEFAULT_FLOAT_ABS_TOL, relTol: DEFAULT_FLOAT_REL_TOL },
      };
    }
    return { ok: true, options: {} };
  }
  if (typeof rawOptions !== 'object' || Array.isArray(rawOptions)) {
    return {
      ok: false,
      errorCode: 'INVALID_COMPARATOR_OPTIONS',
      message: 'Comparator options must be a plain object.',
    };
  }
  const keys = Object.keys(rawOptions);
  for (let i = 0; i < keys.length; i++) {
    if (!ALLOWED_OPTION_KEYS.has(keys[i])) {
      return {
        ok: false,
        errorCode: 'UNKNOWN_COMPARATOR_OPTION',
        message: `Unexpected comparator option: ${keys[i]}.`,
      };
    }
  }
  if (mode !== 'floating_point') {
    if (keys.length > 0) {
      return {
        ok: false,
        errorCode: 'INVALID_COMPARATOR_OPTIONS',
        message: `Comparator options are only supported for floating_point mode.`,
      };
    }
    return { ok: true, options: {} };
  }

  const absTol = rawOptions.absTol === undefined ? DEFAULT_FLOAT_ABS_TOL : rawOptions.absTol;
  const relTol = rawOptions.relTol === undefined ? DEFAULT_FLOAT_REL_TOL : rawOptions.relTol;

  for (const [label, val] of [['absTol', absTol], ['relTol', relTol]]) {
    if (typeof val !== 'number' || !Number.isFinite(val) || val < MIN_FLOAT_TOL || val > MAX_FLOAT_TOL) {
      return {
        ok: false,
        errorCode: 'INVALID_TOLERANCE',
        message: `${label} must be a finite number in [${MIN_FLOAT_TOL}, ${MAX_FLOAT_TOL}].`,
      };
    }
  }
  return { ok: true, options: { absTol, relTol } };
}

export function normalizeLines(text) {
  let s = String(text).replace(/\r\n/g, '\n').replace(/\r/g, '\n');
  if (s.endsWith('\n')) {
    s = s.slice(0, -1);
  }
  if (s.length === 0) return [];
  return s.split('\n').map((line) => line.replace(/[ \t]+$/, ''));
}

export function tokenizeWhitespace(text) {
  const trimmed = String(text).trim();
  if (!trimmed) return [];
  return trimmed.split(/\s+/);
}

function firstByteDiff(actual, expected) {
  const aBytes = utf8Encoder.encode(actual);
  const eBytes = utf8Encoder.encode(expected);
  const minLen = Math.min(aBytes.byteLength, eBytes.byteLength);
  let diffIdx = -1;
  for (let i = 0; i < minLen; i++) {
    if (aBytes[i] !== eBytes[i]) {
      diffIdx = i;
      break;
    }
  }
  if (diffIdx === -1 && aBytes.byteLength !== eBytes.byteLength) {
    diffIdx = minLen;
  }
  if (diffIdx === -1) return null;

  const charStart = Math.max(0, Math.min(actual.length, expected.length) > 0 ? 0 : 0);
  // Also find first JS char offset for readable snippet
  const cMin = Math.min(actual.length, expected.length);
  let cIdx = -1;
  for (let i = charStart; i < cMin; i++) {
    if (actual.charCodeAt(i) !== expected.charCodeAt(i)) {
      cIdx = i;
      break;
    }
  }
  if (cIdx === -1) cIdx = cMin;
  const start = Math.max(0, cIdx - 20);
  return {
    kind: 'byte',
    index: diffIdx,
    actualPreview: clipPreview(JSON.stringify(actual.slice(start, cIdx + 40)), 120),
    expectedPreview: clipPreview(JSON.stringify(expected.slice(start, cIdx + 40)), 120),
    summary: `Exact byte mismatch at byte ${diffIdx} (actual ${aBytes.byteLength} B vs expected ${eBytes.byteLength} B).`,
  };
}

export function compareOutputs(actualRaw, expectedRaw, mode = 'exact', rawOptions = undefined) {
  if (typeof actualRaw !== 'string' || typeof expectedRaw !== 'string') {
    return {
      ok: false,
      match: false,
      mode,
      errorCode: 'INVALID_OUTPUT_TYPE',
      message: 'Actual and expected outputs must be strings.',
      firstDifference: null,
    };
  }
  if (hasInvalidUnicodeSurrogate(actualRaw) || hasInvalidUnicodeSurrogate(expectedRaw)) {
    return {
      ok: false,
      match: false,
      mode,
      errorCode: 'INVALID_ENCODING',
      message: 'Output contains invalid Unicode surrogate code units.',
      firstDifference: null,
    };
  }

  const optCheck = validateComparatorOptions(mode, rawOptions);
  if (!optCheck.ok) {
    return {
      ok: false,
      match: false,
      mode,
      errorCode: optCheck.errorCode,
      message: optCheck.message,
      firstDifference: null,
    };
  }
  const opts = optCheck.options;

  if (mode === 'exact') {
    const aBytes = utf8Encoder.encode(actualRaw);
    const eBytes = utf8Encoder.encode(expectedRaw);
    let same = aBytes.byteLength === eBytes.byteLength;
    if (same) {
      for (let i = 0; i < aBytes.byteLength; i++) {
        if (aBytes[i] !== eBytes[i]) {
          same = false;
          break;
        }
      }
    }
    return {
      ok: true,
      match: same,
      mode,
      options: opts,
      firstDifference: same ? null : firstByteDiff(actualRaw, expectedRaw),
    };
  }

  if (mode === 'normalized_lines') {
    const aLines = normalizeLines(actualRaw);
    const eLines = normalizeLines(expectedRaw);
    const maxLen = Math.max(aLines.length, eLines.length);
    for (let i = 0; i < maxLen; i++) {
      const aLine = i < aLines.length ? aLines[i] : undefined;
      const eLine = i < eLines.length ? eLines[i] : undefined;
      if (aLine !== eLine) {
        return {
          ok: true,
          match: false,
          mode,
          options: opts,
          firstDifference: {
            kind: 'line',
            index: i + 1,
            actualPreview: aLine === undefined ? '<EOF>' : clipPreview(JSON.stringify(aLine)),
            expectedPreview: eLine === undefined ? '<EOF>' : clipPreview(JSON.stringify(eLine)),
            summary: `Line ${i + 1} mismatch (actual ${aLines.length} lines vs expected ${eLines.length} lines).`,
          },
        };
      }
    }
    return { ok: true, match: true, mode, options: opts, firstDifference: null };
  }

  if (mode === 'tokens') {
    const aTokens = tokenizeWhitespace(actualRaw);
    const eTokens = tokenizeWhitespace(expectedRaw);
    const maxLen = Math.max(aTokens.length, eTokens.length);
    for (let i = 0; i < maxLen; i++) {
      const aTok = i < aTokens.length ? aTokens[i] : undefined;
      const eTok = i < eTokens.length ? eTokens[i] : undefined;
      if (aTok !== eTok) {
        return {
          ok: true,
          match: false,
          mode,
          options: opts,
          firstDifference: {
            kind: 'token',
            index: i + 1,
            actualPreview: aTok === undefined ? '<END>' : clipPreview(aTok),
            expectedPreview: eTok === undefined ? '<END>' : clipPreview(eTok),
            summary: `Token #${i + 1} mismatch (actual ${aTokens.length} tokens vs expected ${eTokens.length} tokens).`,
          },
        };
      }
    }
    return { ok: true, match: true, mode, options: opts, firstDifference: null };
  }

  // floating_point
  const aTokens = tokenizeWhitespace(actualRaw);
  const eTokens = tokenizeWhitespace(expectedRaw);
  if (aTokens.length !== eTokens.length) {
    const idx = Math.min(aTokens.length, eTokens.length);
    return {
      ok: true,
      match: false,
      mode,
      options: opts,
      firstDifference: {
        kind: 'token',
        index: idx + 1,
        actualPreview: aTokens[idx] === undefined ? '<END>' : clipPreview(aTokens[idx]),
        expectedPreview: eTokens[idx] === undefined ? '<END>' : clipPreview(eTokens[idx]),
        summary: `Token count mismatch (actual ${aTokens.length} tokens vs expected ${eTokens.length} tokens).`,
      },
    };
  }

  for (let i = 0; i < eTokens.length; i++) {
    const aTok = aTokens[i];
    const eTok = eTokens[i];

    if (NON_FINITE_LITERAL_RE.test(aTok) || NON_FINITE_LITERAL_RE.test(eTok)) {
      return {
        ok: true,
        match: false,
        mode,
        options: opts,
        errorCode: 'NON_FINITE_NUMBER',
        firstDifference: {
          kind: 'token',
          index: i + 1,
          actualPreview: clipPreview(aTok),
          expectedPreview: clipPreview(eTok),
          summary: `Token #${i + 1}: NaN and Infinity are rejected in floating_point mode.`,
        },
      };
    }

    const aIsNum = FINITE_NUMBER_TOKEN_RE.test(aTok);
    const eIsNum = FINITE_NUMBER_TOKEN_RE.test(eTok);

    if (aIsNum && eIsNum) {
      const aVal = Number(aTok);
      const eVal = Number(eTok);
      if (!Number.isFinite(aVal) || !Number.isFinite(eVal)) {
        return {
          ok: true,
          match: false,
          mode,
          options: opts,
          errorCode: 'NON_FINITE_NUMBER',
          firstDifference: {
            kind: 'token',
            index: i + 1,
            actualPreview: clipPreview(aTok),
            expectedPreview: clipPreview(eTok),
            summary: `Token #${i + 1}: numeric overflow or non-finite value rejected.`,
          },
        };
      }
      const allowed = Math.max(opts.absTol, opts.relTol * Math.abs(eVal));
      const diff = Math.abs(aVal - eVal);
      if (!(diff <= allowed)) {
        return {
          ok: true,
          match: false,
          mode,
          options: opts,
          firstDifference: {
            kind: 'token',
            index: i + 1,
            actualPreview: clipPreview(aTok),
            expectedPreview: clipPreview(eTok),
            summary: `Token #${i + 1} outside tolerance (|a - e|=${diff.toExponential(3)}, max allowed=${allowed.toExponential(3)}).`,
          },
        };
      }
      continue;
    }

    if (aIsNum !== eIsNum || aTok !== eTok) {
      return {
        ok: true,
        match: false,
        mode,
        options: opts,
        firstDifference: {
          kind: 'token',
          index: i + 1,
          actualPreview: clipPreview(aTok),
          expectedPreview: clipPreview(eTok),
          summary: `Token #${i + 1} mismatch (expected ${eIsNum ? 'number' : 'text'} token).`,
        },
      };
    }
  }

  return { ok: true, match: true, mode, options: opts, firstDifference: null };
}
