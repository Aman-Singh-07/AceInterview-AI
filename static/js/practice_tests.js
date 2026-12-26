/**
 * AceInterview AI — Local Practice Test-Case Schema, Result Classification,
 * and Bounded Browser-Local Persistence (Phase 5D-C)
 *
 * Pure ES module: ZERO DOM dependencies, ZERO network calls.
 * Never stores candidate source code, API keys, or auth tokens.
 * Never writes or implies official server-verified scores.
 */

import {
  COMPARISON_MODES,
  DEFAULT_FLOAT_ABS_TOL,
  DEFAULT_FLOAT_REL_TOL,
  compareOutputs,
  hasInvalidUnicodeSurrogate,
  utf8ByteLength,
  validateComparatorOptions,
} from './practice_comparators.js';

export const PRACTICE_SCHEMA_VERSION = '1.0';
export const TESTS_STORAGE_KEY = 'ace_practice_tests_v1';
export const HISTORY_STORAGE_KEY = 'ace_practice_history_v1';

export const PROVENANCE_VALUES = Object.freeze(['user_defined', 'curated_verified']);
export const TEST_STATUSES = Object.freeze([
  'PASSED',
  'WRONG_ANSWER',
  'COMPILATION_ERROR',
  'RUNTIME_ERROR',
  'TIME_LIMIT_EXCEEDED',
  'OUTPUT_LIMIT_EXCEEDED',
  'CANCELLED',
  'INTERNAL_ERROR',
]);

export const PRACTICE_LIMITS = Object.freeze({
  maxNameChars: 100,
  maxDescriptionChars: 400,
  maxStdinBytes: 65536,
  maxExpectedBytes: 65536,
  maxTestCasesPerProblem: 10,
  maxTotalStorageBytes: 1048576, // 1 MiB
  maxHistoryEntriesPerProblem: 15,
  maxHistoryProblems: 20,
  maxStoredProblems: 20,
});

const PROVENANCE_SET = new Set(PROVENANCE_VALUES);
const MODE_SET = new Set(COMPARISON_MODES);
const TEST_STATUS_SET = new Set(TEST_STATUSES);
const TEST_ID_RE = /^[A-Za-z0-9_-]{4,64}$/;
const PROBLEM_KEY_RE = /^[A-Za-z0-9_-]{4,80}$/;

const ALLOWED_CASE_KEYS = new Set([
  'schemaVersion',
  'testCaseId',
  'name',
  'stdin',
  'expectedStdout',
  'comparisonMode',
  'comparatorOptions',
  'provenance',
  'description',
]);

const ALLOWED_HISTORY_ENTRY_KEYS = new Set([
  'schemaVersion',
  'runId',
  'savedAt',
  'language',
  'total',
  'completed',
  'executed',
  'passed',
  'failed',
  'errors',
  'cancelled',
  'unexecuted',
  'isComplete',
  'isPartial',
  'percentage',
  'totalDurationMs',
  'localPracticeOnly',
]);

export function sanitizeProblemKey(rawProblemId) {
  if (typeof rawProblemId === 'string' && PROBLEM_KEY_RE.test(rawProblemId.trim())) {
    return rawProblemId.trim();
  }
  return null;
}

export function generateTestCaseId() {
  if (globalThis.crypto && typeof globalThis.crypto.randomUUID === 'function') {
    return `tc_${globalThis.crypto.randomUUID().replace(/-/g, '').slice(0, 16)}`;
  }
  return `tc_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 10)}`;
}

export function makeUserTestCase(overrides = {}) {
  const mode = MODE_SET.has(overrides.comparisonMode) ? overrides.comparisonMode : 'normalized_lines';
  const base = {
    schemaVersion: PRACTICE_SCHEMA_VERSION,
    testCaseId: overrides.testCaseId || generateTestCaseId(),
    name: overrides.name ?? 'Custom Test Case',
    stdin: overrides.stdin ?? '',
    expectedStdout: overrides.expectedStdout ?? '',
    comparisonMode: mode,
    provenance: 'user_defined',
  };
  if (mode === 'floating_point') {
    base.comparatorOptions = overrides.comparatorOptions || {
      absTol: DEFAULT_FLOAT_ABS_TOL,
      relTol: DEFAULT_FLOAT_REL_TOL,
    };
  }
  if (overrides.description) {
    base.description = String(overrides.description);
  }
  return base;
}

export function isCuratedTestCase(tc) {
  return Boolean(tc && typeof tc === 'object' && tc.provenance === 'curated_verified');
}

