document.addEventListener("DOMContentLoaded", async () => {
    const filenameInput = document.getElementById('filename-data');
    const roleInput = document.getElementById('role-data');
    
    // Only run if we are in the loading state (inputs exist)
    if (filenameInput && roleInput) {
        const filename = filenameInput.value;
        const role = roleInput.value;
        const statusText = document.getElementById('polling-status');
        const loadingOverlay = document.getElementById('loading-overlay');
        const MAX_POLLS = 45;
        let pollTimer = null;

        function showRetryState(message, mode = 'upload') {
            if (pollTimer !== null) {
                clearTimeout(pollTimer);
                pollTimer = null;
            }
            statusText.textContent = message;
            statusText.classList.remove('text-secondary');
            statusText.classList.add('text-danger');
            if (loadingOverlay && !document.getElementById('dashboard-retry-btn')) {
                if (mode === 'upload') {
                    const uploadLink = document.createElement('a');
                    uploadLink.href = '/upload';
                    uploadLink.id = 'dashboard-retry-btn';
                    uploadLink.className = 'btn btn-ibm-blue rounded-pill px-4 mt-3';
                    uploadLink.textContent = 'Upload Resume to Retry';
                    loadingOverlay.appendChild(uploadLink);
                } else {
                    const retryBtn = document.createElement('button');
                    retryBtn.type = 'button';
                    retryBtn.id = 'dashboard-retry-btn';
                    retryBtn.className = 'btn btn-outline-light rounded-pill px-4 mt-3';
                    retryBtn.textContent = 'Retry Polling';
                    retryBtn.addEventListener('click', () => window.location.reload());
                    loadingOverlay.appendChild(retryBtn);
                }
            }
        }

        try {
            statusText.textContent = 'Starting analysis job...';
            const startRes = await fetch('/api/dashboard/start', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').getAttribute('content')
                },
                body: JSON.stringify({ filename, role })
            });
            const startData = await window.parseJsonSafe(startRes);
            
            if (!startRes.ok || startData.status !== 'success') {
                throw new Error(startData.message || 'Failed to start job');
            }
            
            const jobId = startData.job_id;
            let attempt = 0;

            async function pollOnce() {
                attempt += 1;
                if (attempt > MAX_POLLS) {
                    showRetryState('Analysis timed out while waiting for AI response. Please try again.', 'poll');
                    return;
                }
                try {
                    statusText.textContent = `Analyzing... (${attempt}/${MAX_POLLS})`;
                    const statusRes = await fetch(`/api/dashboard/status/${jobId}`);
                    if (statusRes.status === 429) {
                        const backoffDelay = Math.min(2000 * Math.pow(1.25, attempt), 8000);
                        pollTimer = setTimeout(pollOnce, backoffDelay);
                        return;
                    }
                    const statusData = await window.parseJsonSafe(statusRes);
                    if (!statusRes.ok) {
                        throw new Error(statusData.message || 'Failed to fetch status');
                    }

                    if (statusData.status === 'completed') {
                        statusText.textContent = 'Analysis complete! Reloading...';
                        window.location.reload();
                        return;
                    }
                    if (statusData.status === 'failed') {
                        showRetryState('Error: ' + (statusData.error || 'Analysis failed.'));
                        return;
                    }

                    const delay = Math.min(1500 * Math.pow(1.15, attempt), 5000);
                    pollTimer = setTimeout(pollOnce, delay);
                } catch (e) {
                    showRetryState('Error polling status: ' + e.message, 'poll');
                }
            }

            pollTimer = setTimeout(pollOnce, 1500);

            window.addEventListener('beforeunload', () => {
                if (pollTimer !== null) {
                    clearTimeout(pollTimer);
                    pollTimer = null;
                }
            });
            
        } catch (error) {
            showRetryState('Error: ' + error.message);
        }
    } else {
        // We are on the real dashboard view.
        // Initialize circular progress bars
        document.querySelectorAll('.circular-progress').forEach(el => {
            const score = parseInt(el.getAttribute('data-score') || 0, 10);
            const color = el.getAttribute('data-color') || '#EF4444';
            el.style.background = `conic-gradient(${color} ${score * 3.6}deg, #334155 0deg)`;
        });
    }
});