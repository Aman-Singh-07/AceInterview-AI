document.addEventListener("DOMContentLoaded", async () => {
    const filenameInput = document.getElementById('filename-data');
    const roleInput = document.getElementById('role-data');
    
    // Only run if we are in the loading state (inputs exist)
    if (filenameInput && roleInput) {
        const filename = filenameInput.value;
        const role = roleInput.value;
        const statusText = document.getElementById('polling-status');
        
        try {
            statusText.textContent = 'Starting analysis job...';
            // Start Job
            const startRes = await fetch('/api/dashboard/start', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').getAttribute('content')
                },
                body: JSON.stringify({ filename, role })
            });
            const startData = await startRes.json();
            
            if (startData.status !== 'success') {
                throw new Error(startData.message || 'Failed to start job');
            }
            
            const jobId = startData.job_id;
            let pollingInterval;
            
            // Poll Job Status
            pollingInterval = setInterval(async () => {
                try {
                    statusText.textContent = 'Analyzing...';
                    const statusRes = await fetch(`/api/dashboard/status/${jobId}`);
                    const statusData = await statusRes.json();
                    
                    if (statusData.status === 'completed') {
                        clearInterval(pollingInterval);
                        statusText.textContent = 'Analysis complete! Reloading...';
                        window.location.reload(); // Reload to render Jinja template with cached data
                    } else if (statusData.status === 'failed') {
                        clearInterval(pollingInterval);
                        statusText.textContent = 'Error: ' + (statusData.error || 'Unknown error occurred.');
                        statusText.classList.replace('text-secondary', 'text-danger');
                    }
                } catch (e) {
                    clearInterval(pollingInterval);
                    statusText.textContent = 'Error polling status: ' + e.message;
                    statusText.classList.replace('text-secondary', 'text-danger');
                }
            }, 2000); // poll every 2 seconds
            
        } catch (error) {
            statusText.textContent = 'Error: ' + error.message;
            statusText.classList.replace('text-secondary', 'text-danger');
        }
    } else {
        // We are on the real dashboard view.
        // Initialize circular progress bars
        document.querySelectorAll('.circular-progress').forEach(el => {
            const score = parseInt(el.getAttribute('data-score') || 0);
            const color = el.getAttribute('data-color') || '#EF4444';
            el.style.background = `conic-gradient(${color} ${score * 3.6}deg, #334155 0deg)`;
        });
    }
});