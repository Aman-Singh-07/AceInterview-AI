import { readUntrustedPracticeSummaryByProblem } from './planner_local.js';

function el(tag, className = '', text = null) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== null && text !== undefined) node.textContent = String(text);
    return node;
}

document.addEventListener('DOMContentLoaded', () => {
    const printBtn = document.getElementById('print-report-btn');
    if (printBtn) {
        printBtn.addEventListener('click', () => {
            window.print();
        });
    }

    const host = document.getElementById('pr-local-practice-box');
    if (!host) return;
    host.replaceChildren();

    let storage = null;
    try {
        storage = window.localStorage;
    } catch (_) {
        storage = null;
    }

    const overlay = readUntrustedPracticeSummaryByProblem(storage);
    if (overlay.corrupted) {
        host.appendChild(el('span', 'text-warning-emphasis', 'Browser-local practice storage appeared corrupted and was ignored safely.'));
        return;
    }
    const entries = Object.entries(overlay.byProblem || {});
    if (!entries.length) {
        host.appendChild(el('span', 'pr-muted', 'No browser-local practice history found in this browser.'));
        return;
    }

    const ul = el('ul', 'mb-0 ps-3');
    entries.forEach(([problemId, info]) => {
        ul.appendChild(
            el(
                'li',
                '',
                `${problemId}: ${info.passed}/${info.completed} completed local tests passed (${info.language}, ${info.isComplete ? 'complete' : 'partial'}) — Browser-local practice — untrusted`
            )
        );
    });
    host.appendChild(ul);
});