export function duplicateCuratedAsCustom(tc) {
  const check = validateTestCase(tc);
  if (!check.ok) return null;
  const src = check.value;
  const baseName = `${src.name} (Custom Copy)`.slice(0, PRACTICE_LIMITS.maxNameChars);
  return makeUserTestCase({
    name: baseName,
    stdin: src.stdin,
    expectedStdout: src.expectedStdout,
    comparisonMode: src.comparisonMode,
    comparatorOptions: src.comparatorOptions ? { ...src.comparatorOptions } : undefined,
    description: src.description,
  });
}

export function mergeCuratedAndCustomTests(curatedRaw, customRaw) {
  const curated = [];
  const seen = new Set();
  if (Array.isArray(curatedRaw)) {
    for (let i = 0; i < curatedRaw.length && curated.length < PRACTICE_LIMITS.maxTestCasesPerProblem; i++) {
      const check = validateTestCase(curatedRaw[i]);
      if (check.ok && check.value.provenance === 'curated_verified' && !seen.has(check.value.testCaseId)) {
        seen.add(check.value.testCaseId);
        curated.push(check.value);
      }
    }
  }
  const custom = [];
  if (Array.isArray(customRaw)) {
    for (let i = 0; i < customRaw.length && (curated.length + custom.length) < PRACTICE_LIMITS.maxTestCasesPerProblem; i++) {
      const check = validateTestCase(customRaw[i]);
      if (check.ok && check.value.provenance === 'user_defined' && !seen.has(check.value.testCaseId)) {
        seen.add(check.value.testCaseId);
        custom.push(check.value);
      }
    }
  }
  return {
    curated,
    custom,
    combined: [...curated, ...custom],
    remainingSlots: Math.max(0, PRACTICE_LIMITS.maxTestCasesPerProblem - curated.length - custom.length),
  };
}

export function validateTestCase(raw) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
    return { ok: false, errorCode: 'INVALID_SCHEMA', message: 'Test case must be a plain object.' };
  }
  const keys = Object.keys(raw);
  for (let i = 0; i < keys.length; i++) {
    if (!ALLOWED_CASE_KEYS.has(keys[i])) {
      return { ok: false, errorCode: 'UNKNOWN_FIELD', message: `Unexpected test-case field: ${keys[i]}.` };
    }
  }
  if (raw.schemaVersion !== PRACTICE_SCHEMA_VERSION) {
    return {
      ok: false,
      errorCode: 'SCHEMA_VERSION_MISMATCH',
      message: `Unsupported test-case schemaVersion: ${String(raw.schemaVersion)}.`,
    };
  }
  if (typeof raw.testCaseId !== 'string' || !TEST_ID_RE.test(raw.testCaseId)) {
    return { ok: false, errorCode: 'INVALID_TEST_ID', message: 'Invalid testCaseId format.' };
  }
  if (typeof raw.name !== 'string') {
    return { ok: false, errorCode: 'INVALID_NAME', message: 'Test case name must be a string.' };
  }
  const cleanedName = raw.name.trim();
  if (cleanedName.length === 0 || cleanedName.length > PRACTICE_LIMITS.maxNameChars) {
    return {
      ok: false,
      errorCode: 'INVALID_NAME',
      message: `Test case name must be 1..${PRACTICE_LIMITS.maxNameChars} characters.`,
    };
  }
  if (hasInvalidUnicodeSurrogate(cleanedName)) {
    return { ok: false, errorCode: 'INVALID_ENCODING', message: 'Test case name contains invalid Unicode.' };
  }

  // Note: empty string "" is a VALID stdin and a VALID expectedStdout.
  if (typeof raw.stdin !== 'string') {
    return { ok: false, errorCode: 'INVALID_STDIN', message: 'stdin must be a string.' };
  }
  if (hasInvalidUnicodeSurrogate(raw.stdin)) {
    return { ok: false, errorCode: 'INVALID_ENCODING', message: 'stdin contains invalid Unicode surrogates.' };
  }
  if (utf8ByteLength(raw.stdin) > PRACTICE_LIMITS.maxStdinBytes) {
    return {
      ok: false,
      errorCode: 'STDIN_TOO_LARGE',
      message: `stdin exceeds ${PRACTICE_LIMITS.maxStdinBytes} bytes.`,
    };
  }

  if (typeof raw.expectedStdout !== 'string') {
    return { ok: false, errorCode: 'INVALID_EXPECTED_STDOUT', message: 'expectedStdout must be a string.' };
  }
  if (hasInvalidUnicodeSurrogate(raw.expectedStdout)) {
    return { ok: false, errorCode: 'INVALID_ENCODING', message: 'expectedStdout contains invalid Unicode surrogates.' };
  }
  if (utf8ByteLength(raw.expectedStdout) > PRACTICE_LIMITS.maxExpectedBytes) {
    return {
      ok: false,
      errorCode: 'EXPECTED_TOO_LARGE',
      message: `expectedStdout exceeds ${PRACTICE_LIMITS.maxExpectedBytes} bytes.`,
    };
  }

  if (typeof raw.comparisonMode !== 'string' || !MODE_SET.has(raw.comparisonMode)) {
    return {
      ok: false,
      errorCode: 'INVALID_COMPARISON_MODE',
      message: `Unsupported comparisonMode: ${String(raw.comparisonMode)}.`,
    };
  }

  const optCheck = validateComparatorOptions(raw.comparisonMode, raw.comparatorOptions);
  if (!optCheck.ok) {
    return optCheck;
  }

  if (typeof raw.provenance !== 'string' || !PROVENANCE_SET.has(raw.provenance)) {
    return {
      ok: false,
      errorCode: 'INVALID_PROVENANCE',
      message: `Unsupported provenance: ${String(raw.provenance)}.`,
    };
  }

  let description;
  if (raw.description !== undefined) {
    if (typeof raw.description !== 'string') {
      return { ok: false, errorCode: 'INVALID_DESCRIPTION', message: 'description must be a string.' };
    }
    if (hasInvalidUnicodeSurrogate(raw.description)) {
      return { ok: false, errorCode: 'INVALID_ENCODING', message: 'description contains invalid Unicode.' };
    }
    if (raw.description.length > PRACTICE_LIMITS.maxDescriptionChars) {
      return {
        ok: false,
        errorCode: 'INVALID_DESCRIPTION',
        message: `description exceeds ${PRACTICE_LIMITS.maxDescriptionChars} characters.`,
      };
    }
    description = raw.description.trim();
  }

  const normalized = {
    schemaVersion: PRACTICE_SCHEMA_VERSION,
    testCaseId: raw.testCaseId,
    name: cleanedName,
    stdin: raw.stdin,
    expectedStdout: raw.expectedStdout,
    comparisonMode: raw.comparisonMode,
    provenance: raw.provenance,
  };
  if (raw.comparisonMode === 'floating_point') {
    normalized.comparatorOptions = optCheck.options;
  }
  if (description) {
    normalized.description = description;
  }
  return { ok: true, value: normalized };
}

