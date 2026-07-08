document.addEventListener("DOMContentLoaded", async () => {
    
    // Fetch Roadmap Data on page load
    try {
        const res = await fetch('/api/roadmap/generate');
        const result = await res.json();
        
        if (result.status === 'success') {
            const data = result.data;
            
            document.getElementById('rm-summary').textContent = data.summary;
            document.getElementById('rm-readiness').textContent = data.overall_readiness;
            document.getElementById('rm-motivation').textContent = `"${data.motivation}"`;
            
            // Populate Skills Badges
            const safeSkills = Array.isArray(data.priority_skills) ? data.priority_skills : [String(data.priority_skills || "General programming")];
            document.getElementById('rm-skills').innerHTML = safeSkills.map(
                skill => `<span class="badge border border-warning text-warning p-2 fs-6">${skill}</span>`
            ).join('');
            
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
            overlay.innerHTML = `
                <div class="text-center text-light">
                    <i class="bi bi-exclamation-triangle text-danger" style="font-size: 3rem;"></i>
                    <h4 class="mt-3 font-poppins">Failed to load roadmap</h4>
                    <p class="text-secondary font-inter">An error occurred while generating your plan.</p>
                    <button class="btn btn-outline-light rounded-pill px-4 mt-3" onclick="window.location.reload()">Retry</button>
                </div>
            `;
        }
    }

    function escapeHTML(str) {
        return String(str).replace(/[&<>"']/g, function(m) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;' }[m];
        });
    }

    // Helper to render lists
    function populateList(elementId, items, iconClass) {
        const ul = document.getElementById(elementId);
        const safeItems = Array.isArray(items) ? items : [String(items || "Review topics")];
        ul.innerHTML = safeItems.map(item => `<li class="mb-3"><i class="bi ${iconClass} me-2 fs-5 align-middle"></i> ${escapeHTML(item)}</li>`).join('');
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
                const data = await res.json();
                
                document.getElementById(typingId).remove();
                
                if (data.status === 'success') {
                    appendMessage('ai', data.reply);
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
        div.className = `mb-3 p-3 rounded ${sender === 'user' ? 'ms-auto text-dark' : ''}`;
        div.style.width = "85%";
        if (id) div.id = id;
        
        if (sender === 'user') {
            div.style.backgroundColor = '#0F62FE';
            div.style.color = 'white';
            div.textContent = text;
        } else {
            div.style.backgroundColor = '#1E293B';
            div.style.borderLeft = '3px solid #0F62FE';
            div.style.color = '#E2E8F0';
            div.innerHTML = escapeHTML(text).replace(/\\n/g, '<br>');
        }
        
        chatHistory.appendChild(div);
        chatHistory.scrollTop = chatHistory.scrollHeight;
    }
});