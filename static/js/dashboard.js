document.addEventListener("DOMContentLoaded", async () => {
    const initialStateInput = document.getElementById('initial-state-data');
    const roleInput = document.getElementById('role-data');

    // Only run pipeline controls when we are NOT on the completed analysis dashboard
    if (initialStateInput && roleInput) {
        const initialState = initialStateInput.value || 'loading';
        const existingJobId = document.getElementById('existing-job-data')?.value || '';
        const statusText = document.getElementById('polling-status');
        const loadingActive = document.getElementById('loading-active');
        const errorState = document.getElementById('analysis-error-state');
        const errorTitle = document.getElementById('analysis-error-title');
        const errorMessage = document.getElementById('analysis-error-message');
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

        function showLoadingView(message) {
            if (errorState) errorState.classList.add('d-none');
            if (loadingActive) loadingActive.classList.remove('d-none');
            if (statusText) {
                statusText.textContent = message || 'Starting analysis job...';
                statusText.classList.remove('text-danger');
                statusText.classList.add('text-secondary');
            }
        }

        function showFailureState(message, opts = {}) {
            stopPolling();
            const canRetry = Boolean(opts.canRetry);
            const resumeAvailable = Boolean(opts.resumeAvailable);
            const allowRetry = canRetry && resumeAvailable;

            if (loadingActive) loadingActive.classList.add('d-none');
            if (errorState) errorState.classList.remove('d-none');
            if (errorTitle) {
                errorTitle.textContent = allowRetry ? 'Resume Analysis Paused' : 'Resume Analysis Unavailable';
            }
            if (errorMessage) {
                errorMessage.textContent = message || 'Analysis could not be completed. Please try again.';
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
                uploadDifferentBtn.classList.toggle('btn-outline-light', allowRetry);
                uploadDifferentBtn.classList.toggle('btn-ibm-blue', !allowRetry);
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
            showLoadingView(isRetry ? 'Retrying analysis...' : 'Starting analysis job...');

            try {
                const startRes = await fetch('/api/dashboard/start', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').getAttribute('content')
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

        // Server-rendered failed state: do NOT silently restart on refresh or back navigation!
        if (initialState === 'failed') {
            stopPolling();
        } else if (existingJobId) {
            showLoadingView('Resuming analysis check...');
            pollJob(existingJobId);
        } else {
            await startAnalysis(false);
        }
    } else {
        // Completed dashboard view: initialize circular progress bars and rubric bars
        document.querySelectorAll('.circular-progress').forEach(el => {
            const score = parseInt(el.getAttribute('data-score') || 0, 10);
            const color = el.getAttribute('data-color') || '#EF4444';
            el.style.background = `conic-gradient(${color} ${score * 3.6}deg, #334155 0deg)`;
        });
        document.querySelectorAll('.rubric-progress-bar').forEach(el => {
            const width = Math.max(0, Math.min(100, parseInt(el.getAttribute('data-width') || 0, 10)));
            el.style.width = `${width}%`;
        });
    }
});