export function validateTestSuite(rawCases) {
  if (!Array.isArray(rawCases)) {
    return { ok: false, errorCode: 'INVALID_SUITE', message: 'Test suite must be an array.' };
  }
  if (rawCases.length > PRACTICE_LIMITS.maxTestCasesPerProblem) {
    return {
      ok: false,
      errorCode: 'TOO_MANY_TESTS',
      message: `Maximum ${PRACTICE_LIMITS.maxTestCasesPerProblem} test cases allowed per problem.`,
    };
  }
  const seenIds = new Set();
  const normalized = [];
  for (let i = 0; i < rawCases.length; i++) {
    const check = validateTestCase(rawCases[i]);
    if (!check.ok) {
      return { ok: false, errorCode: check.errorCode, message: `Case #${i + 1}: ${check.message}` };
    }
    if (seenIds.has(check.value.testCaseId)) {
      return { ok: false, errorCode: 'DUPLICATE_TEST_ID', message: `Duplicate testCaseId: ${check.value.testCaseId}.` };
    }
    seenIds.add(check.value.testCaseId);
    normalized.push(check.value);
  }
  const totalBytes = utf8ByteLength(JSON.stringify(normalized));
  if (totalBytes > PRACTICE_LIMITS.maxTotalStorageBytes) {
    return {
      ok: false,
      errorCode: 'SUITE_TOO_LARGE',
      message: `Test suite exceeds ${PRACTICE_LIMITS.maxTotalStorageBytes} bytes.`,
    };
  }
  return { ok: true, value: normalized, bytes: totalBytes };
}

