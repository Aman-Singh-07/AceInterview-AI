/**
 * AceInterview AI — Browser-Local Practice Drafts, Recovery Guidance, and
 * Progressive Hint State (Phase 5F)
 *
 * Pure ES module: ZERO DOM dependencies, ZERO network calls, ZERO uploads.
 * Never persists test pass/fail results, scores, or official assessment state
 * as current results. Recovers cleanly from corrupted or oversized storage.
 */

export const DRAFT_SCHEMA_VERSION = '1.0';
export const DRAFTS_STORAGE_KEY = 'ace_practice_drafts_v1';

export const RECOVERY_LIMITS = Object.freeze({
  maxDraftProblems: 12,
  maxCodeChars: 10000,
  maxStdinChars: 65536,
  maxTotalDraftBytes: 524288, // 512 KiB
});

const ALLOWED_LANGUAGES = new Set(['javascript', 'python', 'cpp', 'java']);
const ALLOWED_PROVENANCE = new Set(['curated_verified', 'ai_generated', 'ai_partial', 'fallback']);
const PROBLEM_ID_RE = /^[A-Za-z0-9_-]{4,80}$/;

const ALLOWED_DRAFT_KEYS = new Set([
  'schemaVersion',
  'problemId',
  'problemTitle',
  'provenance',
  'language',
  'code',
  'stdin',
  'savedAt',
]);

function utf8Bytes(str) {
  return new TextEncoder().encode(String(str || '')).byteLength;
}

export function validateDraftRecord(raw) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
    return { ok: false, errorCode: 'INVALID_DRAFT', message: 'Draft must be an object.' };
  }
  const keys = Object.keys(raw);
  for (let i = 0; i < keys.length; i++) {
    if (!ALLOWED_DRAFT_KEYS.has(keys[i])) {
      return { ok: false, errorCode: 'UNKNOWN_FIELD', message: `Unexpected draft field: ${keys[i]}.` };
    }
  }
  if (raw.schemaVersion !== DRAFT_SCHEMA_VERSION) {
    return { ok: false, errorCode: 'SCHEMA_VERSION_MISMATCH', message: 'Unsupported draft schema version.' };
  }
  if (typeof raw.problemId !== 'string' || !PROBLEM_ID_RE.test(raw.problemId)) {
    return { ok: false, errorCode: 'INVALID_PROBLEM_ID', message: 'Invalid problemId in draft.' };
  }
  if (typeof raw.problemTitle !== 'string' || !raw.problemTitle.trim() || raw.problemTitle.length > 200) {
    return { ok: false, errorCode: 'INVALID_TITLE', message: 'Invalid problemTitle in draft.' };
  }
  if (typeof raw.provenance !== 'string' || !ALLOWED_PROVENANCE.has(raw.provenance)) {
    return { ok: false, errorCode: 'INVALID_PROVENANCE', message: 'Invalid provenance in draft.' };
  }
  if (typeof raw.language !== 'string' || !ALLOWED_LANGUAGES.has(raw.language)) {
    return { ok: false, errorCode: 'INVALID_LANGUAGE', message: 'Invalid language in draft.' };
  }
  if (typeof raw.code !== 'string' || raw.code.length > RECOVERY_LIMITS.maxCodeChars) {
    return { ok: false, errorCode: 'INVALID_CODE', message: 'Invalid or oversized draft code.' };
  }
  if (typeof raw.stdin !== 'string' || raw.stdin.length > RECOVERY_LIMITS.maxStdinChars) {
    return { ok: false, errorCode: 'INVALID_STDIN', message: 'Invalid or oversized draft stdin.' };
  }
  if (typeof raw.savedAt !== 'number' || !Number.isFinite(raw.savedAt) || raw.savedAt < 0) {
    return { ok: false, errorCode: 'INVALID_TIMESTAMP', message: 'Invalid draft timestamp.' };
  }
  return {
    ok: true,
    value: {
      schemaVersion: DRAFT_SCHEMA_VERSION,
      problemId: raw.problemId,
      problemTitle: raw.problemTitle.trim(),
      provenance: raw.provenance,
      language: raw.language,
      code: raw.code,
      stdin: raw.stdin,
      savedAt: Math.round(raw.savedAt),
    },
  };
}

