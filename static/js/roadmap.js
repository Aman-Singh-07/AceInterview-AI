document.addEventListener("DOMContentLoaded", () => {
    const readyState = document.getElementById('roadmap-ready-state');
    const generateBtn = document.getElementById('generate-roadmap-btn');
    const regenBtn = document.getElementById('regenerate-roadmap-btn');
    const loadingOverlay = document.getElementById('loading-overlay');
    const roadmapDashboard = document.getElementById('roadmap-dashboard');
    const roadmapErrorAlert = document.getElementById('roadmap-error-alert');
    const regenNotice = document.getElementById('roadmap-regen-notice');
    const liveStatus = document.getElementById('planner-live-status');
    const coachForm = document.getElementById('coach-form');
    const coachInput = document.getElementById('coach-input');
    const chatHistory = document.getElementById('coach-chat-history');
    const sendBtn = document.getElementById('coach-send-btn');

    let isGeneratingRoadmap = false;
    let hasValidDisplayedRoadmap = false;
    let coachUnlockedState = Boolean(coachInput && !coachInput.disabled);

    function announce(msg) {
        if (liveStatus && msg) {
            liveStatus.textContent = '';
            setTimeout(() => { liveStatus.textContent = String(msg); }, 10);
        }
    }

    function clearResolvedPrereqFlashes(stages) {
        stages.forEach(stage => {
            document.querySelectorAll(`[data-flash-prereq="${stage}"]`).forEach(el => el.remove());
        });
        const container = document.getElementById('flash-container');
        if (container && container.children.length === 0) {
            container.remove();
        }
    }

    // Preserve the shared Phase 4 five-item navbar without replacing elements or destroying icons.
    function syncRoadmapNavbar(reportUnlocked) {
        const roadmapLink = document.querySelector('[data-nav-stage="roadmap"] a');
        if (!roadmapLink) return;
        const existingIcon = roadmapLink.querySelector('i');
        const existingSr = roadmapLink.querySelector('.visually-hidden');
        if (reportUnlocked && !existingIcon) {
            const icon = document.createElement('i');
            icon.className = 'bi bi-check-circle-fill text-success small ms-1';
            icon.setAttribute('aria-hidden', 'true');
            const sr = document.createElement('span');
            sr.className = 'visually-hidden';
            sr.textContent = ' (Completed)';
            roadmapLink.appendChild(document.createTextNode(' '));
            roadmapLink.appendChild(icon);
            roadmapLink.appendChild(sr);
        } else if (!reportUnlocked && existingIcon) {
            existingIcon.remove();
            if (existingSr) existingSr.remove();
        }
    }

    function setAlertContent(box, toneClass, message, retryLabel = null) {
        if (!box) return;
        box.className = `ui-alert ${toneClass} mb-3`;
        box.replaceChildren();
        const icon = document.createElement('i');
        icon.className = toneClass === 'ui-alert-error'
            ? 'bi bi-exclamation-octagon ui-alert-icon'
            : (toneClass === 'ui-alert-warning' ? 'bi bi-exclamation-triangle ui-alert-icon' : 'bi bi-info-circle ui-alert-icon');
        icon.setAttribute('aria-hidden', 'true');
        const body = document.createElement('div');
        body.className = 'd-flex flex-wrap justify-content-between align-items-center gap-2 w-100';
        const p = document.createElement('p');
        p.className = 'ui-alert-body mb-0';
        p.textContent = message;
        body.appendChild(p);
        if (retryLabel) {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.id = 'roadmap-fallback-retry-btn';
            btn.className = 'ui-btn ui-btn-secondary ui-btn-sm planner-touch-btn';
            btn.textContent = retryLabel;
            btn.addEventListener('click', () => generateRoadmap());
            body.appendChild(btn);
        }
        box.append(icon, body);
        box.classList.remove('d-none');
    }

    function renderRoadmap(result) {
        const data = result.data;
        const alertBox = document.getElementById('roadmap-quality-alert');
        const reportBtn = document.getElementById('view-report-btn');
        const reportLabel = document.getElementById('view-report-label');
        const reportNote = document.getElementById('report-locked-note');
        const coachSection = document.getElementById('coach-section');
        const coachNote = document.getElementById('coach-locked-note');

        const isFallback = Boolean(result.is_fallback || result.score_is_fallback);

        // D2: Never overwrite a previously valid displayed roadmap with a fallback response.
        if (isFallback && hasValidDisplayedRoadmap) {
            if (loadingOverlay) loadingOverlay.classList.add('d-none');
            if (readyState) readyState.classList.add('d-none');
            if (roadmapDashboard) roadmapDashboard.classList.remove('d-none');
            setAlertContent(
                regenNotice,
                'ui-alert-warning',
                'Regeneration returned an incomplete or fallback result — your previous valid roadmap was retained.',
                'Retry Refresh'
            );
            if (regenNotice) regenNotice.focus();
            announce('Roadmap regeneration returned fallback defaults; previous valid roadmap retained.');
            restoreActionButtons();
            return;
        }

        if (regenNotice) regenNotice.classList.add('d-none');

        const reportUnlocked = Boolean(result.report_unlocked) && !isFallback;
        const coachUnlocked = Boolean(result.coach_unlocked !== undefined ? result.coach_unlocked : result.report_unlocked) && !isFallback;
        coachUnlockedState = coachUnlocked;
        hasValidDisplayedRoadmap = !isFallback;

        if (reportBtn) {
            reportBtn.href = '/report';
            reportBtn.removeAttribute('aria-disabled');
            reportBtn.classList.remove('d-none');
        }
        if (reportLabel) {
            reportLabel.textContent = reportUnlocked ? 'View & Download Final Report' : 'View & Download Partial Report';
        } else if (reportBtn) {
            const span = reportBtn.querySelector('span');
            if (span) span.textContent = reportUnlocked ? 'View & Download Final Report' : 'View & Download Partial Report';
        }
        if (reportNote) {
            if (reportUnlocked) {
                reportNote.classList.add('d-none');
            } else {
                reportNote.textContent = 'Partial report is available now; generate an up-to-date AI roadmap for full workspace guidance.';
                reportNote.classList.remove('d-none');
            }
        }
        if (coachSection) coachSection.classList.toggle('d-none', !coachUnlocked);
        if (coachInput) coachInput.disabled = !coachUnlocked;
        if (sendBtn) sendBtn.disabled = !coachUnlocked;
        if (coachNote) {
            if (coachUnlocked) {
                coachNote.classList.add('d-none');
            } else {
                coachNote.textContent = 'The roadmap used fallback defaults. Retry generating your roadmap to unlock the AI Career Coach.';
                coachNote.classList.remove('d-none');
            }
        }

        syncRoadmapNavbar(reportUnlocked);

        if (reportUnlocked) {
            clearResolvedPrereqFlashes(['report', 'coach', 'roadmap']);
        }

        if (alertBox) {
            if (isFallback) {
                setAlertContent(
                    alertBox,
                    'ui-alert-warning',
                    'Fallback Roadmap: AI output could not be fully parsed, so generic guidance is shown.',
                    'Retry Roadmap'
                );
            } else if (result.is_partial) {
                setAlertContent(
                    alertBox,
                    'ui-alert-neutral',
                    'Partial AI Roadmap: Some roadmap sections were backfilled with default recommendations.'
                );
            } else {
                alertBox.classList.add('d-none');
                alertBox.replaceChildren();
            }
        }

        document.getElementById('rm-summary').textContent = data.summary || 'No summary available.';
        const coverageEl = document.getElementById('rm-readiness');
        const avgLabelEl = document.getElementById('rm-avg-label');
        if (coverageEl && typeof result.completed_stage_count === 'number') {
            coverageEl.textContent = `${result.completed_stage_count}/3 stages`;
            if (avgLabelEl) {
                avgLabelEl.textContent = (result.completed_stage_count > 0 && result.completed_stage_count < 3)
                    ? `Partial Assessment Average (${result.completed_stage_count}/3):`
                    : 'Assessment Average:';
            }
        }
        const detEl = document.getElementById('rm-deterministic');
        if (detEl) {
            detEl.textContent = (result.deterministic_aggregate_score !== null && result.deterministic_aggregate_score !== undefined)
                ? `${result.deterministic_aggregate_score}%`
                : 'Not yet assessed';
        }
        document.getElementById('rm-motivation').textContent = data.motivation ? `"${data.motivation}"` : '';

        const skillsContainer = document.getElementById('rm-skills');
        skillsContainer.replaceChildren();
        const safeSkills = Array.isArray(data.priority_skills)
            ? data.priority_skills.filter(s => {
                const t = String(s || '').trim();
                return t.length > 0 && t !== '-';
            })
            : [];
        if (safeSkills.length === 0) {
            const emptyMsg = document.createElement('span');
            emptyMsg.className = 'text-secondary small';
            emptyMsg.textContent = 'No specific priority skills returned. Retry roadmap generation to refresh.';
            skillsContainer.appendChild(emptyMsg);
        } else {
            safeSkills.forEach(skill => {
                const badge = document.createElement('span');
                badge.className = 'roadmap-skill-chip';
                badge.textContent = String(skill);
                skillsContainer.appendChild(badge);
            });
        }

        populateList('rm-30-day', data.day_30_plan, 'bi-check2-circle');
        populateList('rm-60-day', data.day_60_plan, 'bi-check2-circle');
        populateList('rm-90-day', data.day_90_plan, 'bi-check2-circle');
        populateList('rm-projects', data.projects, 'bi-code-square', 'No project recommendations returned.');

        const safeCerts = Array.isArray(data.certifications) ? data.certifications.filter(Boolean) : [];
        const safeResources = Array.isArray(data.resources) ? data.resources.filter(Boolean) : [];
        populateList('rm-certs', [...safeCerts, ...safeResources], 'bi-bookmark-star', 'No certifications or resources returned.');

        if (readyState) readyState.classList.add('d-none');
        if (loadingOverlay) loadingOverlay.classList.add('d-none');
        if (roadmapDashboard) roadmapDashboard.classList.remove('d-none');
        restoreActionButtons();
    }

    function restoreActionButtons() {
        if (generateBtn) {
            generateBtn.disabled = false;
            const icon = document.createElement('i');
            icon.className = 'bi bi-stars';
            icon.setAttribute('aria-hidden', 'true');
            const label = document.createElement('span');
            label.textContent = hasValidDisplayedRoadmap ? 'Refresh AI Roadmap' : 'Retry Roadmap Generation';
            generateBtn.replaceChildren(icon, label);
        }
        if (regenBtn) {
            regenBtn.disabled = false;
            const icon = document.createElement('i');
            icon.className = 'bi bi-arrow-clockwise';
            icon.setAttribute('aria-hidden', 'true');
            const label = document.createElement('span');
            label.textContent = 'Refresh AI Roadmap';
            regenBtn.replaceChildren(icon, label);
        }
    }

    function formatAiErrorMessage(data, fallbackMsg) {
        const state = data && data.availability_state ? String(data.availability_state) : "";
        const rawMsg = (data && data.message) ? String(data.message) : fallbackMsg;
        const labels = {
            ai_not_configured: "AI not configured",
            auth_failure: "AI configuration error",
            rate_limit: "Rate limit reached",
            timeout: "AI request timed out",
            provider_unavailable: "AI provider unavailable",
            invalid_response: "Invalid AI response",
        };
        if (state && labels[state]) {
            return `${labels[state]}: ${rawMsg}`;
        }
        return rawMsg;
    }

    function showGenerationError(message) {
        const msg = message || 'Unable to generate roadmap right now. Please retry.';
        if (loadingOverlay) loadingOverlay.classList.add('d-none');

        // D2: Keep previously valid roadmap visible when regeneration fails.
        if (hasValidDisplayedRoadmap) {
            if (readyState) readyState.classList.add('d-none');
            if (roadmapDashboard) roadmapDashboard.classList.remove('d-none');
            setAlertContent(
                regenNotice,
                'ui-alert-warning',
                `Roadmap regeneration failed — your previous valid roadmap was retained. (${msg})`,
                'Retry Refresh'
            );
            if (regenNotice) regenNotice.focus();
            announce('Roadmap regeneration failed; previous valid roadmap retained.');
            restoreActionButtons();
            return;
        }

        if (roadmapDashboard) roadmapDashboard.classList.add('d-none');
        if (readyState) readyState.classList.remove('d-none');
        setAlertContent(roadmapErrorAlert, 'ui-alert-error', msg);
        if (roadmapErrorAlert) roadmapErrorAlert.focus();
        announce(`Roadmap generation failed: ${msg}`);
        restoreActionButtons();
    }

    async function generateRoadmap() {
        if (isGeneratingRoadmap) return;
        isGeneratingRoadmap = true;
        const activeBtn = hasValidDisplayedRoadmap ? regenBtn : generateBtn;
        if (activeBtn) {
            activeBtn.disabled = true;
            const spinner = document.createElement('span');
            spinner.className = 'spinner-border spinner-border-sm';
            spinner.setAttribute('aria-hidden', 'true');
            const label = document.createElement('span');
            label.textContent = 'Generating...';
            activeBtn.replaceChildren(spinner, label);
        }
        if (roadmapErrorAlert) roadmapErrorAlert.classList.add('d-none');
        if (regenNotice) regenNotice.classList.add('d-none');
        if (!hasValidDisplayedRoadmap) {
            if (readyState) readyState.classList.add('d-none');
            if (roadmapDashboard) roadmapDashboard.classList.add('d-none');
            if (loadingOverlay) loadingOverlay.classList.remove('d-none');
        }
        announce('Generating AI 90-day roadmap...');

        try {
            const csrfToken = document.querySelector('meta[name="csrf-token"]')?.getAttribute('content') || '';
            const res = await fetch('/api/roadmap/generate', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': csrfToken
                },
                body: JSON.stringify({})
            });
            const result = await window.parseJsonSafe(res);

            if (res.ok && result.status === 'success') {
                renderRoadmap(result);
                if (!result.is_fallback && !result.score_is_fallback) {
                    announce('AI 90-day roadmap updated.');
                }
            } else if (res.status === 403 && result.redirect) {
                window.location.href = result.redirect;
                return;
            } else {
                showGenerationError(formatAiErrorMessage(result, 'Failed to generate roadmap data. Please retry.'));
            }
        } catch (err) {
            showGenerationError((err && err.message) ? err.message : 'Network error generating roadmap. Please retry.');
        } finally {
            isGeneratingRoadmap = false;
        }
    }

    // Load cached roadmap immediately on page load with ZERO AI call.
    const cachedEl = document.getElementById('cached-roadmap-data');
    if (cachedEl) {
        try {
            const cachedPayload = JSON.parse(cachedEl.textContent);
            if (cachedPayload && cachedPayload.status === 'success' && cachedPayload.data) {
                renderRoadmap(cachedPayload);
            }
        } catch (_) {
            // Leave empty state visible if cached JSON cannot be parsed.
        }
    }

    if (generateBtn) generateBtn.addEventListener('click', () => generateRoadmap());
    if (regenBtn) regenBtn.addEventListener('click', () => generateRoadmap());

    function populateList(elementId, items, iconClass, emptyLabel = 'No recommendations returned.') {
        const ul = document.getElementById(elementId);
        if (!ul) return;
        const safeItems = Array.isArray(items)
            ? items.filter(item => {
                const t = String(item || '').trim();
                return t.length > 0 && t !== '-';
            })
            : [];
        ul.replaceChildren();
        if (safeItems.length === 0) {
            const li = document.createElement('li');
            li.className = 'text-secondary small';
            li.textContent = emptyLabel;
            ul.appendChild(li);
            return;
        }
        safeItems.forEach(item => {
            const li = document.createElement('li');
            li.className = 'mb-2 d-flex align-items-start gap-2';
            const icon = document.createElement('i');
            icon.className = `bi ${iconClass} roadmap-list-icon mt-1`;
            icon.setAttribute('aria-hidden', 'true');
            const span = document.createElement('span');
            span.textContent = String(item);
            li.append(icon, span);
            ul.appendChild(li);
        });
    }

    if (coachForm) {
        coachForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            if (!coachUnlockedState) return;
            const text = coachInput.value.trim();
            if (!text) return;

            appendMessage('user', text);
            coachInput.value = '';
            coachInput.disabled = true;
            sendBtn.disabled = true;

            const typingId = 'typing-' + Date.now();
            appendMessage('ai', '...', typingId);

            try {
                const res = await fetch('/api/roadmap/chat', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').getAttribute('content')
                    },
                    body: JSON.stringify({ message: text })
                });
                const data = await window.parseJsonSafe(res);

                const typingEl = document.getElementById(typingId);
                if (typingEl) typingEl.remove();

                if (res.ok && data.status === 'success') {
                    appendMessage('ai', data.reply);
                } else if (res.status === 403) {
                    appendMessage('ai', data.message || 'Generate a current roadmap first to use the AI Career Coach.');
                } else {
                    appendMessage('ai', formatAiErrorMessage(data, 'Unable to reach the Career Coach right now. Please try again.'));
                }
            } catch (_) {
                const typingEl = document.getElementById(typingId);
                if (typingEl) typingEl.remove();
                appendMessage('ai', 'Sorry, I lost connection. Please ask again.');
            } finally {
                if (coachUnlockedState) {
                    coachInput.disabled = false;
                    sendBtn.disabled = false;
                    coachInput.focus();
                }
            }
        });
    }

    function appendMessage(sender, text, id = '') {
        const div = document.createElement('div');
        div.className = `mb-3 p-3 rounded coach-msg ${sender === 'user' ? 'ms-auto coach-msg-user' : 'coach-msg-ai'}`;
        if (id) div.id = id;

        if (sender === 'user') {
            div.textContent = String(text);
        } else {
            const lines = String(text).split(/\r?\n/);
            lines.forEach((line, idx) => {
                div.appendChild(document.createTextNode(line));
                if (idx < lines.length - 1) {
                    div.appendChild(document.createElement('br'));
                }
            });
        }

        chatHistory.appendChild(div);
        chatHistory.scrollTop = chatHistory.scrollHeight;
    }
});