export function classifyTestResult(execResult, testCase) {
  const tcCheck = validateTestCase(testCase);
  if (!tcCheck.ok) {
    return {
      testCaseId: testCase?.testCaseId || 'invalid',
      name: testCase?.name || 'Invalid test case',
      status: 'INTERNAL_ERROR',
      durationMs: 0,
      compileMs: 0,
      runMs: 0,
      exitCode: null,
      expectedStdout: '',
      actualStdout: '',
      stderr: tcCheck.message,
      truncated: false,
      cachedCompile: false,
      firstDifference: null,
      comparisonMode: testCase?.comparisonMode || 'exact',
      provenance: 'user_defined',
    };
  }
  const tc = tcCheck.value;
  const r = execResult && typeof execResult === 'object' ? execResult : {};
  const actualStdout = typeof r.stdout === 'string' ? r.stdout : '';
  const stderr = typeof r.stderr === 'string' ? r.stderr : '';
  const truncated = Boolean(r.truncated);
  const exitCode = r.exitCode !== undefined ? r.exitCode : null;
  const durationMs = Number.isFinite(r.durationMs) ? r.durationMs : 0;
  const compileMs = Number.isFinite(r.compileMs) ? r.compileMs : 0;
  const runMs = Number.isFinite(r.runMs) ? r.runMs : 0;
  const cachedCompile = Boolean(r.cachedCompile);

  const base = {
    testCaseId: tc.testCaseId,
    name: tc.name,
    durationMs,
    compileMs,
    runMs,
    exitCode,
    expectedStdout: tc.expectedStdout,
    actualStdout,
    stderr,
    truncated,
    cachedCompile,
    firstDifference: null,
    comparisonMode: tc.comparisonMode,
    provenance: tc.provenance,
  };

  if (r.type === 'RUN_CANCEL' || r.status === 'CANCELLED') {
    return { ...base, status: 'CANCELLED' };
  }
  if (r.type === 'RUN_TIMEOUT' || r.status === 'TIME_LIMIT_EXCEEDED') {
    return {
      ...base,
      status: 'TIME_LIMIT_EXCEEDED',
      stderr: stderr || r.message || 'Execution exceeded time limit.',
    };
  }
  if (r.type === 'RUN_ERROR' || r.status === 'INTERNAL_ERROR' || r.status === 'INVALID_REQUEST') {
    return {
      ...base,
      status: 'INTERNAL_ERROR',
      stderr: stderr || r.message || 'Runner execution error.',
    };
  }
  if (r.status === 'COMPILATION_ERROR') {
    return { ...base, status: 'COMPILATION_ERROR' };
  }
  // Never mark truncated output as PASSED.
  if (r.status === 'OUTPUT_LIMIT_EXCEEDED' || truncated) {
    return { ...base, status: 'OUTPUT_LIMIT_EXCEEDED', truncated: true };
  }
  // Never mark non-zero exit status as PASSED even if stdout matches expected output.
  if (r.status === 'RUNTIME_ERROR' || (exitCode !== null && exitCode !== 0)) {
    return { ...base, status: 'RUNTIME_ERROR' };
  }
  if (r.status !== 'OK' || exitCode !== 0) {
    return { ...base, status: 'INTERNAL_ERROR', stderr: stderr || `Unexpected status: ${String(r.status)}` };
  }

  const cmp = compareOutputs(actualStdout, tc.expectedStdout, tc.comparisonMode, tc.comparatorOptions);
  if (!cmp.ok) {
    return { ...base, status: 'INTERNAL_ERROR', stderr: cmp.message || 'Comparator error.' };
  }
  if (cmp.match) {
    return { ...base, status: 'PASSED', firstDifference: null };
  }
  return { ...base, status: 'WRONG_ANSWER', firstDifference: cmp.firstDifference };
}

export function computePracticeSummary(results, totalConfigured = 0) {
  const list = Array.isArray(results) ? results : [];
  const seenIds = new Set();
  let completed = 0;
  let passed = 0;
  let failed = 0;
  let errors = 0;
  let cancelled = 0;
  let totalDurationMs = 0;

  for (let i = 0; i < list.length; i++) {
    const r = list[i];
    if (!r || typeof r !== 'object' || !TEST_STATUS_SET.has(r.status)) continue;
    if (typeof r.testCaseId === 'string' && r.testCaseId.length > 0) {
      if (seenIds.has(r.testCaseId)) continue;
      seenIds.add(r.testCaseId);
    }
    totalDurationMs += Number.isFinite(r.durationMs) && r.durationMs >= 0 ? r.durationMs : 0;
    if (r.status === 'CANCELLED') {
      cancelled++;
      continue;
    }
    completed++;
    if (r.status === 'PASSED') passed++;
    else if (r.status === 'WRONG_ANSWER') failed++;
    else errors++;
  }

  const safeConfigured = Number.isInteger(totalConfigured) && totalConfigured >= 0 ? totalConfigured : 0;
  const total = Math.max(safeConfigured, completed + cancelled);
  const unexecuted = Math.max(0, total - completed - cancelled);
  const percentage = completed === 0 ? null : Math.round((passed / completed) * 1000) / 10;
  const isComplete = total > 0 && completed === total && cancelled === 0 && unexecuted === 0;
  const isPartial = !isComplete && (completed > 0 || cancelled > 0 || unexecuted > 0);

  return {
    total,
    completed,
    executed: completed,
    passed,
    failed,
    errors,
    cancelled,
    unexecuted,
    totalDurationMs: Math.round(totalDurationMs),
    percentage,
    isComplete,
    isPartial,
    localPracticeOnly: true,
    serverVerified: false,
  };
}

