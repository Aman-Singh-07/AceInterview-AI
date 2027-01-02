/**
 * static/js/planner.js
 *
 * Frontend controller for AceInterview AI unified Preparation Workspace (/roadmap).
 * Phase 5J: Graphite + Deep Teal, Phase 4 components, D3 reset confirmations,
 * D4 optional 200-char study notes, D5 single Today & compact ledger,
 * human-readable prerequisites, and inline error retention.
 *
 * Guarantees:
 * - Zero `innerHTML` / `outerHTML` usage (textContent / DOM APIs only).
 * - Sends `X-CSRFToken` on every POST request.
 * - Zero AI/LLM calls, zero external requests.
 * - Browser-local practice history is read-only untrusted overlay only.
 */

import {
  buildLocalScheduleDates,
  formatMinutes,
  formatProvenanceLabel,
  readUntrustedPracticeSummaryByProblem,
} from './planner_local.js';

const STATUS_LABELS = Object.freeze({
  not_started: 'Not started',
  in_progress: 'In progress',
  self_reported_complete: 'Self-reported complete',
  needs_revision: 'Needs revision',
});

const ACTION_PAST_LABELS = Object.freeze({
  postpone: 'Postponed',
  dismiss: 'Dismissed',
  restore: 'Restored',
});

const MAX_NOTE_LEN = 200;

function getCsrfToken() {
  return document.querySelector('meta[name="csrf-token"]')?.getAttribute('content') || '';
}

function el(tag, className = '', text = null) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== null && text !== undefined) node.textContent = String(text);
  return node;
}

function announce(msg) {
  const box = document.getElementById('planner-live-status');
  if (!box || !msg) return;
  box.textContent = '';
  setTimeout(() => { box.textContent = String(msg); }, 10);
}

function showBoxAlert(boxId, msg, tone = 'neutral', shouldFocus = false) {
  const box = document.getElementById(boxId);
  if (!box) return;
  if (!msg) {
    box.classList.add('d-none');
    box.replaceChildren();
    return;
  }
  const toneClass = tone === 'error'
    ? 'ui-alert-error'
    : (tone === 'warning' ? 'ui-alert-warning' : (tone === 'success' ? 'ui-alert-success' : 'ui-alert-neutral'));
  const iconClass = tone === 'error'
    ? 'bi-exclamation-octagon'
    : (tone === 'warning' ? 'bi-exclamation-triangle' : (tone === 'success' ? 'bi-check-circle-fill' : 'bi-info-circle'));
  box.className = `ui-alert ${toneClass} mb-3`;
  box.setAttribute('role', tone === 'error' ? 'alert' : 'status');
  box.replaceChildren();
  const icon = el('i', `bi ${iconClass} ui-alert-icon`);
  icon.setAttribute('aria-hidden', 'true');
  const body = el('p', 'ui-alert-body mb-0', msg);
  box.append(icon, body);
  box.classList.remove('d-none');
  if (shouldFocus) box.focus();
}

function clearSectionAlerts() {
  for (const id of ['planner-alert', 'pl-next-alert', 'pl-dsa-alert', 'pl-track-alert', 'pl-schedule-alert', 'pl-prefs-alert', 'pl-tasks-alert', 'pl-add-skill-error']) {
    showBoxAlert(id, '');
  }
}

async function apiPost(url, body) {
  const res = await fetch(url, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-CSRFToken': getCsrfToken(),
    },
    body: JSON.stringify(body || {}),
  });
  const data = await window.parseJsonSafe(res);
  if (!res.ok || data.status !== 'success') {
    throw new Error(data.message || `Request failed (${res.status}).`);
  }
  return data.data;
}

function loadLocalPracticeOverlay() {
  let storage = null;
  try {
    storage = window.localStorage;
  } catch (_) {
    storage = null;
  }
  return readUntrustedPracticeSummaryByProblem(storage);
}

function buildTitleMap(state) {
  const map = new Map();
  (state.dsa_roadmap || []).forEach((it) => map.set(it.id, it.title || it.topic));
  (state.career_track?.skills || []).forEach((sk) => map.set(sk.id, sk.title));
  (state.career_track?.hidden_defaults || []).forEach((sk) => map.set(sk.id, sk.title));
  return map;
}

function formatPrereqNames(ids, titleMap) {
  return (ids || []).map((id) => titleMap.get(id) || id.replace(/^(dsa|track_[a-z]+)_/, '').replace(/_/g, ' '));
}

function buildEvidenceBadge(stateKey, text) {
  const clsMap = {
    verified: 'ui-evidence-verified',
    candidate: 'ui-evidence-candidate',
    ai: 'ui-evidence-ai',
    unassessed: 'ui-evidence-unassessed',
  };
  const iconMap = {
    verified: 'bi-check-circle-fill',
    candidate: 'bi-person-check',
    ai: 'bi-stars',
    unassessed: 'bi-dash-circle',
  };
  const key = clsMap[stateKey] ? stateKey : 'unassessed';
  const span = el('span', `ui-evidence ${clsMap[key]} ui-evidence-compact planner-wrap-badge`);
  span.dataset.evidenceState = key;
  const icon = el('i', `bi ${iconMap[key]}`);
  icon.setAttribute('aria-hidden', 'true');
  span.append(icon, el('span', '', text));
  return span;
}

function formatProvenanceBadgeState(code) {
  if (code === 'server_verified' || code === 'curated_verified') return 'verified';
  if (code === 'ai_static_review' || code === 'ai_evaluated') return 'ai';
  if (code === 'user_provided' || code === 'session_extracted' || code === 'self_reported' || code === 'browser_local_untrusted') return 'candidate';
  return 'unassessed';
}

