// Global scripts for AceInterview AI
document.addEventListener("DOMContentLoaded", () => {
    console.log("AceInterview AI initialized successfully.");

    // Synchronize and bind shared appearance selector (Light / Dark / System)
    if (window.AceTheme) {
        const current = window.AceTheme.getState();
        window.AceTheme.syncControls(document, current.preference, current.resolved);
        document.querySelectorAll('[data-theme-choice]').forEach((btn) => {
            if (btn.dataset.themeBound === '1') return;
            btn.dataset.themeBound = '1';
            btn.addEventListener('click', () => {
                const choice = btn.getAttribute('data-theme-choice');
                window.AceTheme.setPreference(choice);
                const menuBtn = document.getElementById('theme-menu-btn');
                if (menuBtn) menuBtn.focus();
            });
        });
    }

    // Auto-initialize any Bootstrap tooltips if we add them later
    const tooltipTriggerList = document.querySelectorAll('[data-bs-toggle="tooltip"]');
    [...tooltipTriggerList].map(tooltipTriggerEl => new bootstrap.Tooltip(tooltipTriggerEl));
});

// Safely parse JSON API responses (handles non-JSON 400/429/502 HTML errors cleanly)
window.parseJsonSafe = async function(res) {
    const ct = (res.headers.get('content-type') || '').toLowerCase();
    if (ct.includes('application/json')) {
        try {
            return await res.json();
        } catch (err) {
            return { status: 'error', message: 'Invalid JSON response from server. Please try again.' };
        }
    }
    if (res.status === 429) {
        return { status: 'error', message: 'Too many requests right now. Please wait a few seconds and retry.' };
    }
    if (res.status === 400) {
        return { status: 'error', message: 'Session security check failed. Please refresh the page and try again.' };
    }
    if (res.status === 502 || res.status === 504) {
        return { status: 'error', message: 'The server timed out while waiting for the AI service. Please retry.' };
    }
    return { status: 'error', message: `Unexpected server response (HTTP ${res.status}). Please try again.` };
};

// Synchronizes navbar completion indicators strictly from the authoritative
// server-side workflow state while keeping preparation stages freely navigable.
window.syncNavbarWorkflow = function(workflow) {
    if (!workflow || typeof workflow !== 'object') return;
    const path = window.location.pathname;
    const stages = [
        {
            stage: 'upload',
            href: '/upload',
            label: 'Resume',
            active: path === '/upload',
            completed: Boolean(workflow.resume_uploaded),
            completedLabel: ' (Uploaded)',
        },
        {
            stage: 'dashboard',
            href: '/dashboard',
            label: 'Dashboard',
            active: path === '/dashboard',
            completed: Boolean(workflow.resume_completed),
            completedLabel: ' (Completed)',
        },
        {
            stage: 'interview',
            href: '/interview',
            label: 'Interview',
            active: path === '/interview',
            completed: Boolean(workflow.interview_completed),
            completedLabel: ' (Completed)',
        },
        {
            stage: 'coding',
            href: '/coding',
            label: 'Coding',
            active: path.startsWith('/coding'),
            completed: Boolean(workflow.coding_completed),
            completedLabel: ' (Completed)',
        },
        {
            stage: 'roadmap',
            href: '/roadmap',
            label: 'Prepare',
            active: path === '/roadmap',
            completed: Boolean(workflow.roadmap_completed),
            completedLabel: ' (Completed)',
        },
        {
            stage: 'report',
            href: '/report',
            label: 'Report',
            active: path === '/report',
            completed: false,
            completedLabel: '',
        },
    ];

    stages.forEach((def) => {
        const item = document.querySelector(`[data-nav-stage="${def.stage}"]`);
        if (!item) return;
        item.replaceChildren();
        const a = document.createElement('a');
        a.className = 'nav-link' + (def.active ? ' active' : '');
        if (def.active) a.setAttribute('aria-current', 'page');
        a.href = def.href;
        a.appendChild(document.createTextNode(def.label));
        if (def.completed) {
            const icon = document.createElement('i');
            icon.className = 'bi bi-check-circle-fill text-success small ms-1';
            icon.setAttribute('aria-hidden', 'true');
            const sr = document.createElement('span');
            sr.className = 'visually-hidden';
            sr.textContent = def.completedLabel;
            a.appendChild(document.createTextNode(' '));
            a.appendChild(icon);
            a.appendChild(sr);
        }
        item.appendChild(a);
    });
};

// Global UI Helper for friendly error messages
window.showToast = function(message, type = 'danger') {
    let container = document.getElementById('toast-container');
    if (!container) {
        container = document.createElement('div');
        container.id = 'toast-container';
        container.className = 'toast-container position-fixed bottom-0 end-0 p-3';
        container.style.zIndex = '1055';
        document.body.appendChild(container);
    }

    const bgClass = type === 'danger' ? 'bg-danger text-white' : 'bg-primary text-white';
    const iconClass = type === 'danger' ? 'bi-exclamation-triangle-fill' : 'bi-info-circle-fill';

    const toastElement = document.createElement('div');
    toastElement.id = 'toast-' + Date.now();
    toastElement.className = `toast align-items-center ${bgClass} border-0 shadow`;
    toastElement.setAttribute('role', 'alert');
    toastElement.setAttribute('aria-live', 'assertive');
    toastElement.setAttribute('aria-atomic', 'true');

    const wrapper = document.createElement('div');
    wrapper.className = 'd-flex';

    const body = document.createElement('div');
    body.className = 'toast-body font-inter';
    const icon = document.createElement('i');
    icon.className = `bi ${iconClass} me-2`;
    body.appendChild(icon);
    body.appendChild(document.createTextNode(String(message)));

    const closeBtn = document.createElement('button');
    closeBtn.type = 'button';
    closeBtn.className = 'btn-close btn-close-white me-2 m-auto';
    closeBtn.setAttribute('data-bs-dismiss', 'toast');
    closeBtn.setAttribute('aria-label', 'Close');

    wrapper.appendChild(body);
    wrapper.appendChild(closeBtn);
    toastElement.appendChild(wrapper);
    container.appendChild(toastElement);

    const bsToast = new bootstrap.Toast(toastElement, { delay: 4000 });
    bsToast.show();

    toastElement.addEventListener('hidden.bs.toast', () => {
        toastElement.remove();
    });
};