export function normalizeAndValidateSummary(raw) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
    return { ok: false, errorCode: 'INVALID_SUMMARY', message: 'Summary must be an object.' };
  }
  const intFields = ['total', 'passed', 'failed', 'errors', 'cancelled'];
  for (const field of intFields) {
    if (!Number.isInteger(raw[field]) || raw[field] < 0 || raw[field] > 100) {
      return { ok: false, errorCode: 'INVALID_COUNT', message: `Invalid ${field} count.` };
    }
  }
  const rawCompleted = raw.completed !== undefined ? raw.completed : raw.executed;
  if (!Number.isInteger(rawCompleted) || rawCompleted < 0 || rawCompleted > 100) {
    return { ok: false, errorCode: 'INVALID_COUNT', message: 'Invalid completed/executed count.' };
  }
  if (raw.executed !== undefined && (!Number.isInteger(raw.executed) || raw.executed !== rawCompleted)) {
    return { ok: false, errorCode: 'INCONSISTENT_COUNTS', message: 'executed must match completed.' };
  }
  const { total, passed, failed, errors, cancelled } = raw;
  const completed = rawCompleted;
  if (passed + failed + errors !== completed) {
    return { ok: false, errorCode: 'INCONSISTENT_COUNTS', message: 'passed + failed + errors must equal completed.' };
  }
  if (completed + cancelled > total) {
    return { ok: false, errorCode: 'INCONSISTENT_COUNTS', message: 'completed + cancelled cannot exceed total.' };
  }
  const expectedUnexecuted = Math.max(0, total - completed - cancelled);
  if (raw.unexecuted !== undefined && (!Number.isInteger(raw.unexecuted) || raw.unexecuted !== expectedUnexecuted)) {
    return { ok: false, errorCode: 'INCONSISTENT_COUNTS', message: 'unexecuted count does not match total - completed - cancelled.' };
  }
  const expectedComplete = total > 0 && completed === total && cancelled === 0 && expectedUnexecuted === 0;
  const expectedPartial = !expectedComplete && (completed > 0 || cancelled > 0 || expectedUnexecuted > 0);
  if (raw.isComplete !== undefined && (typeof raw.isComplete !== 'boolean' || raw.isComplete !== expectedComplete)) {
    return { ok: false, errorCode: 'INCONSISTENT_STATE', message: 'isComplete flag is inconsistent with counts.' };
  }
  if (raw.isPartial !== undefined && (typeof raw.isPartial !== 'boolean' || raw.isPartial !== expectedPartial)) {
    return { ok: false, errorCode: 'INCONSISTENT_STATE', message: 'isPartial flag is inconsistent with counts.' };
  }
  const expectedPct = completed === 0 ? null : Math.round((passed / completed) * 1000) / 10;
  if (completed === 0) {
    if (raw.percentage !== null && raw.percentage !== undefined) {
      return { ok: false, errorCode: 'INCONSISTENT_PERCENTAGE', message: 'percentage must be null when completed is 0.' };
    }
  } else if (typeof raw.percentage !== 'number' || !Number.isFinite(raw.percentage) || Math.abs(raw.percentage - expectedPct) > 0.1) {
    return { ok: false, errorCode: 'INCONSISTENT_PERCENTAGE', message: 'percentage does not match passed / completed.' };
  }
  const totalDurationMs = Number.isFinite(raw.totalDurationMs) && raw.totalDurationMs >= 0 ? Math.round(raw.totalDurationMs) : 0;

  return {
    ok: true,
    value: {
      total,
      completed,
      executed: completed,
      passed,
      failed,
      errors,
      cancelled,
      unexecuted: expectedUnexecuted,
      totalDurationMs,
      percentage: expectedPct,
      isComplete: expectedComplete,
      isPartial: expectedPartial,
      localPracticeOnly: true,
      serverVerified: false,
    },
  };
}