function buildStatusControls(item, onUpdate) {
  const wrap = el('div', 'd-flex flex-wrap align-items-center gap-2');
  const sel = el('select', 'form-select form-select-sm planner-form-control w-auto');
  sel.setAttribute('aria-label', `Self-reported status for ${item.title}`);
  for (const [val, label] of Object.entries(STATUS_LABELS)) {
    const opt = el('option', '', label);
    opt.value = val;
    if (item.status === val) opt.selected = true;
    sel.appendChild(opt);
  }
  sel.addEventListener('change', () => onUpdate(item.id, sel.value));
  wrap.appendChild(sel);

  // Single concise status label (no doubled "Self-reported: Self-reported complete").
  if (item.status === 'self_reported_complete') {
    wrap.appendChild(buildEvidenceBadge('candidate', STATUS_LABELS.self_reported_complete));
  } else if (item.status === 'in_progress') {
    wrap.appendChild(buildEvidenceBadge('candidate', 'In progress (self-reported)'));
  } else if (item.status === 'needs_revision') {
    wrap.appendChild(buildEvidenceBadge('unassessed', 'Needs revision (self-reported)'));
  }
  return wrap;
}

function buildInlineConfirm({ hostEl, triggerBtn, title, body, confirmLabel, onConfirm }) {
  if (!hostEl) return;
  const close = (returnFocus = false) => {
    hostEl.classList.add('d-none');
    hostEl.replaceChildren();
    if (returnFocus && triggerBtn) triggerBtn.focus();
  };

  const box = el('div', 'planner-confirm-box');
  box.setAttribute('role', 'region');
  box.setAttribute('aria-label', title);
  box.appendChild(el('p', 'small fw-semibold planner-val-text mb-1', title));
  box.appendChild(el('p', 'small text-secondary mb-2', body));

  const errBox = el('div', 'ui-alert ui-alert-error mb-2 d-none');
  errBox.setAttribute('role', 'alert');
  box.appendChild(errBox);

  const btnRow = el('div', 'd-flex flex-wrap gap-2');
  const cancelBtn = el('button', 'ui-btn ui-btn-secondary ui-btn-sm planner-touch-btn', 'Cancel');
  cancelBtn.type = 'button';
  const confirmBtn = el('button', 'ui-btn ui-btn-danger-outline ui-btn-sm planner-touch-btn', confirmLabel);
  confirmBtn.type = 'button';

  cancelBtn.addEventListener('click', () => {
    announce('Reset cancelled.');
    close(true);
  });
  confirmBtn.addEventListener('click', async () => {
    confirmBtn.disabled = true;
    cancelBtn.disabled = true;
    const ok = await onConfirm();
    if (ok) {
      close(true);
    } else {
      confirmBtn.disabled = false;
      cancelBtn.disabled = false;
      errBox.textContent = 'Could not complete reset — existing data was kept.';
      errBox.classList.remove('d-none');
      confirmBtn.focus();
    }
  });

  box.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      e.preventDefault();
      announce('Reset cancelled.');
      close(true);
    }
  });

  btnRow.append(confirmBtn, cancelBtn);
  box.appendChild(btnRow);
  hostEl.replaceChildren(box);
  hostEl.classList.remove('d-none');
  cancelBtn.focus();
}

function activateRequestedTab() {
  const params = new URLSearchParams(window.location.search);
  const rawTab = (params.get('tab') || '').toLowerCase();
  const tabMap = {
    ai: 'tab-ai-btn',
    dsa: 'tab-dsa-btn',
    track: 'tab-track-btn',
  };
  if (tabMap[rawTab]) {
    const btn = document.getElementById(tabMap[rawTab]);
    if (btn && window.bootstrap && typeof window.bootstrap.Tab === 'function') {
      window.bootstrap.Tab.getOrCreateInstance(btn).show();
    }
  } else if (rawTab === 'overview') {
    document.getElementById('workspace-overview')?.scrollIntoView({ behavior: 'auto', block: 'start' });
  } else if (rawTab === 'profile') {
    const det = document.getElementById('pl-preferences-details');
    if (det) det.open = true;
    det?.scrollIntoView({ behavior: 'auto', block: 'start' });
  } else if (rawTab === 'weekly' || window.location.hash === '#study-planner') {
    document.getElementById('study-planner')?.scrollIntoView({ behavior: 'auto', block: 'start' });
  }
}

