document.addEventListener("DOMContentLoaded", () => {
    const readyState = document.getElementById('roadmap-ready-state');
    const generateBtn = document.getElementById('generate-roadmap-btn');
    const loadingOverlay = document.getElementById('loading-overlay');
    const roadmapDashboard = document.getElementById('roadmap-dashboard');
    const roadmapErrorAlert = document.getElementById('roadmap-error-alert');
    const coachForm = document.getElementById('coach-form');
    const coachInput = document.getElementById('coach-input');
    const chatHistory = document.getElementById('coach-chat-history');
    const sendBtn = document.getElementById('coach-send-btn');

    let isGeneratingRoadmap = false;
    let coachUnlockedState = Boolean(coachInput && !coachInput.disabled);

    function clearResolvedPrereqFlashes(stages) {
        stages.forEach(stage => {
            document.querySelectorAll(`[data-flash-prereq="${stage}"]`).forEach(el => el.remove());
        });
        const container = document.getElementById('flash-container');
        if (container && container.children.length === 0) {
            container.remove();
        }
    }

    function syncReportNav(unlocked, lockReason) {
        const item = document.querySelector('[data-nav-stage="report"]');
        if (!item) return;
        item.replaceChildren();
        if (unlocked) {
            const a = document.createElement('a');
            a.className = 'nav-link';
            a.href = '/report';
            a.textContent = 'Report';
            item.appendChild(a);
        } else {
            const span = document.createElement('span');
            span.className = 'nav-link disabled';
            span.setAttribute('aria-disabled', 'true');
            if (lockReason) span.title = lockReason;
            const lockIcon = document.createElement('i');
            lockIcon.className = 'bi bi-lock small me-1';
            lockIcon.setAttribute('aria-hidden', 'true');
            span.appendChild(lockIcon);
            span.appendChild(document.createTextNode('Report'));
            item.appendChild(span);
        }
    }

    function renderRoadmap(result) {
        const data = result.data;
        const alertBox = document.getElementById('roadmap-quality-alert');
        const reportBtn = document.getElementById('view-report-btn');
        const reportNote = document.getElementById('report-locked-note');
        const coachSection = document.getElementById('coach-section');
        const coachNote = document.getElementById('coach-locked-note');

        const isFallback = Boolean(result.is_fallback || result.score_is_fallback);
        const reportUnlocked = Boolean(result.report_unlocked) && !isFallback;
        const coachUnlocked = Boolean(result.coach_unlocked !== undefined ? result.coach_unlocked : result.report_unlocked) && !isFallback;
        coachUnlockedState = coachUnlocked;

        if (reportBtn) {
            if (reportUnlocked) {
                reportBtn.href = '/report';
                reportBtn.removeAttribute('aria-disabled');
                reportBtn.classList.remove('d-none');
            } else {
                reportBtn.removeAttribute('href');
                reportBtn.setAttribute('aria-disabled', 'true');
                reportBtn.classList.add('d-none');
            }
        }
        if (reportNote) {
            if (reportUnlocked) {
                reportNote.classList.add('d-none');
            } else {
                reportNote.textContent = 'The roadmap used fallback defaults without an official readiness score. Retry generating your roadmap to unlock the final report.';
                reportNote.classList.remove('d-none');
            }
        }
        if (coachSection) {
            coachSection.classList.toggle('d-none', !coachUnlocked);
        }
        if (coachInput) coachInput.disabled = !coachUnlocked;
        if (sendBtn) sendBtn.disabled = !coachUnlocked;
        if (coachNote) {
            if (coachUnlocked) {
                coachNote.classList.add('d-none');
            } else {
                coachNote.textContent = 'The roadmap used fallback defaults without an official readiness score. Retry generating your roadmap to unlock the AI Career Coach.';
                coachNote.classList.remove('d-none');
            }
        }

        syncReportNav(reportUnlocked, 'Retry generating your roadmap to unlock the final report.');
        const roadmapNavItem = document.querySelector('[data-nav-stage="roadmap"] a');
        if (roadmapNavItem) {
            const existingIcon = roadmapNavItem.querySelector('i');
            const existingSr = roadmapNavItem.querySelector('.visually-hidden');
            if (reportUnlocked && !existingIcon) {
                const icon = document.createElement('i');
                icon.className = 'bi bi-check-circle-fill text-success small ms-1';
                icon.setAttribute('aria-hidden', 'true');
                const sr = document.createElement('span');
                sr.className = 'visually-hidden';
                sr.textContent = ' (Completed)';
                roadmapNavItem.appendChild(document.createTextNode(' '));
                roadmapNavItem.appendChild(icon);
                roadmapNavItem.appendChild(sr);
            } else if (!reportUnlocked && existingIcon) {
                existingIcon.remove();
                if (existingSr) existingSr.remove();
            }
        }

        if (reportUnlocked) {
            clearResolvedPrereqFlashes(['report', 'coach', 'roadmap']);
        }

        if (alertBox) {
            alertBox.replaceChildren();
            if (isFallback) {
                alertBox.className = 'alert alert-warning mb-4 d-flex flex-wrap justify-content-between align-items-center gap-2';
                alertBox.appendChild(document.createTextNode('Fallback Roadmap: AI output could not be fully parsed, so generic guidance is shown and AI readiness was not recorded.'));
                const retryBtn = document.createElement('button');
                retryBtn.type = 'button';
                retryBtn.id = 'roadmap-fallback-retry-btn';
                retryBtn.className = 'btn btn-sm btn-outline-dark rounded-pill px-3';
                retryBtn.textContent = 'Retry Roadmap';
                retryBtn.addEventListener('click', () => generateRoadmap());
                alertBox.appendChild(retryBtn);
            } else if (result.is_partial) {
                alertBox.className = 'alert alert-info mb-4';
                alertBox.textContent = 'Partial AI Roadmap: Some roadmap sections were backfilled with default recommendations.';
            } else {
                alertBox.classList.add('d-none');
            }
        }

        document.getElementById('rm-summary').textContent = data.summary || 'No summary available.';
        const readinessDisplay = isFallback ? 'N/A' : `${data.overall_readiness}%`;
        document.getElementById('rm-readiness').textContent = readinessDisplay;
        const detEl = document.getElementById('rm-deterministic');
        if (detEl) {
            detEl.textContent = (result.deterministic_aggregate_score !== null && result.deterministic_aggregate_score !== undefined)
                ? `${result.deterministic_aggregate_score}%`
                : 'Not yet assessed';
        }
        document.getElementById('rm-motivation').textContent = data.motivation ? `"${data.motivation}"` : '';

        // Populate Skills Badges safely via textContent (never invent skills when empty)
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
                badge.className = 'badge border border-warning text-warning p-2 fs-6';
                badge.textContent = String(skill);
                skillsContainer.appendChild(badge);
            });
        }

        populateList('rm-30-day', data.day_30_plan, 'bi-check2-circle text-danger');
        populateList('rm-60-day', data.day_60_plan, 'bi-check2-circle text-warning');
        populateList('rm-90-day', data.day_90_plan, 'bi-check2-circle text-success');
        populateList('rm-projects', data.projects, 'bi-code-square text-ibm-blue', 'No project recommendations returned.');

        const safeCerts = Array.isArray(data.certifications) ? data.certifications.filter(Boolean) : [];
        const safeResources = Array.isArray(data.resources) ? data.resources.filter(Boolean) : [];
        populateList('rm-certs', [...safeCerts, ...safeResources], 'bi-bookmark-star text-info', 'No certifications or resources returned.');

        if (readyState) readyState.classList.add('d-none');
        if (loadingOverlay) loadingOverlay.classList.add('d-none');
        if (roadmapDashboard) roadmapDashboard.classList.remove('d-none');
    }

    function showGenerationError(message) {
        if (loadingOverlay) loadingOverlay.classList.add('d-none');
        if (roadmapDashboard) roadmapDashboard.classList.add('d-none');
        if (readyState) readyState.classList.remove('d-none');
        if (roadmapErrorAlert) {
            roadmapErrorAlert.textContent = message || 'Unable to generate roadmap right now. Please retry.';
            roadmapErrorAlert.classList.remove('d-none');
        }
        if (generateBtn) {
            generateBtn.disabled = false;
            generateBtn.textContent = 'Retry Roadmap Generation';
        }
    }

    async function generateRoadmap() {
        if (isGeneratingRoadmap) return;
        isGeneratingRoadmap = true;
        if (generateBtn) {
            generateBtn.disabled = true;
            const spinner = document.createElement('span');
            spinner.className = 'spinner-border spinner-border-sm me-2';
            spinner.setAttribute('aria-hidden', 'true');
            generateBtn.replaceChildren(spinner, document.createTextNode('Generating...'));
        }
        if (roadmapErrorAlert) roadmapErrorAlert.classList.add('d-none');
        if (readyState) readyState.classList.add('d-none');
        if (roadmapDashboard) roadmapDashboard.classList.add('d-none');
        if (loadingOverlay) loadingOverlay.classList.remove('d-none');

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
            } else if (res.status === 403 && result.redirect) {
                window.location.href = result.redirect;
                return;
            } else {
                showGenerationError(result.message || 'Failed to generate roadmap data. Please retry.');
            }
        } catch (err) {
            console.error('Failed to load roadmap:', err);
            showGenerationError((err && err.message) ? err.message : 'Network error generating roadmap. Please retry.');
        } finally {
            isGeneratingRoadmap = false;
        }
    }

    // Load cached roadmap immediately on page load with ZERO AI call;
    // otherwise wait for the user's explicit click on Generate My Roadmap.
    const cachedEl = document.getElementById('cached-roadmap-data');
    if (cachedEl) {
        try {
            const cachedPayload = JSON.parse(cachedEl.textContent);
            if (cachedPayload && cachedPayload.status === 'success' && cachedPayload.data) {
                renderRoadmap(cachedPayload);
            }
        } catch (err) {
            console.error('Failed to parse cached roadmap JSON:', err);
        }
    }

    if (generateBtn) {
        generateBtn.addEventListener('click', () => generateRoadmap());
    }

    // Helper to render lists safely without innerHTML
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
            li.className = 'mb-3';
            const icon = document.createElement('i');
            icon.className = `bi ${iconClass} me-2 fs-5 align-middle`;
            li.appendChild(icon);
            li.appendChild(document.createTextNode(' ' + String(item)));
            ul.appendChild(li);
        });
    }

    // Career Coach Chat Logic (State 6 only)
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
                    appendMessage('ai', data.message || 'Unable to reach the Career Coach right now. Please try again.');
                }
            } catch (err) {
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
        div.className = `mb-3 p-3 rounded ${sender === 'user' ? 'ms-auto text-white' : ''}`;
        div.style.width = "85%";
        if (id) div.id = id;
        
        if (sender === 'user') {
            div.style.backgroundColor = '#0F62FE';
            div.style.color = '#FFFFFF';
            div.textContent = String(text);
        } else {
            div.style.backgroundColor = '#1E293B';
            div.style.borderLeft = '3px solid #0F62FE';
            div.style.color = '#E2E8F0';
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