function readDraftEnvelope(storage) {
  if (!storage || typeof storage.getItem !== 'function') {
    return { ok: false, reason: 'STORAGE_UNAVAILABLE', env: null };
  }
  let raw;
  try {
    raw = storage.getItem(DRAFTS_STORAGE_KEY);
  } catch (_) {
    return { ok: false, reason: 'STORAGE_READ_ERROR', env: null };
  }
  if (raw === null || raw === undefined || raw === '') {
    return { ok: true, empty: true, reset: false, env: { schemaVersion: DRAFT_SCHEMA_VERSION, byProblem: {} } };
  }
  if (utf8Bytes(raw) > RECOVERY_LIMITS.maxTotalDraftBytes) {
    try { storage.removeItem(DRAFTS_STORAGE_KEY); } catch (_) {}
    return { ok: true, empty: true, reset: true, env: { schemaVersion: DRAFT_SCHEMA_VERSION, byProblem: {} } };
  }
  let parsed;
  try {
    parsed = JSON.parse(raw);
  } catch (_) {
    try { storage.removeItem(DRAFTS_STORAGE_KEY); } catch (_) {}
    return { ok: true, empty: true, reset: true, env: { schemaVersion: DRAFT_SCHEMA_VERSION, byProblem: {} } };
  }
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed) || parsed.schemaVersion !== DRAFT_SCHEMA_VERSION || !parsed.byProblem || typeof parsed.byProblem !== 'object' || Array.isArray(parsed.byProblem)) {
    try { storage.removeItem(DRAFTS_STORAGE_KEY); } catch (_) {}
    return { ok: true, empty: true, reset: true, env: { schemaVersion: DRAFT_SCHEMA_VERSION, byProblem: {} } };
  }
  const clean = {};
  let droppedAny = false;
  const entries = Object.entries(parsed.byProblem);
  for (let i = 0; i < entries.length; i++) {
    const [pid, rec] = entries[i];
    if (!PROBLEM_ID_RE.test(pid)) {
      droppedAny = true;
      continue;
    }
    const check = validateDraftRecord(rec);
    if (check.ok && check.value.problemId === pid) {
      clean[pid] = check.value;
    } else {
      droppedAny = true;
    }
  }
  return { ok: true, empty: false, reset: droppedAny, env: { schemaVersion: DRAFT_SCHEMA_VERSION, byProblem: clean } };
}

function writeDraftEnvelope(storage, env) {
  if (!storage || typeof storage.setItem !== 'function') {
    return { ok: false, errorCode: 'STORAGE_UNAVAILABLE' };
  }
  // Keep newest maxDraftProblems entries deterministically
  const sorted = Object.values(env.byProblem).sort((a, b) => b.savedAt - a.savedAt);
  const trimmed = {};
  for (let i = 0; i < Math.min(sorted.length, RECOVERY_LIMITS.maxDraftProblems); i++) {
    trimmed[sorted[i].problemId] = sorted[i];
  }
  let payload = { schemaVersion: DRAFT_SCHEMA_VERSION, byProblem: trimmed };
  let serialized = JSON.stringify(payload);
  while (utf8Bytes(serialized) > RECOVERY_LIMITS.maxTotalDraftBytes && sorted.length > 1) {
    sorted.pop();
    const smaller = {};
    for (let i = 0; i < sorted.length; i++) smaller[sorted[i].problemId] = sorted[i];
    payload = { schemaVersion: DRAFT_SCHEMA_VERSION, byProblem: smaller };
    serialized = JSON.stringify(payload);
  }
  if (utf8Bytes(serialized) > RECOVERY_LIMITS.maxTotalDraftBytes) {
    return { ok: false, errorCode: 'DRAFT_TOO_LARGE' };
  }
  try {
    storage.setItem(DRAFTS_STORAGE_KEY, serialized);
    return { ok: true };
  } catch (_) {
    return { ok: false, errorCode: 'STORAGE_WRITE_ERROR' };
  }
}

export function savePracticeDraft(storage, draft) {
  const check = validateDraftRecord({
    schemaVersion: DRAFT_SCHEMA_VERSION,
    savedAt: Date.now(),
    ...draft,
  });
  if (!check.ok) return check;
  const read = readDraftEnvelope(storage);
  if (!read.ok) return { ok: false, errorCode: read.reason };
  read.env.byProblem[check.value.problemId] = check.value;
  const wr = writeDraftEnvelope(storage, read.env);
  if (!wr.ok) return wr;
  return { ok: true, value: check.value, reset: Boolean(read.reset) };
}

export function loadPracticeDraft(storage, problemId) {
  if (typeof problemId !== 'string' || !PROBLEM_ID_RE.test(problemId)) {
    return { ok: false, draft: null, reset: false };
  }
  const read = readDraftEnvelope(storage);
  if (!read.ok) return { ok: false, draft: null, reset: false, reason: read.reason };
  const draft = read.env.byProblem[problemId] || null;
  return { ok: true, draft, reset: Boolean(read.reset) };
}

export function listPracticeDrafts(storage) {
  const read = readDraftEnvelope(storage);
  if (!read.ok) return { ok: false, drafts: [], reset: false, reason: read.reason };
  const drafts = Object.values(read.env.byProblem).sort((a, b) => b.savedAt - a.savedAt);
  return { ok: true, drafts, reset: Boolean(read.reset) };
}

