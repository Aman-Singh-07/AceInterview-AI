document.addEventListener("DOMContentLoaded", async () => {
    const initialStateInput = document.getElementById('initial-state-data');
    const roleInput = document.getElementById('role-data');

    // Only run pipeline controls when we are NOT on the completed analysis dashboard
    if (initialStateInput && roleInput) {
        const initialState = initialStateInput.value || 'loading';
        const existingJobId = document.getElementById('existing-job-data')?.value || '';
        const stateHeading = document.getElementById('analysis-state-heading');
        const statusText = document.getElementById('polling-status');
        const loadingActive = document.getElementById('loading-active');
        const errorState = document.getElementById('analysis-error-state');
        const errorMessageBox = document.getElementById('analysis-error-message');
        const errorMessageText = document.getElementById('analysis-error-text');
        const expiredNote = document.getElementById('analysis-expired-note');
        const retryBtn = document.getElementById('retry-analysis-btn');
        const uploadDifferentBtn = document.getElementById('upload-different-btn');
        const MAX_POLLS = 45;
        let pollTimer = null;
        let isStartingJob = false;

        function stopPolling() {
            if (pollTimer !== null) {
                clearTimeout(pollTimer);
                pollTimer = null;
            }
        }

        function setHeading(text) {
            if (stateHeading) {
                stateHeading.textContent = text;
            }
        }

        function showLoadingView(message, shouldAnnounceRetry = false) {
            if (errorState) errorState.classList.add('d-none');
            if (loadingActive) loadingActive.classList.remove('d-none');
            setHeading('Analyzing your resume...');
            if (statusText) {
                statusText.textContent = message || 'Starting analysis job...';
                if (shouldAnnounceRetry) {
                    statusText.setAttribute('aria-live', 'polite');
                }
            }
        }

        function showFailureState(message, opts = {}) {
            stopPolling();
            const canRetry = Boolean(opts.canRetry);
            const resumeAvailable = Boolean(opts.resumeAvailable);
            const allowRetry = canRetry && resumeAvailable;

            if (loadingActive) loadingActive.classList.add('d-none');
            if (errorState) errorState.classList.remove('d-none');
            setHeading(allowRetry ? 'Resume Analysis Paused' : 'Resume Analysis Unavailable');

            const text = message || 'Analysis could not be completed. Please try again.';
            if (errorMessageText) {
                errorMessageText.textContent = text;
            } else if (errorMessageBox) {
                errorMessageBox.textContent = text;
            }

            if (expiredNote) {
                if (allowRetry) {
                    expiredNote.classList.add('d-none');
                } else {
                    expiredNote.textContent = resumeAvailable
                        ? 'This failure cannot be retried automatically. Please upload a different resume or verify the PDF file.'
                        : 'Your temporary resume has expired or is no longer available. Please upload your resume again to analyze.';
                    expiredNote.classList.remove('d-none');
                }
            }
            if (retryBtn) {
                retryBtn.disabled = false;
                retryBtn.textContent = 'Retry Analysis';
                retryBtn.classList.toggle('d-none', !allowRetry);
            }
            if (uploadDifferentBtn) {
                uploadDifferentBtn.classList.toggle('ui-btn-secondary', allowRetry);
                uploadDifferentBtn.classList.toggle('ui-btn-primary', !allowRetry);
            }
            if (errorMessageBox && typeof errorMessageBox.focus === 'function') {
                errorMessageBox.focus();
            }
        }

        function pollJob(jobId) {
            stopPolling();
            let attempt = 0;

            async function pollOnce() {
                attempt += 1;
                if (attempt > MAX_POLLS) {
                    showFailureState(
                        'Analysis timed out while waiting for the AI service. Please try again shortly.',
                        { canRetry: true, resumeAvailable: true }
                    );
                    return;
                }
                try {
                    if (statusText) statusText.textContent = `Analyzing... (${attempt}/${MAX_POLLS})`;
                    const statusRes = await fetch(`/api/dashboard/status/${jobId}`);
                    if (statusRes.status === 429) {
                        const backoffDelay = Math.min(2000 * Math.pow(1.25, attempt), 8000);
                        if (statusText) statusText.textContent = `Rate limit reached; checking shortly... (${attempt}/${MAX_POLLS})`;
                        pollTimer = setTimeout(pollOnce, backoffDelay);
                        return;
                    }
                    const statusData = await window.parseJsonSafe(statusRes);
                    if (!statusRes.ok) {
                        showFailureState(
                            statusData.message || 'Unable to check analysis status.',
                            { canRetry: false, resumeAvailable: false }
                        );
                        return;
                    }

                    if (statusData.status === 'completed') {
                        if (statusText) statusText.textContent = 'Analysis complete! Reloading...';
                        window.location.reload();
                        return;
                    }
                    if (statusData.status === 'failed') {
                        showFailureState(
                            statusData.error || 'Analysis failed. Please try again.',
                            {
                                canRetry: Boolean(statusData.retryable),
                                resumeAvailable: Boolean(statusData.resume_available),
                            }
                        );
                        return;
                    }

                    const delay = Math.min(1500 * Math.pow(1.15, attempt), 5000);
                    pollTimer = setTimeout(pollOnce, delay);
                } catch (e) {
                    showFailureState(
                        'Network error checking analysis status. Please try again.',
                        { canRetry: true, resumeAvailable: true }
                    );
                }
            }

            pollTimer = setTimeout(pollOnce, 1200);
        }

        async function startAnalysis(isRetry = false) {
            if (isStartingJob) return;
            isStartingJob = true;
            if (retryBtn) {
                retryBtn.disabled = true;
                retryBtn.textContent = 'Starting...';
            }
            showLoadingView(isRetry ? 'Retrying analysis...' : 'Starting analysis job...', Boolean(isRetry));

            try {
                const csrfMeta = document.querySelector('meta[name="csrf-token"]');
                const startRes = await fetch('/api/dashboard/start', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': csrfMeta ? (csrfMeta.getAttribute('content') || '') : ''
                    },
                    body: JSON.stringify({ retry: Boolean(isRetry) })
                });
                const startData = await window.parseJsonSafe(startRes);

                if (startData.status === 'failed') {
                    showFailureState(startData.error || 'Analysis failed.', {
                        canRetry: Boolean(startData.retryable),
                        resumeAvailable: Boolean(startData.resume_available),
                    });
                    return;
                }
                if (startRes.ok && startData.status === 'success') {
                    if (startData.already_completed) {
                        window.location.reload();
                        return;
                    }
                    pollJob(startData.job_id);
                    return;
                }
                if (startRes.status === 409) {
                    showFailureState(startData.message || 'Analysis is already starting. Please wait.', {
                        canRetry: Boolean(startData.retryable !== false),
                        resumeAvailable: Boolean(startData.resume_available !== false),
                    });
                    return;
                }
                showFailureState(startData.message || 'Failed to start analysis job.', {
                    canRetry: Boolean(startData.retryable),
                    resumeAvailable: Boolean(startData.resume_available),
                });
            } catch (error) {
                showFailureState('Network error starting analysis. Please try again.', {
                    canRetry: true,
                    resumeAvailable: true,
                });
            } finally {
                isStartingJob = false;
            }
        }

        if (retryBtn) {
            retryBtn.addEventListener('click', () => startAnalysis(true));
        }

        window.addEventListener('beforeunload', stopPolling);

        // Server-rendered failed state: do NOT silently restart on refresh or back navigation
        if (initialState === 'failed') {
            stopPolling();
        } else if (existingJobId) {
            showLoadingView('Resuming analysis check...');
            pollJob(existingJobId);
        } else {
            await startAnalysis(false);
        }
    } else {
        // Completed dashboard view: initialize circular progress rings and rubric bars
        const ALLOWED_SCORE_TONES = new Set(['strong', 'good', 'moderate', 'needs_work', 'unassessed']);
        document.querySelectorAll('.circular-progress').forEach(el => {
            const rawScore = el.getAttribute('data-score');
            const parsed = rawScore === null || rawScore.trim() === '' ? NaN : Number(rawScore);
            const hasValidScore = Number.isFinite(parsed);
            const clampedScore = hasValidScore ? Math.max(0, Math.min(100, parsed)) : 0;
            const rawTone = (el.getAttribute('data-tone') || '').trim();
            const tone = (hasValidScore && ALLOWED_SCORE_TONES.has(rawTone)) ? rawTone : 'unassessed';
            ALLOWED_SCORE_TONES.forEach(t => el.classList.remove(`score-tone-${t}`));
            el.classList.add(`score-tone-${tone}`);
            const angle = hasValidScore ? clampedScore * 3.6 : 0;
            el.style.background = `conic-gradient(var(--ring-color) 0deg ${angle}deg, var(--border-default) ${angle}deg 360deg)`;
        });
        document.querySelectorAll('.rubric-progress-bar').forEach(el => {
            const width = Math.max(0, Math.min(100, parseInt(el.getAttribute('data-width') || 0, 10)));
            if (el.hasAttribute('data-width')) {
                el.style.width = `${width}%`;
            }
        });

        initResumeFactReview();
    }

    function initResumeFactReview() {
        const dataEl = document.getElementById('resume-fact-review-data');
        const container = document.getElementById('fact-review-root');
        const statusEl = document.getElementById('fact-review-status');
        const stateBadge = document.getElementById('fact-review-state-badge');
        if (!container || !dataEl) return;

        let snapshot;
        try {
            snapshot = JSON.parse(dataEl.textContent || '{}');
        } catch (err) {
            return;
        }
        if (!snapshot || typeof snapshot !== 'object' || !snapshot.sections) return;

        const SKILL_BUCKETS = new Set(Array.isArray(snapshot.skill_buckets) ? snapshot.skill_buckets : []);
        const SECTION_ORDER = [
            'education',
            'programming_languages',
            'frameworks',
            'databases',
            'cloud_devops_tools',
            'other_tools',
            'projects',
            'professional_experience',
            'internships',
            'certifications',
            'achievements',
            'competitive_programming',
            'leadership',
        ];
        const SECTION_LABELS = snapshot.section_labels || {};

        let isEditingMode = !snapshot.confirmed;
        let openFormKey = null; // "edit:<fact_id>" or "add:<section>"
        let isBusy = false;
        let emptyDisclosureOpen = false;
        let pendingFocus = null; // { kind: 'first-input' | 'trigger' | 'status' | 'edit-btn', key?: string }
        const draftValues = new Map(); // Preserve unsaved input values on validation/network errors

        function getCsrf() {
            const meta = document.querySelector('meta[name="csrf-token"]');
            return meta ? (meta.getAttribute('content') || '') : '';
        }

        function setStatus(message, variant = 'neutral') {
            if (!statusEl) return;
            const allowed = new Set(['neutral', 'success', 'warning', 'error']);
            const safeVariant = allowed.has(variant) ? variant : 'neutral';
            const iconMap = {
                neutral: 'bi-info-circle',
                success: 'bi-check-circle-fill',
                warning: 'bi-exclamation-triangle',
                error: 'bi-exclamation-octagon',
            };
            statusEl.className = `ui-alert ui-alert-${safeVariant} mb-3`;
            statusEl.setAttribute('role', safeVariant === 'error' ? 'alert' : 'status');
            statusEl.setAttribute('aria-live', safeVariant === 'error' ? 'assertive' : 'polite');
            statusEl.replaceChildren();
            const icon = document.createElement('i');
            icon.className = `bi ${iconMap[safeVariant]} ui-alert-icon`;
            icon.setAttribute('aria-hidden', 'true');
            const body = document.createElement('p');
            body.className = 'ui-alert-body';
            body.textContent = String(message || '');
            statusEl.appendChild(icon);
            statusEl.appendChild(body);
        }

        function updateHeaderBadge() {
            if (!stateBadge) return;
            if (snapshot.confirmed) {
                stateBadge.className = 'dash-tag dash-tag-demo';
                stateBadge.textContent = 'Reviewed & Confirmed';
            } else if (snapshot.has_corrections) {
                stateBadge.className = 'dash-tag dash-tag-listed';
                stateBadge.textContent = 'Edits Saved';
            } else {
                stateBadge.className = 'dash-tag';
                stateBadge.textContent = 'Pending Review';
            }
        }

        function formatValue(section, val) {
            if (!val || typeof val !== 'object') return '';
            if (section === 'education') {
                const parts = [val.degree || ''];
                if (val.field) parts.push(`in ${val.field}`);
                if (val.graduation_year) parts.push(`(${val.graduation_year})`);
                if (val.gpa_or_score) parts.push(`Score: ${val.gpa_or_score}`);
                if (val.status && val.status !== 'unknown') parts.push(`[${val.status}]`);
                return parts.filter(Boolean).join(' ');
            }
            if (SKILL_BUCKETS.has(section)) {
                return String(val.name || '');
            }
            if (section === 'projects') {
                const techs = Array.isArray(val.technologies) && val.technologies.length ? ` [${val.technologies.join(', ')}]` : '';
                const summary = val.summary ? ` — ${val.summary}` : '';
                return `${val.title || ''}${techs}${summary}`;
            }
            if (section === 'professional_experience' || section === 'internships') {
                const org = val.organization ? ` at ${val.organization}` : '';
                const dur = val.duration_hint ? ` (${val.duration_hint})` : '';
                const techs = Array.isArray(val.technologies) && val.technologies.length ? ` [${val.technologies.join(', ')}]` : '';
                const summary = val.summary ? ` — ${val.summary}` : '';
                return `${val.title || ''}${org}${dur}${techs}${summary}`;
            }
            return String(val.description || '');
        }

        function makeBadge(text, cls, iconCls = '') {
            const span = document.createElement('span');
            span.className = cls;
            if (iconCls) {
                const ic = document.createElement('i');
                ic.className = `bi ${iconCls}`;
                ic.setAttribute('aria-hidden', 'true');
                span.appendChild(ic);
            }
            const lbl = document.createElement('span');
            lbl.textContent = text;
            span.appendChild(lbl);
            return span;
        }

        function getFieldSpecs(section) {
            if (section === 'education') {
                return [
                    { name: 'degree', label: 'Degree', type: 'text', required: true, maxLen: 120 },
                    { name: 'field', label: 'Field of study', type: 'text', required: false, maxLen: 120 },
                    { name: 'status', label: 'Status', type: 'select', options: ['unknown', 'current', 'completed'] },
                    { name: 'graduation_year', label: 'Graduation year', type: 'number', required: false, min: 1950, max: 2040 },
                    { name: 'gpa_or_score', label: 'GPA / Score', type: 'text', required: false, maxLen: 40 },
                ];
            }
            if (SKILL_BUCKETS.has(section)) {
                return [{ name: 'name', label: 'Skill or technology name', type: 'text', required: true, maxLen: 80 }];
            }
            if (section === 'projects') {
                return [
                    { name: 'title', label: 'Project title', type: 'text', required: true, maxLen: 140 },
                    { name: 'technologies', label: 'Technologies (comma-separated)', type: 'csv', required: false, maxLen: 400 },
                    { name: 'summary', label: 'Short summary', type: 'textarea', required: false, maxLen: 300 },
                ];
            }
            if (section === 'professional_experience' || section === 'internships') {
                return [
                    { name: 'title', label: 'Role title', type: 'text', required: true, maxLen: 140 },
                    { name: 'organization', label: 'Organization', type: 'text', required: false, maxLen: 140 },
                    { name: 'duration_hint', label: 'Duration', type: 'text', required: false, maxLen: 80 },
                    { name: 'technologies', label: 'Technologies (comma-separated)', type: 'csv', required: false, maxLen: 400 },
                    { name: 'summary', label: 'Short summary', type: 'textarea', required: false, maxLen: 300 },
                ];
            }
            return [{ name: 'description', label: 'Description', type: 'textarea', required: true, maxLen: 240 }];
        }

        function applyPendingFocus() {
            if (!pendingFocus) return;
            const target = pendingFocus;
            pendingFocus = null;
            if (target.kind === 'first-input') {
                const firstInput = container.querySelector('.fact-edit-form input, .fact-edit-form select, .fact-edit-form textarea');
                if (firstInput) firstInput.focus();
            } else if (target.kind === 'trigger' && target.key) {
                let btn = null;
                if (target.key.startsWith('add:')) {
                    const sec = target.key.slice(4);
                    btn = container.querySelector(`[data-add-section="${sec}"]`);
                } else if (target.key.startsWith('edit:')) {
                    const fid = target.key.slice(5);
                    btn = container.querySelector(`[data-edit-fact="${fid}"]`);
                }
                if (btn) btn.focus();
            } else if (target.kind === 'edit-btn') {
                const editBtn = document.getElementById('fact-review-edit-btn');
                if (editBtn) editBtn.focus();
                else if (statusEl) statusEl.focus();
            } else if (target.kind === 'status' && statusEl && !statusEl.classList.contains('d-none')) {
                statusEl.focus();
            }
        }

        async function sendReviewRequest(payload, nextEditingMode, focusOnSuccess = 'status') {
            if (isBusy) return;
            isBusy = true;
            try {
                const res = await fetch('/api/dashboard/facts/review', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': getCsrf(),
                    },
                    body: JSON.stringify(payload),
                });
                const body = await window.parseJsonSafe(res);
                if (!res.ok || body.status !== 'success') {
                    // Retain open form and user input on validation/server error
                    setStatus(body.message || 'Could not save review update. Please check your inputs.', 'error');
                    if (statusEl) statusEl.focus();
                    return;
                }
                snapshot = body.fact_review;
                if (openFormKey) draftValues.delete(openFormKey);
                openFormKey = null;
                if (typeof nextEditingMode === 'boolean') {
                    isEditingMode = nextEditingMode;
                }
                if (body.workflow && typeof window.syncNavbarWorkflow === 'function') {
                    window.syncNavbarWorkflow(body.workflow);
                }
                updateHeaderBadge();
                setStatus(body.message || 'Saved.', 'success');
                pendingFocus = { kind: focusOnSuccess };
                render();
            } catch (err) {
                setStatus('Network error saving corrections. Please try again.', 'error');
                if (statusEl) statusEl.focus();
            } finally {
                isBusy = false;
            }
        }

        function buildInlineForm(section, op, factId, initialValue) {
            const formKey = op === 'add' ? `add:${section}` : `edit:${factId}`;
            const form = document.createElement('form');
            form.className = 'fact-edit-form';
            const specs = getFieldSpecs(section);
            const inputs = {};
            const savedDraft = draftValues.get(formKey) || null;

            const row = document.createElement('div');
            row.className = 'row g-2';

            specs.forEach(spec => {
                const col = document.createElement('div');
                col.className = spec.type === 'textarea' ? 'col-12' : 'col-sm-6';
                const id = `fact-${section}-${factId || 'new'}-${spec.name}`.replace(/[^A-Za-z0-9_-]/g, '-');
                const label = document.createElement('label');
                label.className = 'form-label';
                label.setAttribute('for', id);
                label.textContent = spec.label + (spec.required ? ' *' : '');
                col.appendChild(label);

                let input;
                const fallbackRaw = initialValue && initialValue[spec.name] !== undefined && initialValue[spec.name] !== null
                    ? initialValue[spec.name]
                    : '';
                const rawVal = savedDraft && Object.prototype.hasOwnProperty.call(savedDraft, spec.name)
                    ? savedDraft[spec.name]
                    : fallbackRaw;

                if (spec.type === 'select') {
                    input = document.createElement('select');
                    input.className = 'form-select form-select-sm';
                    spec.options.forEach(optVal => {
                        const opt = document.createElement('option');
                        opt.value = optVal;
                        opt.textContent = optVal.charAt(0).toUpperCase() + optVal.slice(1);
                        if (String(rawVal || 'unknown') === optVal) opt.selected = true;
                        input.appendChild(opt);
                    });
                } else if (spec.type === 'textarea') {
                    input = document.createElement('textarea');
                    input.className = 'form-control form-control-sm';
                    input.rows = 2;
                    input.maxLength = spec.maxLen;
                    input.value = String(rawVal);
                } else {
                    input = document.createElement('input');
                    input.type = spec.type === 'number' ? 'number' : 'text';
                    input.className = 'form-control form-control-sm';
                    if (spec.type === 'number') {
                        input.min = String(spec.min);
                        input.max = String(spec.max);
                        input.value = rawVal === '' ? '' : String(rawVal);
                    } else if (spec.type === 'csv') {
                        input.maxLength = spec.maxLen;
                        input.value = Array.isArray(rawVal) ? rawVal.join(', ') : String(rawVal);
                    } else {
                        input.maxLength = spec.maxLen;
                        input.value = String(rawVal);
                    }
                }
                input.id = id;
                if (spec.required) input.required = true;
                input.addEventListener('input', () => {
                    const snap = draftValues.get(formKey) || {};
                    snap[spec.name] = input.value;
                    draftValues.set(formKey, snap);
                });
                input.addEventListener('change', () => {
                    const snap = draftValues.get(formKey) || {};
                    snap[spec.name] = input.value;
                    draftValues.set(formKey, snap);
                });
                col.appendChild(input);
                row.appendChild(col);
                inputs[spec.name] = { input, spec };
            });

            form.appendChild(row);
            const actions = document.createElement('div');
            actions.className = 'd-flex flex-wrap gap-2 mt-3';

            const saveBtn = document.createElement('button');
            saveBtn.type = 'submit';
            saveBtn.className = 'ui-btn ui-btn-primary ui-btn-sm';
            saveBtn.textContent = op === 'add' ? 'Add entry' : 'Save correction';

            const cancelBtn = document.createElement('button');
            cancelBtn.type = 'button';
            cancelBtn.className = 'ui-btn ui-btn-secondary ui-btn-sm';
            cancelBtn.textContent = 'Cancel';
            cancelBtn.addEventListener('click', () => {
                draftValues.delete(formKey);
                openFormKey = null;
                pendingFocus = { kind: 'trigger', key: formKey };
                render();
            });

            actions.appendChild(saveBtn);
            actions.appendChild(cancelBtn);
            form.appendChild(actions);

            form.addEventListener('submit', async (e) => {
                e.preventDefault();
                const value = {};
                const rawDraft = {};
                Object.keys(inputs).forEach(k => {
                    const { input, spec } = inputs[k];
                    rawDraft[k] = input.value;
                    const raw = input.value.trim();
                    if (spec.type === 'number') {
                        value[k] = raw === '' ? null : parseInt(raw, 10);
                    } else if (spec.type === 'csv') {
                        value[k] = raw ? raw.split(',').map(s => s.trim()).filter(Boolean) : [];
                    } else if (k === 'gpa_or_score') {
                        value[k] = raw === '' ? null : raw;
                    } else {
                        value[k] = raw;
                    }
                });
                draftValues.set(formKey, rawDraft);
                const editObj = { section, op, value };
                if (op === 'edit') editObj.fact_id = factId;
                await sendReviewRequest({ action: 'save', edits: [editObj] }, true, 'status');
            });

            return form;
        }

        function buildSectionCard(sec, items) {
            const secCard = document.createElement('div');
            secCard.className = 'fact-section-card';
            secCard.setAttribute('data-review-section', sec);

            const secHeader = document.createElement('div');
            secHeader.className = 'fact-section-header';
            const heading = document.createElement('h3');
            heading.className = 'fact-section-title';
            heading.textContent = SECTION_LABELS[sec] || sec;

            const addBtn = document.createElement('button');
            addBtn.type = 'button';
            addBtn.className = 'ui-btn ui-btn-secondary ui-btn-sm';
            addBtn.textContent = '+ Add';
            addBtn.setAttribute('data-add-section', sec);
            addBtn.addEventListener('click', () => {
                if (items.length === 0) emptyDisclosureOpen = true;
                openFormKey = `add:${sec}`;
                pendingFocus = { kind: 'first-input' };
                render();
            });
            secHeader.appendChild(heading);
            secHeader.appendChild(addBtn);
            secCard.appendChild(secHeader);

            if (items.length === 0) {
                const empty = document.createElement('p');
                empty.className = 'dash-score-note mb-0';
                empty.textContent = 'No entries recorded for this section.';
                secCard.appendChild(empty);
            } else {
                const list = document.createElement('div');
                list.className = 'd-flex flex-column gap-2';
                items.forEach(item => {
                    const row = document.createElement('div');
                    row.className = 'fact-review-row';
                    row.setAttribute('data-fact-id', item.fact_id);

                    const top = document.createElement('div');
                    top.className = 'fact-review-row-main';

                    const textWrap = document.createElement('div');
                    textWrap.className = 'fact-review-text';
                    const mainText = document.createElement('div');
                    mainText.className = item.is_removed ? 'fact-item-removed' : 'fact-item-value';
                    mainText.textContent = item.is_removed
                        ? formatValue(sec, item.original)
                        : formatValue(sec, item.current);
                    textWrap.appendChild(mainText);

                    const badges = document.createElement('div');
                    badges.className = 'fact-badges';
                    if (item.provenance === 'user_corrected') {
                        badges.appendChild(makeBadge(
                            item.is_added ? 'Edited by you (added)' : (item.is_removed ? 'Edited by you (excluded)' : 'Edited by you'),
                            'dash-tag dash-tag-listed',
                            'bi-pencil'
                        ));
                    } else {
                        badges.appendChild(makeBadge(
                            'Extracted from resume',
                            'ui-evidence ui-evidence-candidate ui-evidence-compact',
                            'bi-person-check'
                        ));
                    }
                    badges.appendChild(makeBadge(
                        'Not independently verified',
                        'ui-evidence ui-evidence-unassessed ui-evidence-compact',
                        'bi-dash-circle'
                    ));
                    if (item.source_ref && item.provenance === 'resume_extracted') {
                        badges.appendChild(makeBadge(item.source_ref, 'evidence-ref-pill'));
                    }
                    textWrap.appendChild(badges);

                    if (item.is_edited && !item.is_added && item.original) {
                        const orig = document.createElement('p');
                        orig.className = 'dash-score-note mt-1';
                        orig.textContent = `Original extracted value: ${formatValue(sec, item.original)}`;
                        textWrap.appendChild(orig);
                    }

                    const btns = document.createElement('div');
                    btns.className = 'fact-row-actions';
                    if (!item.is_removed) {
                        const editBtn = document.createElement('button');
                        editBtn.type = 'button';
                        editBtn.className = 'ui-btn ui-btn-secondary ui-btn-sm';
                        editBtn.textContent = 'Edit';
                        editBtn.setAttribute('data-edit-fact', item.fact_id);
                        editBtn.addEventListener('click', () => {
                            openFormKey = `edit:${item.fact_id}`;
                            pendingFocus = { kind: 'first-input' };
                            render();
                        });
                        btns.appendChild(editBtn);

                        const remBtn = document.createElement('button');
                        remBtn.type = 'button';
                        remBtn.className = 'ui-btn ui-btn-danger-outline ui-btn-sm';
                        remBtn.textContent = 'Remove';
                        remBtn.addEventListener('click', () => {
                            sendReviewRequest({ action: 'save', edits: [{ section: sec, op: 'remove', fact_id: item.fact_id }] }, true, 'status');
                        });
                        btns.appendChild(remBtn);
                    }
                    if (item.is_edited && !item.is_added) {
                        const revertBtn = document.createElement('button');
                        revertBtn.type = 'button';
                        revertBtn.className = 'ui-btn ui-btn-secondary ui-btn-sm';
                        revertBtn.textContent = item.is_removed ? 'Restore' : 'Revert';
                        revertBtn.addEventListener('click', () => {
                            sendReviewRequest({ action: 'clear_item', fact_id: item.fact_id }, true, 'status');
                        });
                        btns.appendChild(revertBtn);
                    }

                    top.appendChild(textWrap);
                    top.appendChild(btns);
                    row.appendChild(top);

                    if (openFormKey === `edit:${item.fact_id}`) {
                        row.appendChild(buildInlineForm(sec, 'edit', item.fact_id, item.current || item.original));
                    }
                    list.appendChild(row);
                });
                secCard.appendChild(list);
            }

            if (openFormKey === `add:${sec}`) {
                secCard.appendChild(buildInlineForm(sec, 'add', null, {}));
            }
            return secCard;
        }

        function renderConfirmedSummary() {
            const counts = snapshot.counts || {};
            const box = document.createElement('div');
            box.className = 'fact-section-card';

            const summary = document.createElement('p');
            summary.className = 'dash-summary-text mb-3';
            summary.textContent = `Reviewed facts active for downstream preparation: ${counts.total_active || 0} active (${counts.extracted || 0} extracted from resume, ${counts.edited || 0} edited, ${counts.added || 0} added, ${counts.removed || 0} excluded).`;
            box.appendChild(summary);

            const actions = document.createElement('div');
            actions.className = 'd-flex flex-wrap gap-2';

            const editBtn = document.createElement('button');
            editBtn.type = 'button';
            editBtn.id = 'fact-review-edit-btn';
            editBtn.className = 'ui-btn ui-btn-secondary ui-btn-sm';
            editBtn.textContent = 'Return to review & edit';
            editBtn.addEventListener('click', () => {
                isEditingMode = true;
                render();
                const firstCtrl = container.querySelector('button[data-edit-fact], button[data-add-section], summary');
                if (firstCtrl) firstCtrl.focus();
            });
            actions.appendChild(editBtn);

            const intLink = document.createElement('a');
            intLink.href = '/interview';
            intLink.className = 'ui-btn ui-btn-primary ui-btn-sm';
            intLink.textContent = 'Continue to Mock Interview';
            actions.appendChild(intLink);

            const codeLink = document.createElement('a');
            codeLink.href = '/coding';
            codeLink.className = 'ui-btn ui-btn-secondary ui-btn-sm';
            codeLink.textContent = 'Open Coding Practice';
            actions.appendChild(codeLink);

            box.appendChild(actions);
            container.appendChild(box);
            applyPendingFocus();
        }

        function render() {
            container.replaceChildren();
            updateHeaderBadge();

            if (!isEditingMode && snapshot.confirmed) {
                renderConfirmedSummary();
                return;
            }

            const counts = snapshot.counts || {};
            const metaLine = document.createElement('p');
            metaLine.className = 'dash-score-note mb-3';
            metaLine.style.maxWidth = 'none';
            metaLine.textContent = `Active facts: ${counts.total_active || 0} (${counts.extracted || 0} extracted, ${counts.edited || 0} edited, ${counts.added || 0} added, ${counts.removed || 0} excluded).`;
            container.appendChild(metaLine);

            const nonEmptySections = [];
            const emptySections = [];
            SECTION_ORDER.forEach(sec => {
                const items = Array.isArray(snapshot.sections[sec]) ? snapshot.sections[sec] : [];
                const isActiveForm = openFormKey === `add:${sec}` || (openFormKey && openFormKey.startsWith('edit:') && items.some(it => `edit:${it.fact_id}` === openFormKey));
                if (items.length > 0 || isActiveForm) {
                    nonEmptySections.push({ sec, items });
                } else {
                    emptySections.push({ sec, items });
                }
            });

            if (nonEmptySections.length > 0) {
                const list = document.createElement('div');
                list.className = 'fact-section-list';
                nonEmptySections.forEach(({ sec, items }) => {
                    list.appendChild(buildSectionCard(sec, items));
                });
                container.appendChild(list);
            }

            if (emptySections.length > 0) {
                const details = document.createElement('details');
                details.className = 'ui-disclosure fact-empty-sections';
                details.id = 'fact-empty-sections-disclosure';
                if (emptyDisclosureOpen || nonEmptySections.length === 0) {
                    details.open = true;
                }
                details.addEventListener('toggle', () => {
                    emptyDisclosureOpen = details.open;
                });

                const summary = document.createElement('summary');
                summary.className = 'ui-disclosure-summary';
                summary.textContent = `Add entries to other sections (${emptySections.length} empty)`;
                details.appendChild(summary);

                const body = document.createElement('div');
                body.className = 'ui-disclosure-body fact-section-list';
                emptySections.forEach(({ sec, items }) => {
                    body.appendChild(buildSectionCard(sec, items));
                });
                details.appendChild(body);
                container.appendChild(details);
            }

            if (Array.isArray(snapshot.ai_inferred) && snapshot.ai_inferred.length > 0) {
                const aiBox = document.createElement('div');
                aiBox.className = 'fact-section-card mt-3';
                const aiHeading = document.createElement('h3');
                aiHeading.className = 'fact-section-title d-flex flex-wrap align-items-center gap-2 mb-2';
                aiHeading.appendChild(document.createTextNode('System-Generated Observations'));
                aiHeading.appendChild(makeBadge('AI assessment', 'ui-evidence ui-evidence-ai ui-evidence-compact', 'bi-stars'));
                aiBox.appendChild(aiHeading);
                const aiNote = document.createElement('p');
                aiNote.className = 'dash-score-note mb-2';
                aiNote.style.maxWidth = 'none';
                aiNote.textContent = 'These items are system assessments derived from analysis — not source resume facts.';
                aiBox.appendChild(aiNote);
                snapshot.ai_inferred.forEach(group => {
                    const p = document.createElement('p');
                    p.className = 'dash-cat-explanation mb-1';
                    const strong = document.createElement('strong');
                    strong.textContent = `${group.label}: `;
                    p.appendChild(strong);
                    p.appendChild(document.createTextNode((group.values || []).join(', ')));
                    aiBox.appendChild(p);
                });
                container.appendChild(aiBox);
            }

            const footer = document.createElement('div');
            footer.className = 'fact-footer';

            const leftBtns = document.createElement('div');
            leftBtns.className = 'd-flex flex-wrap gap-2';

            const confirmBtn = document.createElement('button');
            confirmBtn.type = 'button';
            confirmBtn.id = 'fact-review-confirm-btn';
            confirmBtn.className = 'ui-btn ui-btn-primary';
            confirmBtn.textContent = 'Confirm & continue with reviewed facts';
            confirmBtn.addEventListener('click', () => {
                sendReviewRequest({ action: 'confirm', edits: [] }, false, 'edit-btn');
            });
            leftBtns.appendChild(confirmBtn);

            if (snapshot.has_corrections) {
                const resetBtn = document.createElement('button');
                resetBtn.type = 'button';
                resetBtn.id = 'fact-review-reset-btn';
                resetBtn.className = 'ui-btn ui-btn-danger-outline';
                resetBtn.textContent = 'Reset all edits';
                resetBtn.addEventListener('click', () => {
                    draftValues.clear();
                    openFormKey = null;
                    sendReviewRequest({ action: 'clear_all' }, true, 'status');
                });
                leftBtns.appendChild(resetBtn);
            }

            const rightNote = document.createElement('span');
            rightNote.className = 'dash-subtle small';
            rightNote.textContent = 'Stored in this temporary session only.';

            footer.appendChild(leftBtns);
            footer.appendChild(rightNote);
            container.appendChild(footer);

            applyPendingFocus();
        }

        render();
    }
});
