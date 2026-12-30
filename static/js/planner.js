/**
 * static/js/planner.js
 *
 * Frontend controller for AceInterview AI Phase 6:
 * Personalized DSA Roadmap & Career Guidance (/planner).
 *
 * Guarantees:
 * - Zero `innerHTML` usage (textContent / DOM APIs only).
 * - Sends `X-CSRFToken` on every POST request.
 * - Zero AI/LLM calls, zero external requests.
 * - Displays browser-local practice history strictly as untrusted read-only reference;
 *   never sends local pass results to mutate server state or official scores.
 */

import {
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

function getCsrfToken() {
  return document.querySelector('meta[name="csrf-token"]')?.getAttribute('content') || '';
}

function el(tag, className = '', text = null) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== null && text !== undefined) node.textContent = String(text);
  return node;
}

function showAlert(msg, variant = 'info') {
  const box = document.getElementById('planner-alert');
  if (!box) return;
  if (!msg) {
    box.classList.add('d-none');
    box.textContent = '';
    return;
  }
  box.className = `alert alert-${variant} py-2 px-3 small mb-3`;
  box.textContent = msg;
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

function buildStatusControls(item, onUpdate) {
  const wrap = el('div', 'd-flex flex-wrap align-items-center gap-2');
  const sel = el('select', 'form-select form-select-sm form-dark w-auto');
  sel.setAttribute('aria-label', `Self-reported status for ${item.title}`);
  for (const [val, label] of Object.entries(STATUS_LABELS)) {
    const opt = el('option', '', label);
    opt.value = val;
    if (item.status === val) opt.selected = true;
    sel.appendChild(opt);
  }
  sel.addEventListener('change', () => onUpdate(item.id, sel.value));
  wrap.appendChild(sel);

  const chip = el(
    'span',
    `badge planner-provenance-chip ${item.status === 'self_reported_complete' ? 'bg-success text-light' : 'bg-surface border border-secondary text-secondary'}`,
    item.status === 'not_started' ? 'Not started' : `Self-reported: ${STATUS_LABELS[item.status] || item.status}`
  );
  wrap.appendChild(chip);
  return wrap;
}

function renderUnifiedTasks(state, onStatus, onAction) {
  const host = document.getElementById('pl-unified-tasks');
  if (!host) return;
  host.replaceChildren();

  const items = [];
  const seen = new Set();
  const pushItem = (rec, topicGroup) => {
    if (!rec || !rec.id || seen.has(rec.id)) return;
    seen.add(rec.id);
    items.push({ ...rec, topicGroup });
  };

  (state.dsa_roadmap || []).forEach((it) => {
    if (it.status !== 'not_started') pushItem(it, 'DSA Curriculum');
  });
  (state.career_track?.skills || []).forEach((it) => {
    if (it.status !== 'not_started') pushItem(it, state.career_track?.label || 'Career Track');
  });
  (state.weekly_plan?.today_tasks || []).forEach((it) => {
    pushItem(it, 'Scheduled Today');
  });
  (state.weekly_plan?.this_week_goals || []).forEach((it) => {
    pushItem(it, 'This Week');
  });

  if (!items.length) {
    host.appendChild(el('p', 'small text-secondary mb-0', 'No tasks active yet. Pick a recommended next action above or update any DSA / Career Track topic.'));
    return;
  }

  items.slice(0, 14).forEach((t) => {
    const row = el('div', 'd-flex flex-wrap justify-content-between align-items-center gap-2 bg-dark-slate border border-secondary rounded-3 px-3 py-2');
    const info = el('div', 'small');
    info.appendChild(el('strong', 'text-light me-2', t.title));
    info.appendChild(el('span', 'badge bg-surface border border-secondary text-secondary me-1', t.topicGroup));
    const stLabel = STATUS_LABELS[t.status] || t.status || 'Not started';
    info.appendChild(el(
      'span',
      `badge ${t.status === 'self_reported_complete' ? 'bg-success text-light' : 'bg-surface border border-info text-info'}`,
      stLabel
    ));
    row.appendChild(info);

    const actions = el('div', 'd-flex flex-wrap gap-1');
    if (t.status === 'self_reported_complete') {
      const reopenBtn = el('button', 'btn btn-sm btn-outline-warning py-0 px-2', 'Reopen');
      reopenBtn.type = 'button';
      reopenBtn.addEventListener('click', () => onStatus(t.id, 'not_started'));
      actions.appendChild(reopenBtn);
    } else {
      const doneBtn = el('button', 'btn btn-sm btn-outline-success py-0 px-2', 'Mark Complete');
      doneBtn.type = 'button';
      doneBtn.addEventListener('click', () => onStatus(t.id, 'self_reported_complete'));
      actions.appendChild(doneBtn);
      if (t.status !== 'in_progress') {
        const progBtn = el('button', 'btn btn-sm btn-outline-info py-0 px-2', 'In Progress');
        progBtn.type = 'button';
        progBtn.addEventListener('click', () => onStatus(t.id, 'in_progress'));
        actions.appendChild(progBtn);
      }
      const postBtn = el('button', 'btn btn-sm btn-outline-secondary py-0 px-2', 'Postpone');
      postBtn.type = 'button';
      postBtn.addEventListener('click', () => onAction(t.id, 'postpone'));
      actions.appendChild(postBtn);
    }
    row.appendChild(actions);
    host.appendChild(row);
  });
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

  async function mutate(url, payload, okMsg = '') {
    showAlert('');
    try {
      state = await apiPost(url, payload);
      localOverlay = loadLocalPracticeOverlay();
      renderAll();
      if (okMsg) showAlert(okMsg, 'success');
    } catch (err) {
      showAlert(err.message || 'Unable to save planner update.', 'danger');
    }
  }

  function updateStatus(itemId, status) {
    mutate('/api/planner/progress', { item_id: itemId, status }, 'Self-reported progress updated.');
  }

  function recAction(itemId, action) {
    mutate('/api/planner/recommendation/action', { item_id: itemId, action }, `Updated recommendation (${action}).`);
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

    document.getElementById('pl-rec-count').textContent = `${state.recommendations.top_next_actions.length} of ${state.recommendations.all_ranked_count} incomplete items shown`;
    document.getElementById('pl-rec-methodology').textContent = state.recommendations.methodology_note;

    const recGrid = document.getElementById('pl-top-recs');
    recGrid.replaceChildren();
    const topRecs = state.recommendations.top_next_actions || [];
    if (!topRecs.length) {
      recGrid.appendChild(el('div', 'col-12 small text-secondary', 'All current active items are marked self-reported complete or postponed. Review completed milestones or add a custom career-track skill.'));
    } else {
      topRecs.forEach((rec) => {
        const col = el('div', 'col-lg-4 col-md-6');
        const card = el('div', `planner-rec-card rounded-3 p-3 h-100 d-flex flex-column ${rec.blocked_by_prerequisites ? 'is-blocked' : ''}`);
        const top = el('div', 'd-flex justify-content-between align-items-start gap-2 mb-2');
        top.appendChild(el('h3', 'h6 fw-bold text-light mb-0', rec.title));
        top.appendChild(el('span', 'badge bg-surface border border-info text-info font-monospace', `+${rec.priority}`));
        card.appendChild(top);
        card.appendChild(el('p', 'small text-secondary mb-2', rec.reason));

        const sigWrap = el('div', 'd-flex flex-wrap gap-1 mb-2');
        (rec.signals || []).forEach((s) => {
          const sign = s.weight >= 0 ? `+${s.weight}` : String(s.weight);
          sigWrap.appendChild(el('span', 'badge bg-surface border border-secondary text-secondary planner-provenance-chip', `${formatProvenanceLabel(s.source)} (${sign})`));
        });
        card.appendChild(sigWrap);

        card.appendChild(el('div', 'small text-info mt-auto mb-2', rec.recommended_next_action));

        const btns = el('div', 'd-flex flex-wrap gap-1');
        const inProgBtn = el('button', 'btn btn-sm btn-outline-info py-0 px-2', 'In Progress');
        inProgBtn.type = 'button';
        inProgBtn.addEventListener('click', () => updateStatus(rec.id, 'in_progress'));
        const doneBtn = el('button', 'btn btn-sm btn-outline-success py-0 px-2', 'Mark Complete');
        doneBtn.type = 'button';
        doneBtn.addEventListener('click', () => updateStatus(rec.id, 'self_reported_complete'));
        const postBtn = el('button', 'btn btn-sm btn-outline-secondary py-0 px-2', 'Postpone');
        postBtn.type = 'button';
        postBtn.addEventListener('click', () => recAction(rec.id, 'postpone'));
        const disBtn = el('button', 'btn btn-sm btn-outline-secondary py-0 px-2', 'Dismiss');
        disBtn.type = 'button';
        disBtn.addEventListener('click', () => recAction(rec.id, 'dismiss'));
        btns.append(inProgBtn, doneBtn, postBtn, disBtn);
        card.appendChild(btns);

        col.appendChild(card);
        recGrid.appendChild(col);
      });
    }

    const defCard = document.getElementById('pl-deferred-card');
    const defList = document.getElementById('pl-deferred-list');
    if (defList) {
      defList.replaceChildren();
      const deferred = state.recommendations.deferred || [];
      if (defCard) defCard.classList.toggle('d-none', deferred.length === 0);
      if (!deferred.length) {
        defList.appendChild(el('span', 'text-muted', 'No postponed or dismissed items.'));
      } else {
        deferred.forEach((d) => {
          const row = el('div', 'd-flex flex-wrap justify-content-between align-items-center gap-2 bg-surface border border-secondary rounded-2 px-2 py-1 small');
          row.appendChild(el('span', 'text-light', `${d.title} (${d.action})`));
          const restore = el('button', 'btn btn-sm btn-outline-info py-0 px-2', 'Restore');
          restore.type = 'button';
          restore.addEventListener('click', () => recAction(d.id, 'restore'));
          row.appendChild(restore);
          defList.appendChild(row);
        });
      }
    }

    const evGrid = document.getElementById('pl-evidence-cards');
    evGrid.replaceChildren();
    const ev = state.evidence_summary;
    const entries = [
      { title: ev.self_reported_progress.label, badge: formatProvenanceLabel(ev.self_reported_progress.provenance), body: ev.self_reported_progress.description, tone: 'secondary' },
      { title: ev.browser_local_practice.label, badge: formatProvenanceLabel(ev.browser_local_practice.provenance), body: ev.browser_local_practice.description, tone: 'warning' },
      { title: ev.resume_assessment.label, badge: ev.resume_assessment.available ? `${ev.resume_assessment.score}% · Deterministic` : 'Not available', body: 'Official deterministic resume scoring stored in server session.', tone: ev.resume_assessment.available ? 'success' : 'secondary' },
      { title: ev.mock_interview.label, badge: ev.mock_interview.available ? `${ev.mock_interview.score}% · AI Rubric` : 'Not available', body: 'Rubric-weighted mock interview evaluation (separate from planner).', tone: ev.mock_interview.available ? 'info' : 'secondary' },
      { title: ev.coding_static_review.label, badge: ev.coding_static_review.available ? `${ev.coding_static_review.score}% · Static Review` : 'Not available', body: 'AI static analysis only — NOT hidden-test execution.', tone: ev.coding_static_review.available ? 'info' : 'secondary' },
      { title: ev.server_verified_dsa_grading.label, badge: 'Unavailable', body: 'Server-side sandboxed grading is not implemented in this version.', tone: 'secondary' },
    ];
    entries.forEach((entry) => {
      const col = el('div', 'col-lg-4 col-md-6');
      const card = el('div', `card border-${entry.tone} p-3 h-100`);
      const h = el('div', 'd-flex justify-content-between align-items-start gap-2 mb-1');
      h.appendChild(el('strong', 'small text-light', entry.title));
      card.appendChild(h);
      card.appendChild(el('span', `badge bg-surface border border-${entry.tone} text-${entry.tone} planner-provenance-chip align-self-start mb-2`, entry.badge));
      card.appendChild(el('p', 'small text-secondary mb-0', entry.body));
      col.appendChild(card);
      evGrid.appendChild(col);
    });
    document.getElementById('pl-local-storage-note').textContent = state.storage_disclosure;
  }

  function renderDsaRoadmap() {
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
      const card = el('section', 'card planner-stage-card rounded-4 p-3 p-md-4 shadow');
      card.appendChild(el('h2', 'h5 font-poppins fw-bold text-light mb-3', label));
      const list = el('div', 'd-flex flex-column gap-3');

      items.forEach((item) => {
        const row = el('div', `planner-item-row status-${item.status}`);
        const top = el('div', 'd-flex flex-wrap justify-content-between align-items-start gap-2 mb-2');
        const left = el('div', '');
        left.appendChild(el('h3', 'h6 fw-bold text-light mb-1', `${item.topic} · ~${item.estimated_hours} h`));
        left.appendChild(el('p', 'small text-secondary mb-1', item.why_it_matters));
        left.appendChild(el('p', 'small text-light mb-0', `Objective: ${item.learning_objective}`));
        top.appendChild(left);
        top.appendChild(buildStatusControls(item, updateStatus));
        row.appendChild(top);

        if (item.prerequisites && item.prerequisites.length) {
          row.appendChild(el('div', 'small text-muted mb-2', `Prerequisites: ${item.prerequisites.join(', ')}`));
        }

        const covTone = item.coverage_status === 'supported' ? 'text-success' : (item.coverage_status === 'limited_coverage' ? 'text-info' : 'text-warning');
        row.appendChild(el('div', `small ${covTone} mb-2`, item.coverage_note));

        if (item.recommended_problems && item.recommended_problems.length) {
          const pWrap = el('div', 'd-flex flex-wrap gap-2 mb-2');
          item.recommended_problems.forEach((prob) => {
            const chip = el('div', 'planner-problem-chip');
            const link = el('a', 'text-info text-decoration-none fw-semibold', `${prob.title} (${prob.difficulty})`);
            link.href = '/coding';
            chip.appendChild(link);
            chip.appendChild(el('span', 'badge bg-surface border border-success text-success planner-provenance-chip', 'curated_verified'));
            chip.appendChild(el('span', 'text-muted font-monospace', prob.problem_id));
            const localHit = localOverlay.byProblem[prob.problem_id];
            if (localHit) {
              chip.appendChild(el('span', 'badge bg-surface border border-warning text-warning planner-provenance-chip', localHit.label));
            }
            chip.title = prob.fit_reason;
            pWrap.appendChild(chip);
          });
          row.appendChild(pWrap);
        }

        row.appendChild(el('div', 'small text-secondary', `Next action: ${item.recommended_next_action}`));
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
      titleLine.appendChild(el('h3', 'h6 fw-bold text-light mb-0', `${sk.title} · ~${sk.estimated_hours} h`));
      titleLine.appendChild(el('span', `badge bg-surface border ${sk.is_custom ? 'border-info text-info' : 'border-secondary text-secondary'} planner-provenance-chip`, sk.is_custom ? 'Custom' : 'Track default'));
      left.appendChild(titleLine);
      left.appendChild(el('p', 'small text-secondary mb-1', sk.why_it_matters));
      left.appendChild(el('p', 'small text-light mb-0', `Objective: ${sk.learning_objective}`));
      top.appendChild(left);

      const controls = el('div', 'd-flex flex-wrap align-items-center gap-2');
      controls.appendChild(buildStatusControls(sk, updateStatus));
      const editBtn = el('button', 'btn btn-sm btn-outline-danger py-0 px-2', sk.is_custom ? 'Remove' : 'Hide');
      editBtn.type = 'button';
      editBtn.addEventListener('click', () => mutate(
        '/api/planner/track/skill',
        { track_id: tr.id, action: sk.is_custom ? 'remove' : 'hide_default', skill_id: sk.id },
        sk.is_custom ? 'Custom skill removed.' : 'Default skill hidden (you can restore it below).'
      ));
      controls.appendChild(editBtn);
      top.appendChild(controls);
      row.appendChild(top);
      row.appendChild(el('div', 'small text-secondary', `Suggested practice: ${sk.suggested_practice}`));
      skillsWrap.appendChild(row);
    });

    const hiddenWrap = document.getElementById('pl-hidden-defaults-wrap');
    const hiddenList = document.getElementById('pl-hidden-defaults');
    hiddenList.replaceChildren();
    const hidden = tr.hidden_defaults || [];
    hiddenWrap.classList.toggle('d-none', hidden.length === 0);
    hidden.forEach((h) => {
      const btn = el('button', 'btn btn-sm btn-outline-info', `Restore: ${h.title}`);
      btn.type = 'button';
      btn.addEventListener('click', () => mutate(
        '/api/planner/track/skill',
        { track_id: tr.id, action: 'restore_default', skill_id: h.id },
        `Restored "${h.title}".`
      ));
      hiddenList.appendChild(btn);
    });
  }

  function renderWeekly() {
    const wp = state.weekly_plan;
    document.getElementById('pl-weekly-meta').textContent = `${formatMinutes(wp.allocated_minutes)} scheduled within ${formatMinutes(wp.budget_minutes)} budget (${wp.intensity}, cap ${wp.weekly_hours_configured} h/week).`;
    document.getElementById('pl-calm-guidance').textContent = wp.calm_guidance;

    const todayWrap = document.getElementById('pl-today-tasks');
    todayWrap.replaceChildren();
    if (!wp.today_tasks.length) {
      todayWrap.appendChild(el('div', 'col-12 small text-secondary', 'No tasks currently scheduled for today. Adjust availability or add skills to begin.'));
    } else {
      wp.today_tasks.forEach((t) => {
        const col = el('div', 'col-md-6');
        const card = el('div', 'planner-day-card is-today');
        card.appendChild(el('div', 'fw-bold text-light small mb-1', `${t.day} (Today) · ${t.title} (${formatMinutes(t.allocated_minutes)})`));
        card.appendChild(el('div', 'small text-secondary mb-2', t.next_action));
        const b = el('button', 'btn btn-sm btn-outline-success py-0 px-2 me-1', 'Mark Complete');
        b.type = 'button';
        b.addEventListener('click', () => updateStatus(t.id, 'self_reported_complete'));
        const p = el('button', 'btn btn-sm btn-outline-secondary py-0 px-2', 'Postpone');
        p.type = 'button';
        p.addEventListener('click', () => recAction(t.id, 'postpone'));
        card.append(b, p);
        col.appendChild(card);
        todayWrap.appendChild(col);
      });
    }

    const weekWrap = document.getElementById('pl-week-schedule');
    weekWrap.replaceChildren();
    wp.this_week_goals.forEach((t) => {
      const col = el('div', 'col-lg-4 col-md-6');
      const card = el('div', `planner-day-card h-100 ${t.is_today ? 'is-today' : ''}`);
      card.appendChild(el('div', 'small text-info font-monospace mb-1', `${t.day} · ${formatMinutes(t.allocated_minutes)}`));
      card.appendChild(el('div', 'fw-semibold text-light small mb-1', t.title));
      card.appendChild(el('div', 'small text-secondary', `Status: ${STATUS_LABELS[t.status] || t.status}`));
      col.appendChild(card);
      weekWrap.appendChild(col);
    });

    const fillList = (id, items, emptyText, fmt) => {
      const ul = document.getElementById(id);
      ul.replaceChildren();
      if (!items.length) ul.appendChild(el('li', 'text-muted', emptyText));
      else items.forEach((x) => ul.appendChild(el('li', 'mb-1', fmt(x))));
    };
    fillList('pl-completed-list', wp.completed_tasks, 'None marked complete yet.', (x) => `${x.title} (self-reported)`);
    fillList('pl-postponed-list', wp.missed_or_postponed_tasks, 'No postponed or missed tasks.', (x) => `${x.title} (${x.action})`);
    fillList('pl-milestones-list', wp.upcoming_milestones, 'Everything fits in this week.', (x) => `${x.title} (~${x.estimated_hours} h)`);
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
    renderHeader();
    renderOverview();
    renderDsaRoadmap();
    renderCareerTrack();
    renderWeekly();
    renderUnifiedTasks(state, updateStatus, recAction);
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
    mutate('/api/planner/profile', payload, 'Preferences saved and roadmap recalculated.');
  });

  document.getElementById('pl-add-skill-form')?.addEventListener('submit', (e) => {
    e.preventDefault();
    const title = document.getElementById('pl-custom-title').value.trim();
    const why = document.getElementById('pl-custom-why').value.trim();
    const hours = parseInt(document.getElementById('pl-custom-hours').value, 10) || 3;
    mutate('/api/planner/track/skill', {
      track_id: state.career_track.id,
      action: 'add',
      title,
      why_it_matters: why || undefined,
      estimated_hours: hours,
    }, 'Custom skill added.').then(() => {
      e.target.reset();
      document.getElementById('pl-custom-hours').value = '3';
    });
  });

  document.getElementById('pl-track-reset-btn')?.addEventListener('click', () => {
    mutate('/api/planner/track/skill', { track_id: state.career_track.id, action: 'reset_track' }, 'Track reset to defaults.');
  });

  document.querySelectorAll('.pl-regen-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      mutate('/api/planner/plan/regenerate', { strategy: btn.dataset.strategy }, 'Weekly plan updated.');
    });
  });

  document.getElementById('pl-reset-profile-btn')?.addEventListener('click', () => {
    mutate('/api/planner/reset', { scope: 'profile' }, 'Preparation preferences reset.');
  });
  document.getElementById('pl-reset-progress-btn')?.addEventListener('click', () => {
    mutate('/api/planner/reset', { scope: 'progress' }, 'Self-reported progress cleared.');
  });
  document.getElementById('pl-reset-all-btn')?.addEventListener('click', () => {
    mutate('/api/planner/reset', { scope: 'all' }, 'All planner data cleared (official assessments untouched).');
  });

  renderAll();
  activateRequestedTab();
});
