/**
 * static/js/planner_local.js
 *
 * Pure, dependency-free browser-local helper for Phase 6 Planner.
 * Reads existing `ace_practice_history_v1` ONLY as an untrusted client-side
 * reference overlay. NEVER mutates server state or official assessments.
 * Handles corrupted/oversized JSON safely without throwing.
 */

export const PRACTICE_HISTORY_KEY = 'ace_practice_history_v1';
export const MAX_LOCAL_READ_BYTES = 1048576; // 1 MiB

function byteLen(str) {
  return new TextEncoder().encode(str).byteLength;
}

export function readUntrustedPracticeSummaryByProblem(storage) {
  if (!storage || typeof storage.getItem !== 'function') {
    return { ok: false, corrupted: false, byProblem: {} };
  }
  let raw;
  try {
    raw = storage.getItem(PRACTICE_HISTORY_KEY);
  } catch (_) {
    return { ok: false, corrupted: false, byProblem: {} };
  }
  if (!raw) {
    return { ok: true, corrupted: false, byProblem: {} };
  }
  if (typeof raw !== 'string' || byteLen(raw) > MAX_LOCAL_READ_BYTES) {
    return { ok: false, corrupted: true, byProblem: {} };
  }
  let parsed;
  try {
    parsed = JSON.parse(raw);
  } catch (_) {
    return { ok: false, corrupted: true, byProblem: {} };
  }
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    return { ok: false, corrupted: true, byProblem: {} };
  }
  if (parsed.schemaVersion !== '1.0' || !parsed.byProblem || typeof parsed.byProblem !== 'object' || Array.isArray(parsed.byProblem)) {
    return { ok: false, corrupted: true, byProblem: {} };
  }

  const out = {};
  for (const [problemId, entries] of Object.entries(parsed.byProblem)) {
    if (!/^[A-Za-z0-9_-]{4,80}$/.test(problemId)) continue;
    if (!Array.isArray(entries) || entries.length === 0) continue;
    const latest = entries[entries.length - 1];
    if (!latest || typeof latest !== 'object' || latest.localPracticeOnly !== true) continue;
    const passed = Number.isInteger(latest.passed) && latest.passed >= 0 ? latest.passed : 0;
    const completed = Number.isInteger(latest.completed) && latest.completed >= 0 ? latest.completed : 0;
    const total = Number.isInteger(latest.total) && latest.total >= 0 ? latest.total : 0;
    out[problemId] = {
      passed,
      completed,
      total,
      isComplete: Boolean(latest.isComplete),
      language: typeof latest.language === 'string' ? latest.language : 'unknown',
      provenance: 'browser_local_untrusted',
      label: completed > 0
        ? `Browser-local practice (untrusted): ${passed}/${completed}${latest.isComplete ? '' : ' partial'} in ${latest.language || 'local'}`
        : `Browser-local practice attempted (untrusted)`,
    };
  }
  return { ok: true, corrupted: false, byProblem: out };
}

export function formatMinutes(minutes) {
  const m = Number.isFinite(minutes) && minutes > 0 ? Math.round(minutes) : 0;
  const hrs = Math.floor(m / 60);
  const rem = m % 60;
  if (hrs === 0) return `${rem} min`;
  if (rem === 0) return `${hrs} h`;
  return `${hrs} h ${rem} min`;
}

export function formatProvenanceLabel(code) {
  switch (code) {
    case 'user_provided': return 'User-provided';
    case 'session_extracted': return 'From analyzed resume';
    case 'self_reported': return 'Self-reported';
    case 'curriculum_graph': return 'Skill prerequisite order';
    case 'browser_local_untrusted': return 'Browser-local · Untrusted';
    case 'server_verified': return 'Deterministic server check';
    case 'ai_static_review': return 'AI static review';
    case 'ai_evaluated': return 'AI rubric evaluation';
    case 'track_default': return 'Track default';
    case 'default_assumption': return 'Default assumption';
    case 'default_fallback': return 'Default track';
    case 'not_provided': return 'Not provided';
    default: return String(code || 'Unspecified');
  }
}

const LOCAL_INTENSITY_OFFSETS = Object.freeze({
  light: Object.freeze([0, 2, 4, 5]),
  balanced: Object.freeze([0, 1, 3, 4, 5]),
  focused: Object.freeze([0, 1, 2, 3, 4, 5]),
});

/**
 * Computes browser-local calendar dates for weekly session slots so slot 0 is
 * always the user's real local "Today" (never hardcoded Monday or server UTC).
 * Uses local year/month/day arithmetic to stay accurate across DST boundaries.
 */
export function buildLocalScheduleDates(sessionCount, now = new Date(), intensity = 'balanced', locale = undefined) {
  const count = Number.isInteger(sessionCount) && sessionCount > 0 ? sessionCount : 0;
  if (count === 0) return [];
  const base = now instanceof Date && !Number.isNaN(now.getTime()) ? now : new Date();
  const baseYear = base.getFullYear();
  const baseMonth = base.getMonth();
  const baseDay = base.getDate();
  const offsets = LOCAL_INTENSITY_OFFSETS[intensity] || LOCAL_INTENSITY_OFFSETS.balanced;
  const fmt = new Intl.DateTimeFormat(locale, { weekday: 'short', month: 'short', day: 'numeric' });
  const dayFmt = new Intl.DateTimeFormat(locale, { weekday: 'short' });

  const out = [];
  let prevOffset = 0;
  for (let i = 0; i < count; i += 1) {
    const offset = i < offsets.length ? offsets[i] : prevOffset + 1;
    prevOffset = offset;
    const dt = new Date(baseYear, baseMonth, baseDay + offset);
    const yyyy = String(dt.getFullYear());
    const mm = String(dt.getMonth() + 1).padStart(2, '0');
    const dd = String(dt.getDate()).padStart(2, '0');
    out.push({
      sessionIndex: i,
      offsetDays: offset,
      isToday: offset === 0,
      weekday: dayFmt.format(dt),
      label: fmt.format(dt),
      localDateKey: `${yyyy}-${mm}-${dd}`,
    });
  }
  return out;
}