export function formatPracticeSummaryDisplay(rawSummary) {
  const checked = normalizeAndValidateSummary(rawSummary);
  if (!checked.ok) {
    return {
      ok: false,
      badgeText: 'Invalid summary',
      badgeVariant: 'bg-secondary text-light',
      statusLabel: 'Invalid Results',
      metrics: [checked.message || 'Summary data was inconsistent.'],
      summary: null,
    };
  }
  const s = checked.value;
  let badgeText;
  let badgeVariant;
  let statusLabel;

  if (s.completed === 0) {
    badgeText = 'No tests completed';
    badgeVariant = 'bg-secondary text-light';
    statusLabel = s.cancelled > 0 ? 'Cancelled' : 'No tests completed';
  } else if (s.isComplete && s.passed === s.total) {
    badgeText = `${s.percentage}% local practice`;
    badgeVariant = 'bg-success text-light';
    statusLabel = 'Complete';
  } else if (s.isComplete) {
    badgeText = `${s.percentage}% local practice`;
    badgeVariant = 'bg-warning text-dark';
    statusLabel = 'Complete';
  } else {
    const noun = s.completed === 1 ? 'test' : 'tests';
    badgeText = `Partial Results — ${s.percentage}% of ${s.completed} completed ${noun} (${s.total} total)`;
    badgeVariant = 'bg-warning text-dark';
    statusLabel = 'Partial Results';
  }

  const metrics = [
    `Total: ${s.total}`,
    `Completed: ${s.completed}`,
    `Passed: ${s.passed}`,
    `Failed: ${s.failed}`,
    `Errors: ${s.errors}`,
    `Cancelled: ${s.cancelled}`,
    `Unexecuted: ${s.unexecuted}`,
    `Time: ${s.totalDurationMs} ms`,
  ];

  return { ok: true, badgeText, badgeVariant, statusLabel, metrics, summary: s };
}

export function formatPracticeHistoryEntry(rawEntry) {
  if (!validateHistoryEntry(rawEntry)) return null;
  const checked = normalizeAndValidateSummary(rawEntry);
  if (!checked.ok) return null;
  const s = checked.value;
  let statusLabel;
  let summaryText;

  if (s.completed === 0 && s.cancelled > 0) {
    statusLabel = 'Cancelled';
    summaryText = `Cancelled · 0 completed · ${s.total} total · ${s.cancelled} cancelled · ${s.unexecuted} unexecuted`;
  } else if (s.completed === 0) {
    statusLabel = 'No tests completed';
    summaryText = `No tests completed · ${s.total} total · ${s.unexecuted} unexecuted`;
  } else if (s.isComplete) {
    statusLabel = 'Complete';
    summaryText = `Complete · ${s.passed}/${s.completed} passed (${s.percentage}%)`;
  } else {
    statusLabel = 'Partial';
    summaryText = `Partial · ${s.passed}/${s.completed} completed tests passed (${s.percentage}%) · ${s.total} total · ${s.cancelled} cancelled · ${s.unexecuted} unexecuted`;
  }

  return {
    statusLabel,
    summaryText,
    durationText: `${s.totalDurationMs} ms · local only`,
    summary: s,
  };
}

function safeReadJson(storage, key) {
  if (!storage || typeof storage.getItem !== 'function') {
    return { ok: false, reason: 'STORAGE_UNAVAILABLE', value: null };
  }
  let raw;
  try {
    raw = storage.getItem(key);
  } catch (_) {
    return { ok: false, reason: 'STORAGE_READ_ERROR', value: null };
  }
  if (raw === null || raw === undefined || raw === '') {
    return { ok: true, empty: true, value: null };
  }
  if (utf8ByteLength(raw) > PRACTICE_LIMITS.maxTotalStorageBytes) {
    return { ok: false, reason: 'STORAGE_OVERSIZED', value: null };
  }
  try {
    return { ok: true, empty: false, value: JSON.parse(raw) };
  } catch (_) {
    return { ok: false, reason: 'CORRUPTED_JSON', value: null };
  }
}

function validateTestsEnvelope(obj) {
  if (!obj || typeof obj !== 'object' || Array.isArray(obj)) return null;
  if (obj.schemaVersion !== PRACTICE_SCHEMA_VERSION) return null;
  if (!obj.byProblem || typeof obj.byProblem !== 'object' || Array.isArray(obj.byProblem)) return null;
  const out = {};
  const problemKeys = Object.keys(obj.byProblem);
  for (let i = 0; i < Math.min(problemKeys.length, PRACTICE_LIMITS.maxStoredProblems); i++) {
    const pk = sanitizeProblemKey(problemKeys[i]);
    if (!pk) continue;
    const suiteCheck = validateTestSuite(obj.byProblem[pk]);
    if (suiteCheck.ok) {
      out[pk] = suiteCheck.value;
    }
  }
  return { schemaVersion: PRACTICE_SCHEMA_VERSION, byProblem: out };
}