document.addEventListener('DOMContentLoaded', () => {
  const initEl = document.getElementById('initial-planner-state');
  let state = null;
  if (initEl) {
    try {
      state = JSON.parse(initEl.textContent);
    } catch (_) {
      state = null;
    }
  }

  let localOverlay = loadLocalPracticeOverlay();
  // D4: retain unsaved note drafts, open state, and inline errors across re-renders.
  const noteDrafts = new Map();
  const noteOpenIds = new Set();
  const noteErrors = new Map();

  async function mutate(url, payload, okMsg = '', alertBoxId = 'planner-alert') {
    clearSectionAlerts();
    try {
      state = await apiPost(url, payload);
      localOverlay = loadLocalPracticeOverlay();
      renderAll();
      if (okMsg) {
        showBoxAlert(alertBoxId, okMsg, 'success', false);
        announce(okMsg);
      }
      return true;
    } catch (err) {
      const msg = err.message || 'Unable to save planner update.';
      showBoxAlert(alertBoxId, msg, 'error', true);
      announce(msg);
      return false;
    }
  }

  function updateStatus(itemId, status, alertBoxId = 'planner-alert') {
    const allItems = [...(state.dsa_roadmap || []), ...(state.career_track?.skills || [])];
    const existing = allItems.find((x) => x.id === itemId);
    const payload = { item_id: itemId, status };
    if (existing && existing.note) payload.note = existing.note;
    return mutate('/api/planner/progress', payload, `Updated status to "${STATUS_LABELS[status] || status}".`, alertBoxId);
  }

  async function saveNote(item, draftText, alertBoxId) {
    const trimmed = draftText.trim();
    if (trimmed.length > MAX_NOTE_LEN) {
      noteErrors.set(item.id, `Notes must be at most ${MAX_NOTE_LEN} characters.`);
      noteOpenIds.add(item.id);
      noteDrafts.set(item.id, draftText);
      renderAll();
      announce(`Note too long: maximum ${MAX_NOTE_LEN} characters.`);
      return false;
    }
    try {
      state = await apiPost('/api/planner/progress', {
        item_id: item.id,
        status: item.status,
        note: trimmed || null,
      });
      noteDrafts.delete(item.id);
      noteErrors.delete(item.id);
      noteOpenIds.delete(item.id);
      localOverlay = loadLocalPracticeOverlay();
      renderAll();
      const msg = trimmed ? 'Study note saved.' : 'Study note cleared.';
      showBoxAlert(alertBoxId, msg, 'success', false);
      announce(msg);
      return true;
    } catch (err) {
      const msg = err.message || 'Could not save study note. Your text was kept.';
      noteDrafts.set(item.id, draftText);
      noteErrors.set(item.id, msg);
      noteOpenIds.add(item.id);
      renderAll();
      announce(msg);
      return false;
    }
  }

  function recAction(itemId, action, alertBoxId = 'planner-alert') {
    const label = ACTION_PAST_LABELS[action] || 'Updated';
    return mutate('/api/planner/recommendation/action', { item_id: itemId, action }, `Item ${label.toLowerCase()}.`, alertBoxId);
  }

  function buildNoteControl(item, alertBoxId) {
    const wrap = el('div', 'planner-note-wrap mt-2');
    const savedNote = (item.note || '').trim();
    if (savedNote) {
      const savedBox = el('div', 'planner-saved-note');
      const header = el('div', 'd-flex flex-wrap align-items-center gap-2 mb-1');
      header.appendChild(buildEvidenceBadge('candidate', 'Candidate note'));
      savedBox.appendChild(header);
      savedBox.appendChild(el('p', 'mb-0 small', savedNote));
      wrap.appendChild(savedBox);
    }

    const det = el('details', 'planner-note-disclosure');
    if (noteOpenIds.has(item.id)) det.open = true;
    det.addEventListener('toggle', () => {
      if (det.open) noteOpenIds.add(item.id);
      else noteOpenIds.delete(item.id);
    });

    const summary = el('summary', 'planner-note-summary');
    const sIcon = el('i', 'bi bi-pencil-square');
    sIcon.setAttribute('aria-hidden', 'true');
    summary.append(sIcon, el('span', '', savedNote ? 'Edit study note' : 'Add study note (optional)'));
    det.appendChild(summary);

    const body = el('div', 'mt-2');
    const taId = `note-ta-${item.id}`;
    const lbl = el('label', 'form-label planner-field-label small mb-1', 'Your private session note (not sent to external AI)');
    lbl.setAttribute('for', taId);
    const ta = el('textarea', 'form-control planner-form-control planner-note-textarea small');
    ta.id = taId;
    ta.maxLength = MAX_NOTE_LEN;
    ta.rows = 2;
    ta.placeholder = 'Optional reminder, edge case, or link to revisit...';
    const currentVal = noteDrafts.has(item.id) ? noteDrafts.get(item.id) : savedNote;
    ta.value = currentVal;

    const metaRow = el('div', 'd-flex flex-wrap justify-content-between align-items-center gap-2 mt-1');
    const counter = el('span', 'small text-secondary font-monospace', `${currentVal.length} / ${MAX_NOTE_LEN}`);
    ta.addEventListener('input', () => {
      noteDrafts.set(item.id, ta.value);
      counter.textContent = `${ta.value.length} / ${MAX_NOTE_LEN}`;
    });

    const errText = noteErrors.get(item.id);
    const errDiv = el('div', `ui-alert ui-alert-error mt-2 ${errText ? '' : 'd-none'}`, errText || '');
    if (errText) errDiv.setAttribute('role', 'alert');

    const btns = el('div', 'd-flex flex-wrap gap-2');
    const saveBtn = el('button', 'ui-btn ui-btn-primary ui-btn-sm planner-touch-btn', 'Save Note');
    saveBtn.type = 'button';
    saveBtn.addEventListener('click', () => saveNote(item, ta.value, alertBoxId));
    btns.appendChild(saveBtn);

    if (savedNote) {
      const clearBtn = el('button', 'ui-btn ui-btn-ghost ui-btn-sm planner-touch-btn', 'Clear Note');
      clearBtn.type = 'button';
      clearBtn.addEventListener('click', () => saveNote(item, '', alertBoxId));
      btns.appendChild(clearBtn);
    }

    metaRow.append(counter, btns);
    body.append(lbl, ta, metaRow, errDiv);
    det.appendChild(body);
    wrap.appendChild(det);
    return wrap;
  }

  function renderHeader() {
    document.getElementById('pl-hdr-track').textContent = state.profile.target_track_label;
    document.getElementById('pl-hdr-track-src').textContent = formatProvenanceLabel(state.profile.field_provenance.target_track);
    const ps = state.progress_summary;
    document.getElementById('pl-hdr-dsa-progress').textContent = `${ps.dsa_self_reported_complete}/${ps.dsa_total}`;
    const pct = ps.dsa_total > 0 ? Math.round((ps.dsa_self_reported_complete / ps.dsa_total) * 100) : 0;
    const bar = document.getElementById('pl-hdr-dsa-bar');
    bar.style.width = `${pct}%`;
    bar.setAttribute('aria-valuenow', String(pct));
    const wp = state.weekly_plan;
    document.getElementById('pl-hdr-budget').textContent = `${formatMinutes(wp.allocated_minutes)} / ${wp.weekly_hours_configured} h`;
  }

  function renderOverview() {
    const missingBox = document.getElementById('pl-missing-box');
    const missingList = document.getElementById('pl-missing-list');
    missingList.replaceChildren();
    const missing = state.recommendations.missing_inputs || [];
    missingBox.classList.toggle('d-none', missing.length === 0);
    missing.forEach((m) => missingList.appendChild(el('li', '', m)));

    document.getElementById('pl-rec-count').textContent = `${state.recommendations.top_next_actions.length} of ${state.recommendations.all_ranked_count} incomplete items`;
    document.getElementById('pl-rec-methodology').textContent = state.recommendations.methodology_note;

    const recGrid = document.getElementById('pl-top-recs');
    recGrid.replaceChildren();
    const topRecs = state.recommendations.top_next_actions || [];
    if (!topRecs.length) {
      recGrid.appendChild(el('p', 'small text-secondary mb-0', 'All current active items are marked self-reported complete or postponed. Review completed milestones or add a custom career-track skill.'));
      return;
    }

    topRecs.forEach((rec) => {
      const card = el('article', `planner-rec-card ${rec.blocked_by_prerequisites ? 'is-blocked' : ''}`);
      const top = el('div', 'd-flex flex-wrap justify-content-between align-items-start gap-2 mb-2');
      top.appendChild(el('h3', 'planner-sub-heading mb-0', rec.title));
      if (rec.blocked_by_prerequisites) {
        top.appendChild(el('span', 'planner-meta-chip', 'Prerequisites first'));
      }
      card.appendChild(top);
      card.appendChild(el('p', 'small text-secondary mb-2', rec.reason));

      const sigWrap = el('div', 'd-flex flex-wrap gap-1 mb-2');
      const seenSources = new Set();
      (rec.signals || []).forEach((s) => {
        const label = formatProvenanceLabel(s.source);
        if (seenSources.has(label)) return;
        seenSources.add(label);
        sigWrap.appendChild(buildEvidenceBadge(formatProvenanceBadgeState(s.source), label));
      });
      card.appendChild(sigWrap);

      card.appendChild(el('p', 'small planner-val-text mt-auto mb-2', rec.recommended_next_action));

      const btns = el('div', 'd-flex flex-wrap gap-2');
      const inProgBtn = el('button', 'ui-btn ui-btn-secondary ui-btn-sm planner-touch-btn', 'In Progress');
      inProgBtn.type = 'button';
      inProgBtn.addEventListener('click', () => updateStatus(rec.id, 'in_progress', 'pl-next-alert'));
      const doneBtn = el('button', 'ui-btn ui-btn-primary ui-btn-sm planner-touch-btn', 'Mark Complete');
      doneBtn.type = 'button';
      doneBtn.addEventListener('click', () => updateStatus(rec.id, 'self_reported_complete', 'pl-next-alert'));
      const postBtn = el('button', 'ui-btn ui-btn-ghost ui-btn-sm planner-touch-btn', 'Postpone');
      postBtn.type = 'button';
      postBtn.addEventListener('click', () => recAction(rec.id, 'postpone', 'pl-next-alert'));
      const disBtn = el('button', 'ui-btn ui-btn-ghost ui-btn-sm planner-touch-btn', 'Dismiss');
      disBtn.type = 'button';
      disBtn.addEventListener('click', () => recAction(rec.id, 'dismiss', 'pl-next-alert'));
      btns.append(inProgBtn, doneBtn, postBtn, disBtn);
      card.appendChild(btns);
      recGrid.appendChild(card);
    });
  }

  function renderEvidenceCards() {
    const evGrid = document.getElementById('pl-evidence-cards');
    if (!evGrid) return;
    evGrid.replaceChildren();
    const ev = state.evidence_summary;
    const entries = [
      { title: ev.self_reported_progress.label, badge: 'Self-reported', state: 'candidate', body: ev.self_reported_progress.description },
      { title: ev.browser_local_practice.label, badge: 'Browser-local · Untrusted', state: 'candidate', body: ev.browser_local_practice.description },
      { title: ev.resume_assessment.label, badge: ev.resume_assessment.available ? `${ev.resume_assessment.score}% · Deterministic formula` : 'Not available', state: ev.resume_assessment.available ? 'verified' : 'unassessed', body: 'Deterministic Python rubric over extracted resume claims (credentials not independently authenticated).' },
      { title: ev.mock_interview.label, badge: ev.mock_interview.available ? `${ev.mock_interview.score}% · AI rubric` : 'Not available', state: ev.mock_interview.available ? 'ai' : 'unassessed', body: 'Rubric-weighted mock interview evaluation (separate from planner).' },
      { title: ev.coding_static_review.label, badge: ev.coding_static_review.available ? `${ev.coding_static_review.score}% · Static review` : 'Not available', state: ev.coding_static_review.available ? 'ai' : 'unassessed', body: 'AI static analysis only — NOT hidden-test execution.' },
      { title: ev.server_verified_dsa_grading.label, badge: 'Unavailable', state: 'unassessed', body: 'Server-side sandboxed grading is not implemented in this version.' },
    ];
    entries.forEach((entry) => {
      const col = el('div', 'col-lg-4 col-md-6');
      const card = el('div', 'planner-ev-card');
      card.appendChild(el('strong', 'd-block small planner-val-text mb-1', entry.title));
      const badgeWrap = el('div', 'mb-2');
      badgeWrap.appendChild(buildEvidenceBadge(entry.state, entry.badge));
      card.appendChild(badgeWrap);
      card.appendChild(el('p', 'small text-secondary mb-0', entry.body));
      col.appendChild(card);
      evGrid.appendChild(col);
    });
    document.getElementById('pl-local-storage-note').textContent = state.storage_disclosure;
  }

  function renderDsaRoadmap(titleMap) {
    document.getElementById('pl-bank-disclaimer').textContent = state.problem_bank_summary.disclaimer;
    const corruptEl = document.getElementById('pl-local-corrupt-note');
    if (localOverlay.corrupted) {
      corruptEl.textContent = 'Browser-local practice history appeared corrupted and was ignored safely. Self-reported planner progress is unaffected.';
      corruptEl.classList.remove('d-none');
    } else {
      corruptEl.classList.add('d-none');
    }

    const stagesHost = document.getElementById('pl-dsa-stages');
    stagesHost.replaceChildren();
    const groups = new Map();
    state.dsa_roadmap.forEach((item) => {
      if (!groups.has(item.stage_label)) groups.set(item.stage_label, []);
      groups.get(item.stage_label).push(item);
    });

    for (const [label, items] of groups.entries()) {
      const card = el('section', 'planner-stage-card');
      card.appendChild(el('h3', 'planner-card-heading mb-2', label));
      const list = el('div', 'planner-item-list');

      items.forEach((item) => {
        const row = el('div', `planner-item-row status-${item.status}`);
        const top = el('div', 'd-flex flex-wrap justify-content-between align-items-start gap-2 mb-2');
        const left = el('div', '');
        left.appendChild(el('h4', 'planner-sub-heading mb-1', `${item.topic} · ~${item.estimated_hours} h`));
        left.appendChild(el('p', 'small text-secondary mb-1', item.why_it_matters));
        left.appendChild(el('p', 'small planner-val-text mb-0', `Objective: ${item.learning_objective}`));
        top.appendChild(left);
        top.appendChild(buildStatusControls(item, (id, st) => updateStatus(id, st, 'pl-dsa-alert')));
        row.appendChild(top);

        if (item.prerequisites && item.prerequisites.length) {
          const readablePrereqs = formatPrereqNames(item.prerequisites, titleMap);
          row.appendChild(el('div', 'small text-secondary mb-2', `Prerequisites: ${readablePrereqs.join(', ')}`));
        }

        row.appendChild(el('div', 'small text-secondary mb-2', item.coverage_note));

        if (item.recommended_problems && item.recommended_problems.length) {
          const pWrap = el('div', 'd-flex flex-wrap gap-2 mb-2');
          item.recommended_problems.forEach((prob) => {
            const chip = el('div', 'planner-problem-chip');
            const link = el('a', 'planner-inline-link', `${prob.title} (${prob.difficulty})`);
            link.href = '/coding';
            chip.appendChild(link);
            chip.appendChild(buildEvidenceBadge('verified', 'Spec Verified'));
            const localHit = localOverlay.byProblem[prob.problem_id];
            if (localHit) {
              chip.appendChild(buildEvidenceBadge('candidate', localHit.label));
            }
            chip.title = prob.fit_reason;
            pWrap.appendChild(chip);
          });
          row.appendChild(pWrap);
        }

        row.appendChild(el('div', 'small text-secondary', `Next action: ${item.recommended_next_action}`));
        row.appendChild(buildNoteControl(item, 'pl-dsa-alert'));
        list.appendChild(row);
      });
      card.appendChild(list);
      stagesHost.appendChild(card);
    }
  }

  function renderCareerTrack() {
    const tr = state.career_track;
    document.getElementById('pl-track-title').textContent = tr.label;
    document.getElementById('pl-track-summary').textContent = tr.summary;
    document.getElementById('pl-track-disclaimer').textContent = tr.disclaimer;

    const skillsWrap = document.getElementById('pl-track-skills');
    skillsWrap.replaceChildren();
    tr.skills.forEach((sk) => {
      const row = el('div', `planner-item-row status-${sk.status}`);
      const top = el('div', 'd-flex flex-wrap justify-content-between align-items-start gap-2 mb-2');
      const left = el('div', '');
      const titleLine = el('div', 'd-flex flex-wrap align-items-center gap-2 mb-1');
      titleLine.appendChild(el('h4', 'planner-sub-heading mb-0', `${sk.title} · ~${sk.estimated_hours} h`));
      titleLine.appendChild(buildEvidenceBadge(sk.is_custom ? 'candidate' : 'unassessed', sk.is_custom ? 'Custom skill' : 'Track template'));
      left.appendChild(titleLine);
      left.appendChild(el('p', 'small text-secondary mb-1', sk.why_it_matters));
      left.appendChild(el('p', 'small planner-val-text mb-0', `Objective: ${sk.learning_objective}`));
      top.appendChild(left);

      const controls = el('div', 'd-flex flex-wrap align-items-center gap-2');
      controls.appendChild(buildStatusControls(sk, (id, st) => updateStatus(id, st, 'pl-track-alert')));
      const editBtn = el('button', 'ui-btn ui-btn-danger-outline ui-btn-sm planner-touch-btn', sk.is_custom ? 'Remove' : 'Hide');
      editBtn.type = 'button';
      editBtn.addEventListener('click', () => mutate(
        '/api/planner/track/skill',
        { track_id: tr.id, action: sk.is_custom ? 'remove' : 'hide_default', skill_id: sk.id },
        sk.is_custom ? 'Custom skill removed.' : 'Default skill hidden (you can restore it below).',
        'pl-track-alert'
      ));
      controls.appendChild(editBtn);
      top.appendChild(controls);
      row.appendChild(top);
      row.appendChild(el('div', 'small text-secondary', `Suggested practice: ${sk.suggested_practice}`));
      row.appendChild(buildNoteControl(sk, 'pl-track-alert'));
      skillsWrap.appendChild(row);
    });

    const hiddenWrap = document.getElementById('pl-hidden-defaults-wrap');
    const hiddenList = document.getElementById('pl-hidden-defaults');
    hiddenList.replaceChildren();
    const hidden = tr.hidden_defaults || [];
    hiddenWrap.classList.toggle('d-none', hidden.length === 0);
    hidden.forEach((h) => {
      const btn = el('button', 'ui-btn ui-btn-secondary ui-btn-sm planner-touch-btn', `Restore: ${h.title}`);
      btn.type = 'button';
      btn.addEventListener('click', () => mutate(
        '/api/planner/track/skill',
        { track_id: tr.id, action: 'restore_default', skill_id: h.id },
        `Restored "${h.title}".`,
        'pl-track-alert'
      ));
      hiddenList.appendChild(btn);
    });
  }

  // D5: Single coherent Weekly Schedule with Today highlighted ONCE (no duplicate Today block).
  function renderWeekly() {
    const wp = state.weekly_plan;
    document.getElementById('pl-weekly-meta').textContent = `${formatMinutes(wp.allocated_minutes)} scheduled within ${formatMinutes(wp.budget_minutes)} budget (${wp.intensity}, cap ${wp.weekly_hours_configured} h/week).`;
    document.getElementById('pl-calm-guidance').textContent = wp.calm_guidance;

    const goals = wp.this_week_goals || [];
    const localSlots = buildLocalScheduleDates(goals.length, new Date(), wp.intensity);
    const weekWrap = document.getElementById('pl-week-schedule');
    weekWrap.replaceChildren();

    if (!goals.length) {
      weekWrap.appendChild(el('div', 'col-12 small text-secondary', 'No tasks currently scheduled. Adjust availability, restore postponed items, or add a custom skill.'));
      return;
    }

    let todayAssigned = false;
    goals.forEach((t, idx) => {
      const slot = localSlots[idx] || null;
      const isToday = !todayAssigned && (slot ? slot.isToday : Boolean(t.is_today));
      if (isToday) todayAssigned = true;
      const dayLabel = slot ? slot.label : t.day;

      const col = el('div', isToday ? 'col-12 col-lg-6' : 'col-12 col-md-6 col-lg-3');
      const card = el('article', `planner-day-card h-100 d-flex flex-column ${isToday ? 'is-today' : ''}`);
      const head = el('div', 'd-flex flex-wrap align-items-center justify-content-between gap-2 mb-1');
      head.appendChild(el('span', 'planner-day-label', `${dayLabel} · ${formatMinutes(t.allocated_minutes)}`));
      if (isToday) {
        head.appendChild(buildEvidenceBadge('verified', 'Today'));
      }
      card.appendChild(head);
      card.appendChild(el('div', 'planner-sub-heading mb-1', t.title));
      card.appendChild(el('div', 'small text-secondary mb-2', isToday ? t.next_action : `Status: ${STATUS_LABELS[t.status] || t.status}`));

      if (isToday) {
        const actions = el('div', 'd-flex flex-wrap gap-2 mt-auto');
        const doneBtn = el('button', 'ui-btn ui-btn-primary ui-btn-sm planner-touch-btn', 'Mark Complete');
        doneBtn.type = 'button';
        doneBtn.addEventListener('click', () => updateStatus(t.id, 'self_reported_complete', 'pl-schedule-alert'));
        const postBtn = el('button', 'ui-btn ui-btn-secondary ui-btn-sm planner-touch-btn', 'Postpone');
        postBtn.type = 'button';
        postBtn.addEventListener('click', () => recAction(t.id, 'postpone', 'pl-schedule-alert'));
        actions.append(doneBtn, postBtn);
        card.appendChild(actions);
      }

      col.appendChild(card);
      weekWrap.appendChild(col);
    });
  }

  // D5: Compact task-status summary + only active in-progress/needs-revision quick controls (zero duplicate schedule cards).
  function renderTaskLedger() {
    const wp = state.weekly_plan;
    const host = document.getElementById('pl-unified-tasks');
    host.replaceChildren();

    const allItems = [...(state.dsa_roadmap || []), ...(state.career_track?.skills || [])];
    const inProg = allItems.filter((x) => x.status === 'in_progress');
    const needsRev = allItems.filter((x) => x.status === 'needs_revision');
    const completedCount = (wp.completed_tasks || []).length;
    const deferredCount = (wp.missed_or_postponed_tasks || []).length;
    const upcomingCount = (wp.upcoming_milestones || []).length;

    const strip = el('div', 'planner-summary-strip mb-2');
    [
      ['In progress', inProg.length],
      ['Needs revision', needsRev.length],
      ['Completed (self-reported)', completedCount],
      ['Postponed / dismissed', deferredCount],
      ['Upcoming', upcomingCount],
    ].forEach(([label, count]) => {
      const m = el('span', 'planner-summary-metric');
      m.appendChild(document.createTextNode(`${label}: `));
      m.appendChild(el('strong', '', String(count)));
      strip.appendChild(m);
    });
    host.appendChild(strip);

    const activeItems = [...needsRev, ...inProg];
    if (activeItems.length) {
      const list = el('div', 'd-flex flex-column gap-2');
      activeItems.forEach((t) => {
        const row = el('div', 'planner-active-row');
        const info = el('div', 'd-flex flex-wrap align-items-center gap-2 small');
        info.appendChild(el('strong', 'planner-val-text', t.title));
        info.appendChild(buildEvidenceBadge(t.status === 'needs_revision' ? 'unassessed' : 'candidate', STATUS_LABELS[t.status] || t.status));
        row.appendChild(info);

        const actions = el('div', 'd-flex flex-wrap gap-2');
        const doneBtn = el('button', 'ui-btn ui-btn-primary ui-btn-sm planner-touch-btn', 'Mark Complete');
        doneBtn.type = 'button';
        doneBtn.addEventListener('click', () => updateStatus(t.id, 'self_reported_complete', 'pl-tasks-alert'));
        const postBtn = el('button', 'ui-btn ui-btn-secondary ui-btn-sm planner-touch-btn', 'Postpone');
        postBtn.type = 'button';
        postBtn.addEventListener('click', () => recAction(t.id, 'postpone', 'pl-tasks-alert'));
        actions.append(doneBtn, postBtn);
        row.appendChild(actions);
        list.appendChild(row);
      });
      host.appendChild(list);
    } else {
      host.appendChild(el('p', 'small text-secondary mb-0', 'No items currently marked In Progress or Needs Revision. Use Priority Next Actions, the Study Schedule, or curriculum tabs above to track progress.'));
    }

    const fillList = (id, items, emptyText, fmt) => {
      const ul = document.getElementById(id);
      ul.replaceChildren();
      if (!items.length) ul.appendChild(el('li', 'text-secondary', emptyText));
      else items.forEach((x) => ul.appendChild(el('li', 'mb-1', fmt(x))));
    };
    fillList('pl-completed-list', wp.completed_tasks, 'None marked complete yet.', (x) => `${x.title} (self-reported)`);
    fillList('pl-milestones-list', wp.upcoming_milestones, 'Everything fits in this week.', (x) => `${x.title} (~${x.estimated_hours} h)`);

    const defList = document.getElementById('pl-deferred-list');
    defList.replaceChildren();
    const deferred = state.recommendations.deferred || [];
    if (!deferred.length) {
      defList.appendChild(el('span', 'text-secondary', 'No postponed or dismissed items.'));
    } else {
      deferred.forEach((d) => {
        const row = el('div', 'planner-deferred-row');
        const label = ACTION_PAST_LABELS[d.action] || d.action;
        const left = el('div', 'd-flex flex-wrap align-items-center gap-2');
        left.appendChild(el('span', 'planner-val-text', d.title));
        left.appendChild(el('span', 'planner-meta-chip', label));
        const restore = el('button', 'ui-btn ui-btn-secondary ui-btn-sm planner-touch-btn', 'Restore');
        restore.type = 'button';
        restore.addEventListener('click', () => recAction(d.id, 'restore', 'pl-tasks-alert'));
        row.append(left, restore);
        defList.appendChild(row);
      });
    }
  }

  function renderProfileForm() {
    const p = state.profile;
    const trackSel = document.getElementById('pl-pref-track');
    if (trackSel.options.length <= 1) {
      state.available_tracks.forEach((tr) => {
        const opt = el('option', '', tr.label);
        opt.value = tr.id;
        trackSel.appendChild(opt);
      });
    }
    trackSel.value = p.field_provenance.target_track === 'user_provided' ? p.target_track : '';
    document.getElementById('pl-src-track').textContent = `(${formatProvenanceLabel(p.field_provenance.target_track)})`;
    document.getElementById('pl-pref-lang').value = p.primary_language || 'unspecified';
    document.getElementById('pl-pref-level').value = p.experience_level || 'unspecified';
    document.getElementById('pl-pref-strengths').value = (p.user_strengths || []).join(', ');
    document.getElementById('pl-pref-weak').value = (p.user_weak_topics || []).join(', ');
    document.getElementById('pl-pref-hours').value = p.field_provenance.weekly_hours === 'user_provided' ? p.weekly_hours : '';
    document.getElementById('pl-pref-intensity').value = p.intensity || 'balanced';
    document.getElementById('pl-pref-date').value = p.target_date || '';

    const sc = p.session_context;
    const scNote = sc.has_completed_resume
      ? `Analyzed role "${sc.target_role}" (${sc.extracted_skills.length} skills, ${sc.extracted_gaps.length} gaps read live from your session; never duplicated).`
      : 'No completed resume analysis in this session yet — planner works with your optional preferences alone.';
    document.getElementById('pl-session-context-note').textContent = scNote;
    document.getElementById('pl-storage-disclosure').textContent = state.storage_disclosure;
  }

  function renderAll() {
    if (!state) return;
    const titleMap = buildTitleMap(state);
    renderHeader();
    renderOverview();
    renderDsaRoadmap(titleMap);
    renderCareerTrack();
    renderWeekly();
    renderTaskLedger();
    renderEvidenceCards();
    renderProfileForm();
  }

  document.getElementById('pl-profile-form')?.addEventListener('submit', (e) => {
    e.preventDefault();
    const rawHours = document.getElementById('pl-pref-hours').value.trim();
    const splitTerms = (val) => val.split(',').map((s) => s.trim()).filter(Boolean);
    const payload = {
      target_track: document.getElementById('pl-pref-track').value || null,
      primary_language: document.getElementById('pl-pref-lang').value,
      experience_level: document.getElementById('pl-pref-level').value,
      strengths: splitTerms(document.getElementById('pl-pref-strengths').value),
      weak_topics: splitTerms(document.getElementById('pl-pref-weak').value),
      weekly_hours: rawHours ? parseInt(rawHours, 10) : null,
      intensity: document.getElementById('pl-pref-intensity').value,
      target_date: document.getElementById('pl-pref-date').value || null,
    };
    mutate('/api/planner/profile', payload, 'Preferences saved and roadmap recalculated.', 'pl-prefs-alert');
  });

  // Preserve form input values whenever add-skill fails (e.g., 409 duplicate).
  document.getElementById('pl-add-skill-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    showBoxAlert('pl-add-skill-error', '');
    const titleInput = document.getElementById('pl-custom-title');
    const whyInput = document.getElementById('pl-custom-why');
    const hoursInput = document.getElementById('pl-custom-hours');
    const title = titleInput.value.trim();
    const why = whyInput.value.trim();
    const hours = parseInt(hoursInput.value, 10) || 3;
    if (!title) {
      showBoxAlert('pl-add-skill-error', 'Enter a skill title before adding.', 'error', true);
      titleInput.focus();
      return;
    }
    const ok = await mutate('/api/planner/track/skill', {
      track_id: state.career_track.id,
      action: 'add',
      title,
      why_it_matters: why || undefined,
      estimated_hours: hours,
    }, 'Custom skill added.', 'pl-add-skill-error');
    if (ok) {
      e.target.reset();
      hoursInput.value = '3';
      showBoxAlert('pl-track-alert', 'Custom skill added.', 'success', false);
      showBoxAlert('pl-add-skill-error', '');
    }
  });

  // D3: Explicit accessible inline confirmations for all 4 destructive resets.
  document.getElementById('pl-track-reset-btn')?.addEventListener('click', (e) => {
    buildInlineConfirm({
      hostEl: document.getElementById('pl-track-reset-confirm'),
      triggerBtn: e.currentTarget,
      title: `Reset "${state.career_track.label}" track to defaults?`,
      body: 'Removes all custom skills added to this track and restores hidden default skills. Your study progress on other tracks and official assessment scores are untouched.',
      confirmLabel: 'Confirm Reset Track',
      onConfirm: () => mutate(
        '/api/planner/track/skill',
        { track_id: state.career_track.id, action: 'reset_track' },
        'Track reset to defaults.',
        'pl-track-alert'
      ),
    });
  });

  document.querySelectorAll('.pl-regen-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      mutate('/api/planner/plan/regenerate', { strategy: btn.dataset.strategy }, 'Weekly plan updated.', 'pl-schedule-alert');
    });
  });

  document.getElementById('pl-reset-profile-btn')?.addEventListener('click', (e) => {
    buildInlineConfirm({
      hostEl: document.getElementById('pl-prefs-confirm'),
      triggerBtn: e.currentTarget,
      title: 'Reset preparation preferences?',
      body: 'Clears your chosen track, language, experience level, strengths, difficult topics, weekly hours, intensity, and target date. Your self-reported task progress and official assessment scores remain intact.',
      confirmLabel: 'Confirm Reset Preferences',
      onConfirm: () => mutate('/api/planner/reset', { scope: 'profile' }, 'Preparation preferences reset.', 'pl-prefs-alert'),
    });
  });

  document.getElementById('pl-reset-progress-btn')?.addEventListener('click', (e) => {
    buildInlineConfirm({
      hostEl: document.getElementById('pl-prefs-confirm'),
      triggerBtn: e.currentTarget,
      title: 'Reset self-reported progress only?',
      body: 'Clears all self-reported DSA/track statuses, saved study notes, and postponed/dismissed items. Your preferences, custom track skills, and official assessment scores remain intact.',
      confirmLabel: 'Confirm Reset Progress',
      onConfirm: () => mutate('/api/planner/reset', { scope: 'progress' }, 'Self-reported progress cleared.', 'pl-prefs-alert'),
    });
  });

  document.getElementById('pl-reset-all-btn')?.addEventListener('click', (e) => {
    buildInlineConfirm({
      hostEl: document.getElementById('pl-prefs-confirm'),
      triggerBtn: e.currentTarget,
      title: 'Reset all planner data?',
      body: 'Removes all planner preferences, custom track skills, hidden defaults, self-reported statuses, study notes, and postponed/dismissed items. Official resume, interview, coding, and AI roadmap scores are untouched.',
      confirmLabel: 'Confirm Reset All',
      onConfirm: () => mutate('/api/planner/reset', { scope: 'all' }, 'All planner data cleared (official assessments untouched).', 'pl-prefs-alert'),
    });
  });

  renderAll();
  activateRequestedTab();
});