export function deletePracticeDraft(storage, problemId) {
  if (typeof problemId !== 'string' || !PROBLEM_ID_RE.test(problemId)) {
    return { ok: false };
  }
  const read = readDraftEnvelope(storage);
  if (!read.ok) return { ok: false };
  delete read.env.byProblem[problemId];
  return writeDraftEnvelope(storage, read.env);
}

// ---------------------------------------------------------------------------
// Recovery Guidance Formatter (plain language, zero fabricated success)
// ---------------------------------------------------------------------------

export function buildRecoveryGuidance(errorKind, context = {}) {
  const lang = typeof context.language === 'string' && context.language ? context.language : 'selected language';
  switch (errorKind) {
    case 'origin_missing':
      return {
        tone: 'warning',
        title: 'Local Runner Unavailable',
        message: 'Browser execution is disabled because CODE_RUNNER_ORIGIN is missing or invalid. You can still browse problems, reveal hints, edit drafts, manage custom tests, or submit code for AI static review.',
        canRestartRunner: false,
        canRetryRun: false,
      };
    case 'init_failure':
      return {
        tone: 'danger',
        title: `${lang} Runtime Failed to Initialize`,
        message: 'The isolated browser runtime did not finish loading. Check your network/cache availability and click Restart Runner to rebuild the worker. Your code and custom tests are preserved.',
        canRestartRunner: true,
        canRetryRun: true,
      };
    case 'worker_crash':
    case 'watchdog_timeout':
      return {
        tone: 'danger',
        title: 'Execution Worker Interrupted',
        message: 'The sandboxed worker stopped or stopped responding and was terminated safely. Click Restart Runner before running tests again. No incomplete test was marked as passed.',
        canRestartRunner: true,
        canRetryRun: true,
      };
    case 'compile_timeout':
      return {
        tone: 'warning',
        title: 'Compilation Timed Out',
        message: `Compiling ${lang} exceeded the timeout limit and the worker was stopped. Simplify heavy template/macro code or click Restart Runner and try again.`,
        canRestartRunner: true,
        canRetryRun: true,
      };
    case 'exec_timeout':
      return {
        tone: 'warning',
        title: 'Execution Timed Out',
        message: 'Your program exceeded the browser execution time limit and was stopped. Check for infinite loops or high time complexity, then re-run.',
        canRestartRunner: false,
        canRetryRun: true,
      };
    case 'cancelled':
      return {
        tone: 'secondary',
        title: 'Execution Cancelled',
        message: 'The run was stopped by you. Cancelled and unexecuted tests are never counted as passing. Click Run All Tests or Run Code when ready to try again.',
        canRestartRunner: false,
        canRetryRun: true,
      };
    case 'partial_batch':
      return {
        tone: 'warning',
        title: 'Incomplete Practice Batch',
        message: 'Only completed tests are included in the local percentage. Review cancelled or unexecuted cases before continuing.',
        canRestartRunner: false,
        canRetryRun: true,
      };
    case 'storage_corrupt':
      return {
        tone: 'warning',
        title: 'Local Practice Storage Reset',
        message: 'Corrupted or outdated local browser data was safely cleared. Valid fresh data can now be saved locally without affecting server assessments.',
        canRestartRunner: false,
        canRetryRun: false,
      };
    default:
      return {
        tone: 'danger',
        title: 'Execution Error',
        message: 'The browser run could not complete. Inspect diagnostics, or click Restart Runner to reset the isolated worker safely.',
        canRestartRunner: true,
        canRetryRun: true,
      };
  }
}

// ---------------------------------------------------------------------------
// Progressive Staged Hints State Machine (explicit opt-in only)
// ---------------------------------------------------------------------------

const HINT_STAGE_LABELS = Object.freeze([
  'Observation',
  'Approach / Data Structure',
  'Implementation Idea',
]);

export function createHintStepperState(rawHints) {
  const hints = Array.isArray(rawHints)
    ? rawHints.filter((h) => typeof h === 'string' && h.trim().length > 0).map((h) => h.trim())
    : [];
  return {
    hints,
    revealedCount: 0,
    totalCount: hints.length,
    stageLabels: hints.map((_, idx) => HINT_STAGE_LABELS[idx] || `Hint ${idx + 1}`),
  };
}

export function revealNextHint(state) {
  if (!state || !Array.isArray(state.hints)) return createHintStepperState([]);
  const next = Math.min(state.hints.length, (Number(state.revealedCount) || 0) + 1);
  return {
    ...state,
    revealedCount: next,
  };
}

export function resetHints(state) {
  if (!state || !Array.isArray(state.hints)) return createHintStepperState([]);
  return {
    ...state,
    revealedCount: 0,
  };
}