function validateHistoryEntry(entry) {
  if (!entry || typeof entry !== 'object' || Array.isArray(entry)) return false;
  const keys = Object.keys(entry);
  for (let i = 0; i < keys.length; i++) {
    if (!ALLOWED_HISTORY_ENTRY_KEYS.has(keys[i])) return false;
  }
  if (entry.schemaVersion !== PRACTICE_SCHEMA_VERSION) return false;
  if (typeof entry.runId !== 'string' || !TEST_ID_RE.test(entry.runId)) return false;
  if (typeof entry.savedAt !== 'number' || !Number.isFinite(entry.savedAt)) return false;
  if (!['javascript', 'python', 'cpp', 'java'].includes(entry.language)) return false;
  if (typeof entry.totalDurationMs !== 'number' || !Number.isFinite(entry.totalDurationMs) || entry.totalDurationMs < 0) {
    return false;
  }
  if (entry.localPracticeOnly !== true) return false;
  return normalizeAndValidateSummary(entry).ok;
}

function validateHistoryEnvelope(obj) {
  if (!obj || typeof obj !== 'object' || Array.isArray(obj)) return null;
  if (obj.schemaVersion !== PRACTICE_SCHEMA_VERSION) return null;
  if (!obj.byProblem || typeof obj.byProblem !== 'object' || Array.isArray(obj.byProblem)) return null;
  const out = {};
  const problemKeys = Object.keys(obj.byProblem);
  for (let i = 0; i < Math.min(problemKeys.length, PRACTICE_LIMITS.maxHistoryProblems); i++) {
    const pk = sanitizeProblemKey(problemKeys[i]);
    if (!pk) continue;
    const rawList = obj.byProblem[pk];
    if (!Array.isArray(rawList)) continue;
    const validEntries = rawList.filter(validateHistoryEntry).slice(-PRACTICE_LIMITS.maxHistoryEntriesPerProblem);
    out[pk] = validEntries;
  }
  return { schemaVersion: PRACTICE_SCHEMA_VERSION, byProblem: out };
}

function currentCombinedBytes(storage, overrideKey, overrideSerialized) {
  let total = utf8ByteLength(overrideSerialized);
  const otherKey = overrideKey === TESTS_STORAGE_KEY ? HISTORY_STORAGE_KEY : TESTS_STORAGE_KEY;
  try {
    const otherRaw = storage.getItem(otherKey);
    if (typeof otherRaw === 'string') total += utf8ByteLength(otherRaw);
  } catch (_) {}
  return total;
}

export function loadProblemTests(storage, problemKey) {
  const pk = sanitizeProblemKey(problemKey);
  if (!pk) return { ok: false, cases: [], reset: false, message: 'Invalid problem key.' };
  const read = safeReadJson(storage, TESTS_STORAGE_KEY);
  if (!read.ok) {
    // Graceful recovery on corrupted/oversized storage
    if (storage && typeof storage.removeItem === 'function' && (read.reason === 'CORRUPTED_JSON' || read.reason === 'STORAGE_OVERSIZED')) {
      try { storage.removeItem(TESTS_STORAGE_KEY); } catch (_) {}
      return { ok: true, cases: [], reset: true, message: 'Corrupted custom test storage was safely reset.' };
    }
    return { ok: false, cases: [], reset: false, message: read.reason };
  }
  if (read.empty) return { ok: true, cases: [], reset: false, message: '' };
  const env = validateTestsEnvelope(read.value);
  if (!env) {
    if (storage && typeof storage.removeItem === 'function') {
      try { storage.removeItem(TESTS_STORAGE_KEY); } catch (_) {}
    }
    return { ok: true, cases: [], reset: true, message: 'Outdated or invalid custom test schema was safely reset.' };
  }
  return { ok: true, cases: env.byProblem[pk] ? [...env.byProblem[pk]] : [], reset: false, message: '' };
}

export function saveProblemTests(storage, problemKey, rawCases) {
  const pk = sanitizeProblemKey(problemKey);
  if (!pk) return { ok: false, errorCode: 'INVALID_PROBLEM_KEY', message: 'Invalid problem key.' };
  const suiteCheck = validateTestSuite(rawCases);
  if (!suiteCheck.ok) return suiteCheck;
  if (!storage || typeof storage.setItem !== 'function') {
    return { ok: false, errorCode: 'STORAGE_UNAVAILABLE', message: 'Browser storage is unavailable.' };
  }

  const read = safeReadJson(storage, TESTS_STORAGE_KEY);
  const env = (read.ok && !read.empty && validateTestsEnvelope(read.value)) || {
    schemaVersion: PRACTICE_SCHEMA_VERSION,
    byProblem: {},
  };
  env.byProblem[pk] = suiteCheck.value;
  // Cap retained problem buckets deterministically
  const keys = Object.keys(env.byProblem);
  while (keys.length > PRACTICE_LIMITS.maxStoredProblems) {
    const oldest = keys.shift();
    if (oldest !== pk) delete env.byProblem[oldest];
  }
  const serialized = JSON.stringify(env);
  if (currentCombinedBytes(storage, TESTS_STORAGE_KEY, serialized) > PRACTICE_LIMITS.maxTotalStorageBytes) {
    return {
      ok: false,
      errorCode: 'STORAGE_QUOTA_EXCEEDED',
      message: `Saving these test cases would exceed the ${PRACTICE_LIMITS.maxTotalStorageBytes}-byte local practice limit.`,
    };
  }
  try {
    storage.setItem(TESTS_STORAGE_KEY, serialized);
    return { ok: true, value: suiteCheck.value, bytes: utf8ByteLength(serialized) };
  } catch (_) {
    return { ok: false, errorCode: 'STORAGE_WRITE_ERROR', message: 'Unable to save test cases to browser storage (quota or privacy restriction).' };
  }
}

