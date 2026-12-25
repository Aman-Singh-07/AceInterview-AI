// Global scripts for AceInterview AI
document.addEventListener("DOMContentLoaded", () => {
    console.log("AceInterview AI initialized successfully.");
    
    // Auto-initialize any Bootstrap tooltips if we add them later
    const tooltipTriggerList = document.querySelectorAll('[data-bs-toggle="tooltip"]');
    const tooltipList = [...tooltipTriggerList].map(tooltipTriggerEl => new bootstrap.Tooltip(tooltipTriggerEl));
});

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