import { readUntrustedPracticeSummaryByProblem } from './planner_local.js';

const PROBLEM_TITLES = Object.freeze({
    'p01-running-total': 'Running Total of an Array',
    'p02-second-distinct-max': 'Second Distinct Maximum',
    'p03-circular-right-rotation': 'Circular Right Rotation',
    'p04-normalized-palindrome': 'Normalized Palindrome Check',
    'p05-pair-indices-target': 'Pair Indices for a Target',
    'p06-longest-distinct-segment': 'Longest Distinct Character Segment',
    'p07-subarrays-target-sum': 'Count Subarrays with a Target Sum',
    'p08-first-last-sorted': 'First and Last Position in a Sorted Sequence',
    'p09-next-greater-right': 'Next Greater Value to the Right',
    'p10-min-covering-window': 'Minimum Covering Window',
    'p11-shortest-binary-grid': 'Shortest Path Through a Binary Grid',
    'p12-longest-increasing-subseq': 'Longest Increasing Subsequence Length',
});

const LANGUAGE_LABELS = Object.freeze({
    javascript: 'JavaScript',
    python: 'Python',
    cpp: 'C++',
    java: 'Java',
});

export function formatProblemDisplayName(problemId) {
    if (typeof problemId !== 'string' || !problemId.trim()) return 'Practice problem';
    const key = problemId.trim();
    if (Object.prototype.hasOwnProperty.call(PROBLEM_TITLES, key)) {
        return PROBLEM_TITLES[key];
    }
    const stripped = key.replace(/^p\d+-/i, '').replace(/[_-]+/g, ' ').trim();
    if (!stripped) return 'Practice problem';
    return stripped.replace(/\b[a-z]/g, (ch) => ch.toUpperCase());
}

export function formatLanguageLabel(lang) {
    if (typeof lang !== 'string' || !lang.trim()) return 'unknown';
    const low = lang.trim().toLowerCase();
    return Object.prototype.hasOwnProperty.call(LANGUAGE_LABELS, low) ? LANGUAGE_LABELS[low] : lang.trim();
}

function el(tag, className = '', text = null) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== null && text !== undefined) node.textContent = String(text);
    return node;
}

if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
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
            host.appendChild(el('span', 'pr-muted', 'Browser-local practice storage appeared corrupted and was ignored safely.'));
            return;
        }
        const entries = Object.entries(overlay.byProblem || {});
        if (!entries.length) {
            host.appendChild(el('span', 'pr-muted', 'No browser-local practice history found in this browser.'));
            return;
        }

        const ul = el('ul', 'mb-0 ps-3');
        entries.forEach(([problemId, info]) => {
            const title = formatProblemDisplayName(problemId);
            const langLabel = formatLanguageLabel(info.language);
            ul.appendChild(
                el(
                    'li',
                    '',
                    `${title}: ${info.passed}/${info.completed} completed local tests passed (${langLabel}, ${info.isComplete ? 'complete' : 'partial'}) — Browser-local practice — untrusted`
                )
            );
        });
        host.appendChild(ul);
    });
}