export function loadPracticeHistory(storage, problemKey) {
  const pk = sanitizeProblemKey(problemKey);
  if (!pk) return { ok: false, entries: [], reset: false };
  const read = safeReadJson(storage, HISTORY_STORAGE_KEY);
  if (!read.ok) {
    if (storage && typeof storage.removeItem === 'function' && (read.reason === 'CORRUPTED_JSON' || read.reason === 'STORAGE_OVERSIZED')) {
      try { storage.removeItem(HISTORY_STORAGE_KEY); } catch (_) {}
      return { ok: true, entries: [], reset: true };
    }
    return { ok: false, entries: [], reset: false };
  }
  if (read.empty) return { ok: true, entries: [], reset: false };
  const env = validateHistoryEnvelope(read.value);
  if (!env) {
    if (storage && typeof storage.removeItem === 'function') {
      try { storage.removeItem(HISTORY_STORAGE_KEY); } catch (_) {}
    }
    return { ok: true, entries: [], reset: true };
  }
  return { ok: true, entries: env.byProblem[pk] ? [...env.byProblem[pk]] : [], reset: false };
}

export function appendPracticeHistory(storage, problemKey, language, summary) {
  const pk = sanitizeProblemKey(problemKey);
  if (!pk || !storage || typeof storage.setItem !== 'function') return { ok: false };
  const checked = normalizeAndValidateSummary(summary);
  if (!checked.ok) return { ok: false, errorCode: checked.errorCode };
  const s = checked.value;
  const entry = {
    schemaVersion: PRACTICE_SCHEMA_VERSION,
    runId: generateTestCaseId(),
    savedAt: Date.now(),
    language,
    total: s.total,
    completed: s.completed,
    executed: s.executed,
    passed: s.passed,
    failed: s.failed,
    errors: s.errors,
    cancelled: s.cancelled,
    unexecuted: s.unexecuted,
    isComplete: s.isComplete,
    isPartial: s.isPartial,
    percentage: s.percentage,
    totalDurationMs: s.totalDurationMs,
    localPracticeOnly: true,
  };
  if (!validateHistoryEntry(entry)) return { ok: false };

  const read = safeReadJson(storage, HISTORY_STORAGE_KEY);
  const env = (read.ok && !read.empty && validateHistoryEnvelope(read.value)) || {
    schemaVersion: PRACTICE_SCHEMA_VERSION,
    byProblem: {},
  };
  const existing = Array.isArray(env.byProblem[pk]) ? env.byProblem[pk] : [];
  existing.push(entry);
  env.byProblem[pk] = existing.slice(-PRACTICE_LIMITS.maxHistoryEntriesPerProblem);

  const keys = Object.keys(env.byProblem);
  while (keys.length > PRACTICE_LIMITS.maxHistoryProblems) {
    const oldest = keys.shift();
    if (oldest !== pk) delete env.byProblem[oldest];
  }
  const serialized = JSON.stringify(env);
  if (currentCombinedBytes(storage, HISTORY_STORAGE_KEY, serialized) > PRACTICE_LIMITS.maxTotalStorageBytes) {
    // Drop oldest history entries automatically before giving up
    while (env.byProblem[pk].length > 1) {
      env.byProblem[pk].shift();
      const s2 = JSON.stringify(env);
      if (currentCombinedBytes(storage, HISTORY_STORAGE_KEY, s2) <= PRACTICE_LIMITS.maxTotalStorageBytes) {
        try { storage.setItem(HISTORY_STORAGE_KEY, s2); return { ok: true, entry }; } catch (_) { return { ok: false }; }
      }
    }
    return { ok: false, errorCode: 'STORAGE_QUOTA_EXCEEDED' };
  }
  try {
    storage.setItem(HISTORY_STORAGE_KEY, serialized);
    return { ok: true, entry };
  } catch (_) {
    return { ok: false, errorCode: 'STORAGE_WRITE_ERROR' };
  }
}
