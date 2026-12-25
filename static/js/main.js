// Global scripts for AceInterview AI
document.addEventListener("DOMContentLoaded", () => {
    console.log("AceInterview AI initialized successfully.");
    
    // Auto-initialize any Bootstrap tooltips if we add them later
    const tooltipTriggerList = document.querySelectorAll('[data-bs-toggle="tooltip"]');
    const tooltipList = [...tooltipTriggerList].map(tooltipTriggerEl => new bootstrap.Tooltip(tooltipTriggerEl));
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

// Synchronizes every navbar item strictly from the authoritative server-side
// workflow state returned by utils/session_manager.get_workflow_state().
window.syncNavbarWorkflow = function(workflow) {
    if (!workflow || typeof workflow !== 'object') return;
    const lockReasons = (workflow.lock_reasons && typeof workflow.lock_reasons === 'object')
        ? workflow.lock_reasons
        : {};
    const path = window.location.pathname;
    const stages = [
        {
            stage: 'upload',
            href: '/upload',
            label: 'Upload',
            active: path === '/upload',
            unlocked: true,
            completed: Boolean(workflow.resume_uploaded),
            completedLabel: ' (Uploaded)',
            reason: '',
        },
        {
            stage: 'dashboard',
            href: '/dashboard',
            label: 'Dashboard',
            active: path === '/dashboard',
            unlocked: Boolean(workflow.dashboard_unlocked),
            completed: Boolean(workflow.resume_completed),
            completedLabel: ' (Completed)',
            reason: lockReasons.dashboard || 'Upload a resume first.',
        },
        {
            stage: 'interview',
            href: '/interview',
            label: 'Interview',
            active: path === '/interview',
            unlocked: Boolean(workflow.interview_unlocked),
            completed: Boolean(workflow.interview_completed),
            completedLabel: ' (Completed)',
            reason: lockReasons.interview || 'Complete resume analysis first.',
        },
        {
            stage: 'coding',
            href: '/coding',
            label: 'Coding',
            active: path.startsWith('/coding'),
            unlocked: Boolean(workflow.coding_unlocked),
            completed: Boolean(workflow.coding_completed),
            completedLabel: ' (Completed)',
            reason: lockReasons.coding || 'Complete resume analysis first.',
        },
        {
            stage: 'roadmap',
            href: '/roadmap',
            label: 'Roadmap',
            active: path === '/roadmap',
            unlocked: Boolean(workflow.roadmap_unlocked),
            completed: Boolean(workflow.roadmap_completed),
            completedLabel: ' (Completed)',
            reason: lockReasons.roadmap || 'Complete both assessments first.',
        },
        {
            stage: 'report',
            href: '/report',
            label: 'Report',
            active: path === '/report',
            unlocked: Boolean(workflow.report_unlocked),
            completed: false,
            completedLabel: '',
            reason: lockReasons.report || 'Generate your personalized roadmap first.',
        },
    ];

    stages.forEach((def) => {
        const item = document.querySelector(`[data-nav-stage="${def.stage}"]`);
        if (!item) return;
        item.replaceChildren();
        if (def.unlocked) {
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
        } else {
            const span = document.createElement('span');
            span.className = 'nav-link disabled';
            span.setAttribute('aria-disabled', 'true');
            span.title = def.reason;
            const lock = document.createElement('i');
            lock.className = 'bi bi-lock small me-1';
            lock.setAttribute('aria-hidden', 'true');
            const sr = document.createElement('span');
            sr.className = 'visually-hidden';
            sr.textContent = ` (Locked: ${def.reason})`;
            span.appendChild(lock);
            span.appendChild(document.createTextNode(def.label));
            span.appendChild(sr);
            item.appendChild(span);
        }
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