document.addEventListener("DOMContentLoaded", async () => {
    
    // Fetch Roadmap Data on page load via CSRF-protected POST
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
            const data = result.data;
            const alertBox = document.getElementById('roadmap-quality-alert');
            if (alertBox) {
                if (result.is_fallback || result.score_is_fallback) {
                    alertBox.className = 'alert alert-warning mb-4';
                    alertBox.textContent = 'Fallback Roadmap: AI output could not be fully parsed, so generic guidance is shown and AI readiness was not recorded.';
                } else if (result.is_partial) {
                    alertBox.className = 'alert alert-info mb-4';
                    alertBox.textContent = 'Partial AI Roadmap: Some roadmap sections were backfilled with default recommendations.';
                } else {
                    alertBox.classList.add('d-none');
                }
            }
            
            document.getElementById('rm-summary').textContent = data.summary;
            const readinessDisplay = (result.is_fallback || result.score_is_fallback) ? 'N/A' : `${data.overall_readiness}%`;
            document.getElementById('rm-readiness').textContent = readinessDisplay;
            const detEl = document.getElementById('rm-deterministic');
            if (detEl) {
                detEl.textContent = (result.deterministic_aggregate_score !== null && result.deterministic_aggregate_score !== undefined)
                    ? `${result.deterministic_aggregate_score}%`
                    : 'Not yet assessed';
            }
            document.getElementById('rm-motivation').textContent = `"${data.motivation}"`;
            
            // Populate Skills Badges safely via textContent
            const safeSkills = Array.isArray(data.priority_skills) ? data.priority_skills : [String(data.priority_skills || "General programming")];
            const skillsContainer = document.getElementById('rm-skills');
            skillsContainer.replaceChildren();
            safeSkills.forEach(skill => {
                const badge = document.createElement('span');
                badge.className = 'badge border border-warning text-warning p-2 fs-6';
                badge.textContent = String(skill);
                skillsContainer.appendChild(badge);
            });
            
            // Populate Lists
            populateList('rm-30-day', data.day_30_plan, 'bi-check2-circle text-danger');
            populateList('rm-60-day', data.day_60_plan, 'bi-check2-circle text-warning');
            populateList('rm-90-day', data.day_90_plan, 'bi-check2-circle text-success');
            
            populateList('rm-projects', data.projects, 'bi-code-square text-ibm-blue');
            
            const safeCerts = Array.isArray(data.certifications) ? data.certifications : (data.certifications ? [String(data.certifications)] : []);
            const safeResources = Array.isArray(data.resources) ? data.resources : (data.resources ? [String(data.resources)] : []);
            const certsAndResources = [...safeCerts, ...safeResources];
            populateList('rm-certs', certsAndResources, 'bi-bookmark-star text-info');
            
            // Switch UI views
            document.getElementById('loading-overlay').classList.add('d-none');
            document.getElementById('roadmap-dashboard').classList.remove('d-none');
        } else {
            throw new Error(result.message || "Failed to generate roadmap data");
        }
    } catch (err) {
        console.error("Failed to load roadmap:", err);
        const overlay = document.getElementById('loading-overlay');
        if (overlay) {
            const box = document.createElement('div');
            box.className = 'text-center text-light';

            const icon = document.createElement('i');
            icon.className = 'bi bi-exclamation-triangle text-danger';
            icon.style.fontSize = '3rem';

            const title = document.createElement('h4');
            title.className = 'mt-3 font-poppins';
            title.textContent = 'Failed to load roadmap';

            const msg = document.createElement('p');
            msg.className = 'text-secondary font-inter';
            msg.textContent = (err && err.message) ? err.message : 'An error occurred while generating your plan.';

            const retryBtn = document.createElement('button');
            retryBtn.type = 'button';
            retryBtn.id = 'roadmap-retry-btn';
            retryBtn.className = 'btn btn-outline-light rounded-pill px-4 mt-3';
            retryBtn.textContent = 'Retry';
            retryBtn.addEventListener('click', () => window.location.reload());

            box.appendChild(icon);
            box.appendChild(title);
            box.appendChild(msg);
            box.appendChild(retryBtn);
            overlay.replaceChildren(box);
        }
    }

    // Helper to render lists safely without innerHTML
    function populateList(elementId, items, iconClass) {
        const ul = document.getElementById(elementId);
        const safeItems = Array.isArray(items) ? items : [String(items || "Review topics")];
        ul.replaceChildren();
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

    // Career Coach Chat Logic
    const coachForm = document.getElementById('coach-form');
    const coachInput = document.getElementById('coach-input');
    const chatHistory = document.getElementById('coach-chat-history');
    const sendBtn = document.getElementById('coach-send-btn');

    if (coachForm) {
        coachForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const text = coachInput.value.trim();
            if(!text) return;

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
                
                document.getElementById(typingId).remove();
                
                if (res.ok && data.status === 'success') {
                    appendMessage('ai', data.reply);
                } else {
                    appendMessage('ai', data.message || "Unable to reach the Career Coach right now. Please try again.");
                }
            } catch (err) {
                document.getElementById(typingId).remove();
                appendMessage('ai', "Sorry, I lost connection. Please ask again.");
            } finally {
                coachInput.disabled = false;
                sendBtn.disabled = false;
                coachInput.focus();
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