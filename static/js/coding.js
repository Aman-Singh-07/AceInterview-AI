import {
    DEFAULT_FLOAT_ABS_TOL,
    DEFAULT_FLOAT_REL_TOL,
    utf8ByteLength,
} from './practice_comparators.js';
import {
    PRACTICE_LIMITS,
    PRACTICE_SCHEMA_VERSION,
    appendPracticeHistory,
    classifyTestResult,
    computePracticeSummary,
    duplicateCuratedAsCustom,
    formatPracticeHistoryEntry,
    formatPracticeSummaryDisplay,
    generateTestCaseId,
    isCuratedTestCase,
    loadPracticeHistory,
    loadProblemTests,
    mergeCuratedAndCustomTests,
    sanitizeProblemKey,
    saveProblemTests,
    validateTestCase,
} from './practice_tests.js';
import {
    buildRecoveryGuidance,
    createHintStepperState,
    deletePracticeDraft,
    listPracticeDrafts,
    loadPracticeDraft,
    resetHints,
    revealNextHint,
    savePracticeDraft,
} from './practice_recovery.js';

document.addEventListener("DOMContentLoaded", () => {
    const setupForm = document.getElementById("coding-form");
    const generateBtn = document.getElementById("generate-btn");
    const submitBtn = document.getElementById("submit-code-btn");
    const runBtn = document.getElementById("run-code-btn");
    const stopBtn = document.getElementById("stop-code-btn");
    const resetRunnerBtn = document.getElementById("reset-runner-btn");
    const loadStarterBtn = document.getElementById("load-starter-btn");
    const codeEditor = document.getElementById("code-editor");
    const languageSelect = document.getElementById("language-select");
    const workspaceEl = document.getElementById("coding-workspace");
    const frameHost = document.getElementById("runner-frame-host");
    const compatTextEl = document.getElementById("language-compat-text");
    const statusTextEl = document.getElementById("runner-status-text");
    const spinnerEl = document.getElementById("runner-loading-spinner");
    const durationEl = document.getElementById("runner-duration");
    const practiceBadgeEl = document.getElementById("runner-practice-badge");
    const alertBannerEl = document.getElementById("runner-alert-banner");
    const stdinEl = document.getElementById("runner-stdin");
    const stdoutEl = document.getElementById("runner-stdout");
    const stderrEl = document.getElementById("runner-stderr");
    const stdoutMetaEl = document.getElementById("runner-stdout-meta");
    const stderrMetaEl = document.getElementById("runner-stderr-meta");

    // Practice test-case manager controls (Phase 5D-C)
    const tabCountEl = document.getElementById("practice-tab-count");
    const tcAddBtn = document.getElementById("tc-add-btn");
    const tcRunAllBtn = document.getElementById("tc-run-all-btn");
    const tcStopBtn = document.getElementById("tc-stop-btn");
    const tcClearResultsBtn = document.getElementById("tc-clear-results-btn");
    const tcRestoreBtn = document.getElementById("tc-restore-btn");
    const tcStorageNoticeEl = document.getElementById("tc-storage-notice");
    const tcProgressWrapEl = document.getElementById("tc-progress-wrap");
    const tcProgressTextEl = document.getElementById("tc-progress-text");
    const tcProgressCountEl = document.getElementById("tc-progress-count");
    const tcProgressBarEl = document.getElementById("tc-progress-bar");
    const tcEditorCardEl = document.getElementById("tc-editor-card");
    const tcEditorTitleEl = document.getElementById("tc-editor-title");
    const tcNameInput = document.getElementById("tc-name-input");
    const tcModeSelect = document.getElementById("tc-mode-select");
    const tcAbsTolInput = document.getElementById("tc-abstol-input");
    const tcRelTolInput = document.getElementById("tc-reltol-input");
    const tcDescInput = document.getElementById("tc-desc-input");
    const tcStdinInput = document.getElementById("tc-stdin-input");
    const tcExpectedInput = document.getElementById("tc-expected-input");
    const tcEditorErrorEl = document.getElementById("tc-editor-error");
    const tcSaveBtn = document.getElementById("tc-save-btn");
    const tcCancelEditBtn = document.getElementById("tc-cancel-edit-btn");
    const tcSummaryCardEl = document.getElementById("tc-summary-card");
    const tcSummaryPctEl = document.getElementById("tc-summary-pct");
    const tcSummaryMetricsEl = document.getElementById("tc-summary-metrics");
    const tcListEl = document.getElementById("tc-list");
    const tcEmptyStateEl = document.getElementById("tc-empty-state");
    const tcHistoryListEl = document.getElementById("tc-history-list");

    // Curated Problem Bank controls (Phase 5E)
    const codingSetupEl = document.getElementById("coding-setup");
    const backToBankBtn = document.getElementById("back-to-bank-btn");
    const problemProvenanceBadgeEl = document.getElementById("problem-provenance-badge");
    const probTopicsEl = document.getElementById("prob-topics");
    const probComplexityEl = document.getElementById("prob-complexity");
    const probIoFormatsEl = document.getElementById("prob-io-formats");
    const probInputFormatEl = document.getElementById("prob-input-format");
    const probOutputFormatEl = document.getElementById("prob-output-format");
    const pbCatalogueMetaEl = document.getElementById("pb-catalogue-meta");
    const pbStatusBannerEl = document.getElementById("pb-status-banner");
    const pbSearchInput = document.getElementById("pb-search-input");
    const pbFilterDiff = document.getElementById("pb-filter-diff");
    const pbFilterTopic = document.getElementById("pb-filter-topic");
    const pbFilterRole = document.getElementById("pb-filter-role");
    const pbClearFiltersBtn = document.getElementById("pb-clear-filters-btn");
    const pbShowAllBtn = document.getElementById("pb-show-all-btn");
    const pbLoadingEl = document.getElementById("pb-loading");
    const pbEmptyStateEl = document.getElementById("pb-empty-state");
    const pbGridEl = document.getElementById("pb-grid");
    const pbPreviewPanelEl = document.getElementById("pb-preview-panel");
    const pbPrevTitleEl = document.getElementById("pb-prev-title");
    const pbPrevDiffEl = document.getElementById("pb-prev-diff");
    const pbPrevTimeEl = document.getElementById("pb-prev-time");
    const pbPrevTopicsEl = document.getElementById("pb-prev-topics");
    const pbPrevComplexityEl = document.getElementById("pb-prev-complexity");
    const pbPrevStatementEl = document.getElementById("pb-prev-statement");
    const pbPrevInputEl = document.getElementById("pb-prev-input");
    const pbPrevOutputEl = document.getElementById("pb-prev-output");
    const pbPrevConstraintsEl = document.getElementById("pb-prev-constraints");
    const pbPrevExamplesEl = document.getElementById("pb-prev-examples");
    const pbPrevMetaEl = document.getElementById("pb-prev-meta");
    const pbPrevStartBtn = document.getElementById("pb-prev-start-btn");
    const pbPrevCloseBtn = document.getElementById("pb-prev-close-btn");

    // Guided Practice, Hints & Recovery controls (Phase 5F)
    const pbDraftRecoveryBannerEl = document.getElementById("pb-draft-recovery-banner");
    const pbDraftRecoveryTitleEl = document.getElementById("pb-draft-recovery-title");
    const pbDraftRecoveryTextEl = document.getElementById("pb-draft-recovery-text");
    const pbDraftResumeBtn = document.getElementById("pb-draft-resume-btn");
    const pbDraftDiscardBtn = document.getElementById("pb-draft-discard-btn");
    const draftSaveIndicatorEl = document.getElementById("draft-save-indicator");
    const probComplexityCardEl = document.getElementById("prob-complexity-card");
    const probComplexityTargetsEl = document.getElementById("prob-complexity-targets");
    const probComplexityExplanationEl = document.getElementById("prob-complexity-explanation");
    const hintProgressBadgeEl = document.getElementById("hint-progress-badge");
    const hintsEmptyNoteEl = document.getElementById("hints-empty-note");
    const revealNextHintBtn = document.getElementById("reveal-next-hint-btn");
    const resetHintsBtn = document.getElementById("reset-hints-btn");
    const runnerRecoveryBarEl = document.getElementById("runner-recovery-bar");
    const runnerRecoveryTitleEl = document.getElementById("runner-recovery-title");
    const runnerRecoveryTextEl = document.getElementById("runner-recovery-text");
    const recoveryRestartBtn = document.getElementById("recovery-restart-btn");
    const recoveryDismissBtn = document.getElementById("recovery-dismiss-btn");
    const guidedStepsEls = document.querySelectorAll(".guided-step");

    // Phase 5H accessibility, inline-error, mobile-pane, and D1/D5/D6 controls
    const liveStatusEl = document.getElementById("coding-live-status");
    const setupErrorEl = document.getElementById("coding-setup-error");
    const setupErrorBodyEl = document.getElementById("coding-setup-error-body");
    const submitErrorEl = document.getElementById("coding-submit-error");
    const submitErrorBodyEl = document.getElementById("coding-submit-error-body");
    const timerElapsedNoticeEl = document.getElementById("timer-elapsed-notice");
    const tabIndentToggleEl = document.getElementById("editor-tab-indent-toggle");
    const editorShortcutHintEl = document.getElementById("editor-shortcut-hint");
    const tabConsoleBtn = document.getElementById("tab-console-btn");
    const tabTestsBtn = document.getElementById("tab-tests-btn");
    const mobilePaneBtns = document.querySelectorAll(".coding-mobile-pane-btn");
    const HAS_RESUME_ANALYSIS = Boolean(codingSetupEl && codingSetupEl.dataset.hasResume === "1");

    const PB_CATALOGUE_CACHE_KEY = "ace_problem_bank_cache_v1";
    const PB_DETAIL_CACHE_KEY = "ace_problem_detail_cache_v1";
    const PB_MAX_CACHED_DETAILS = 16;

    const LANGUAGE_COMPATIBILITY_MESSAGES = Object.freeze({
        javascript: "Runs in a browser JavaScript Worker. Node.js-specific modules such as fs, process, and require are not supported.",
        python: "Runs locally using Pyodide in the browser. Compatibility depends on available Python packages and browser runtime limitations.",
        cpp: "Runs using Clang compiled to WebAssembly/WASI Preview 1. Threads, sockets and some native system facilities are not supported.",
        java: "Runs using TeaVM-Javac with AceCompat. Common competitive-programming input patterns are supported, but this is a documented Java compatibility subset rather than a complete JDK.",
    });

    const MODE_LABELS = Object.freeze({
        exact: "exact",
        normalized_lines: "normalized lines",
        tokens: "ordered tokens",
        floating_point: "floating point",
    });

    const RUNNER_PAGES = Object.freeze({
        javascript: "/js.html",
        python: "/py.html",
        cpp: "/cpp.html",
        java: "/java.html",
    });

    const STARTER_TEMPLATES = Object.freeze({
        javascript: "// Browser JS Worker: use readline() or readAll() for stdin (not Node.js)\nconst line = readline();\nconsole.log(line ? `Hello, ${line}` : 'Hello from JavaScript');\n",
        python: "import sys\nline = sys.stdin.readline().strip()\nprint(f'Hello, {line}' if line else 'Hello from Python')\n",
        cpp: "#include <iostream>\n#include <string>\n\nint main() {\n    std::string line;\n    if (std::getline(std::cin, line) && !line.empty()) {\n        std::cout << \"Hello, \" << line << '\\n';\n    } else {\n        std::cout << \"Hello from C++\\n\";\n    }\n    return 0;\n}\n",
        java: "import java.util.Scanner;\n\npublic class Main {\n    public static void main(String[] args) {\n        Scanner sc = new Scanner(System.in);\n        if (sc.hasNextLine()) {\n            String line = sc.nextLine();\n            System.out.println(line.isEmpty() ? \"Hello from Java\" : \"Hello, \" + line);\n        } else {\n            System.out.println(\"Hello from Java\");\n        }\n    }\n}\n",
    });

    const ALLOWED_INBOUND_TYPES = new Set([
        "RUNNER_READY",
        "RUN_STARTED",
        "RUN_OUTPUT",
        "RUN_COMPLETED",
        "RUN_ERROR",
        "RUN_TIMEOUT",
        "RUN_CANCEL",
    ]);

    const LOCAL_PRACTICE_STORAGE_KEY = "ace_local_practice_last_run_v1";

    const RAW_RUNNER_ORIGIN = (workspaceEl && workspaceEl.dataset.runnerOrigin) || "";
    const PROTOCOL_VERSION = (workspaceEl && workspaceEl.dataset.protocolVersion) || "1.0";
    const MAX_CODE_CHARS = parseInt(workspaceEl?.dataset.maxCodeChars || "10000", 10);
    const MAX_STDIN_CHARS = parseInt(workspaceEl?.dataset.maxStdinChars || "262144", 10);
    const MAX_STDOUT_BYTES = parseInt(workspaceEl?.dataset.maxStdoutBytes || "65536", 10);
    const MAX_STDERR_BYTES = parseInt(workspaceEl?.dataset.maxStderrBytes || "65536", 10);
    const CPP_MAX_MEMORY_BYTES = parseInt(workspaceEl?.dataset.cppMaxMemoryBytes || String(128 * 1024 * 1024), 10);
    const TIMEOUTS_MS = Object.freeze({
        javascript: parseInt(workspaceEl?.dataset.timeoutJs || "3000", 10),
        python: parseInt(workspaceEl?.dataset.timeoutPython || "3000", 10),
        cpp: parseInt(workspaceEl?.dataset.timeoutCpp || "5000", 10),
        java: parseInt(workspaceEl?.dataset.timeoutJava || "5000", 10),
    });

    function resolveValidatedRunnerOrigin(raw) {
        if (!raw) return "";
        try {
            const parsed = new URL(raw);
            if (parsed.origin !== raw) return "";
            if (parsed.protocol !== "https:" && parsed.protocol !== "http:") return "";
            if (parsed.origin === window.location.origin) return "";
            return parsed.origin;
        } catch (_) {
            return "";
        }
    }

    function safeLocalStorage() {
        try {
            return window.localStorage;
        } catch (_) {
            return null;
        }
    }

    const RUNNER_ORIGIN = resolveValidatedRunnerOrigin(RAW_RUNNER_ORIGIN);

    let timerIntervalId = null;
    let isSubmittingCode = false;
    let activeIframe = null;
    let activeFrameLang = null;
    let iframeReady = false;
    let runtimeLoadedForLang = {};
    let activeJobId = null;
    let activeJobResolver = null;
    let pendingRequestAfterReady = null;
    let initJobId = null;
    let parentWatchdogId = null;
    let workspaceVisible = false;

    // Practice test state (browser-local ONLY; never transmitted to Flask)
    let currentProblemKey = null;
    let activeCuratedProblem = null;
    let curatedTests = [];
    let customTests = [];
    let testCases = [];
    let testResultsById = {};
    let editingTestCaseId = null;
    let isBatchRunning = false;
    let batchAbortRequested = false;

    // Problem bank state (Phase 5E)
    let catalogueData = null;
    let previewedProblemId = null;
    let isSelectingProblem = false;

    // Guided practice & recovery state (Phase 5F)
    let activeProblemTitle = "";
    let activeProblemProvenance = "ai_generated";
    let hintStepper = createHintStepperState([]);
    let draftSaveTimerId = null;
    let lastLoadedStarterCode = "";
    let resumableDraft = null;

    function generateJobId() {
        if (window.crypto && typeof window.crypto.randomUUID === "function") {
            return "job_" + window.crypto.randomUUID().replace(/-/g, "");
        }
        return "job_" + Date.now().toString(36) + "_" + Math.random().toString(36).slice(2, 12);
    }

    function setButtonLoading(btn, label) {
        const spinner = document.createElement("span");
        spinner.className = "spinner-border spinner-border-sm";
        btn.replaceChildren(spinner, document.createTextNode(" " + label));
    }

    function announceStatus(message) {
        if (!liveStatusEl || !message) return;
        liveStatusEl.textContent = "";
        liveStatusEl.textContent = String(message);
    }

    function showSetupError(message, focusTarget = null) {
        if (!setupErrorEl || !setupErrorBodyEl) return;
        setupErrorBodyEl.textContent = String(message || "");
        setupErrorEl.classList.remove("d-none");
        if (focusTarget && typeof focusTarget.focus === "function") focusTarget.focus();
        else setupErrorEl.focus();
    }

    function clearSetupError() {
        if (!setupErrorEl || !setupErrorBodyEl) return;
        setupErrorEl.classList.add("d-none");
        setupErrorBodyEl.textContent = "";
    }

    function showSubmitError(message, focusTarget = null) {
        if (!submitErrorEl || !submitErrorBodyEl) return;
        submitErrorBodyEl.textContent = String(message || "");
        submitErrorEl.classList.remove("d-none");
        if (focusTarget && typeof focusTarget.focus === "function") focusTarget.focus();
        else submitErrorEl.focus();
    }

    function clearSubmitError() {
        if (!submitErrorEl || !submitErrorBodyEl) return;
        submitErrorEl.classList.add("d-none");
        submitErrorBodyEl.textContent = "";
    }

    function setMobilePane(pane) {
        if (!workspaceEl) return;
        const target = ["problem", "editor", "output"].includes(pane) ? pane : "editor";
        workspaceEl.dataset.mobilePane = target;
        mobilePaneBtns.forEach((b) => {
            const active = b.dataset.targetPane === target;
            b.classList.toggle("active", active);
            b.setAttribute("aria-selected", active ? "true" : "false");
        });
    }

    function updateShortcutHint() {
        if (!editorShortcutHintEl) return;
        const testsActive = tabTestsBtn && tabTestsBtn.classList.contains("active");
        const runPart = testsActive ? "Ctrl+Enter runs Practice Tests" : "Ctrl+Enter runs Console code";
        const tabPart = (tabIndentToggleEl && tabIndentToggleEl.checked)
            ? "Tab inserts 4 spaces (press Esc to exit indentation mode)"
            : "Tab moves focus (enable \"Tab inserts 4 spaces\" to indent)";
        editorShortcutHintEl.textContent = `${runPart} · ${tabPart}.`;
    }

    function mapAlertTone(variant) {
        if (variant === "danger" || variant === "error") return "error";
        if (variant === "warning") return "warning";
        return "neutral";
    }

    function setRunnerStatus(message, isLoading = false) {
        if (statusTextEl) statusTextEl.textContent = message;
        if (spinnerEl) spinnerEl.classList.toggle("d-none", !isLoading);
    }

    function setRunnerBanner(message, variant = "warning") {
        if (!alertBannerEl) return;
        if (!message) {
            alertBannerEl.classList.add("d-none");
            alertBannerEl.textContent = "";
            return;
        }
        alertBannerEl.className = `ui-alert ui-alert-${mapAlertTone(variant)} py-2 px-3 small mb-2`;
        alertBannerEl.textContent = message;
    }

    function setGuidedStep(stepKey) {
        guidedStepsEls.forEach((el) => {
            el.classList.toggle("guided-step-active", el.dataset.step === stepKey);
        });
    }

    function showRecoveryBar(errorKind, context = {}) {
        if (!runnerRecoveryBarEl) return;
        const g = buildRecoveryGuidance(errorKind, context);
        if (runnerRecoveryTitleEl) runnerRecoveryTitleEl.textContent = g.title;
        if (runnerRecoveryTextEl) runnerRecoveryTextEl.textContent = g.message;
        runnerRecoveryBarEl.className = "ui-card ui-card-pad-sm mb-2 small coding-recovery-bar";
        if (recoveryRestartBtn) {
            recoveryRestartBtn.classList.toggle("d-none", !g.canRestartRunner || !RUNNER_ORIGIN);
        }
    }

    function hideRecoveryBar() {
        if (!runnerRecoveryBarEl) return;
        runnerRecoveryBarEl.classList.add("d-none");
    }

    function renderHints() {
        const container = document.getElementById("prob-hints");
        if (!container) return;
        container.replaceChildren();
        const { hints, revealedCount, totalCount, stageLabels } = hintStepper;
        if (hintProgressBadgeEl) {
            hintProgressBadgeEl.textContent = `${revealedCount}/${totalCount}`;
        }
        if (hintsEmptyNoteEl) {
            if (totalCount === 0) {
                hintsEmptyNoteEl.textContent = "No hints are provided for this problem.";
                hintsEmptyNoteEl.classList.remove("d-none");
            } else if (revealedCount === 0) {
                hintsEmptyNoteEl.textContent = "Hints stay hidden until you ask for them. No reference solution is exposed here.";
                hintsEmptyNoteEl.classList.remove("d-none");
            } else {
                hintsEmptyNoteEl.classList.add("d-none");
            }
        }
        for (let i = 0; i < revealedCount; i++) {
            const li = document.createElement("li");
            li.className = "hint-item";
            const label = document.createElement("strong");
            label.className = "coding-warning-text";
            label.textContent = `Hint ${i + 1} (${stageLabels[i] || "Hint"}): `;
            li.appendChild(label);
            li.appendChild(document.createTextNode(hints[i]));
            container.appendChild(li);
        }
        if (revealNextHintBtn) {
            if (totalCount === 0 || revealedCount >= totalCount) {
                revealNextHintBtn.disabled = true;
                revealNextHintBtn.textContent = totalCount === 0 ? "No Hints Available" : "All Hints Revealed";
            } else {
                revealNextHintBtn.disabled = false;
                revealNextHintBtn.textContent = `Reveal Hint ${revealedCount + 1} of ${totalCount}`;
            }
        }
        if (resetHintsBtn) {
            resetHintsBtn.classList.toggle("d-none", revealedCount === 0);
        }
    }

    function flushLocalDraftSave() {
        if (draftSaveTimerId !== null) {
            clearTimeout(draftSaveTimerId);
            draftSaveTimerId = null;
        }
        if (!workspaceVisible || !currentProblemKey || !activeProblemTitle) return;
        if (activeCuratedProblem && codeEditor.value === lastLoadedStarterCode && !(stdinEl && stdinEl.value)) {
            return;
        }
        const lang = languageSelect ? languageSelect.value : "javascript";
        const saved = savePracticeDraft(safeLocalStorage(), {
            problemId: currentProblemKey,
            problemTitle: activeProblemTitle,
            provenance: activeProblemProvenance,
            language: lang,
            code: codeEditor.value.slice(0, MAX_CODE_CHARS),
            stdin: (stdinEl ? stdinEl.value : "").slice(0, 65536),
        });
        if (draftSaveIndicatorEl) {
            draftSaveIndicatorEl.textContent = saved.ok ? "Draft saved locally" : "";
        }
    }

    function scheduleLocalDraftSave() {
        if (!workspaceVisible || !currentProblemKey) return;
        if (draftSaveTimerId !== null) clearTimeout(draftSaveTimerId);
        draftSaveTimerId = setTimeout(flushLocalDraftSave, 350);
    }

    function refreshDraftRecoveryBanner() {
        if (!pbDraftRecoveryBannerEl) return;
        const listed = listPracticeDrafts(safeLocalStorage());
        if (!listed.ok) {
            pbDraftRecoveryBannerEl.classList.add("d-none");
            resumableDraft = null;
            return;
        }
        if (listed.reset) {
            setPbBanner("Corrupted or outdated local draft storage was safely reset.", "warning");
        }
        const candidate = listed.drafts.find((d) => d.provenance === "curated_verified" && d.code.trim().length > 0) || null;
        if (!candidate) {
            pbDraftRecoveryBannerEl.classList.add("d-none");
            resumableDraft = null;
            return;
        }
        resumableDraft = candidate;
        const ts = new Date(candidate.savedAt).toLocaleTimeString();
        if (pbDraftRecoveryTitleEl) pbDraftRecoveryTitleEl.textContent = `Local draft saved for "${candidate.problemTitle}"`;
        if (pbDraftRecoveryTextEl) {
            pbDraftRecoveryTextEl.textContent = `(${candidate.language}, saved ${ts}). Past test results are not restored as passing — re-run tests after resuming.`;
        }
        pbDraftRecoveryBannerEl.classList.remove("d-none");
    }

    function restartRunnerSafely() {
        if (!RUNNER_ORIGIN) {
            showRecoveryBar("origin_missing");
            return;
        }
        const lang = languageSelect ? languageSelect.value : "javascript";
        runtimeLoadedForLang[lang] = false;
        destroyRunnerIframe();
        hideRecoveryBar();
        setRunnerBanner("Isolated runner iframe restarted. Your code and custom tests are preserved.", "secondary");
        mountRunnerForLanguage(lang, true);
    }

    function showStorageNotice(message, variant = "warning") {
        if (!tcStorageNoticeEl) return;
        if (!message) {
            tcStorageNoticeEl.classList.add("d-none");
            tcStorageNoticeEl.textContent = "";
            return;
        }
        tcStorageNoticeEl.className = `alert alert-${variant} py-1 px-2 small mb-2`;
        tcStorageNoticeEl.textContent = message;
    }

    function updateCompatNotice() {
        const lang = languageSelect ? languageSelect.value : "javascript";
        if (compatTextEl && LANGUAGE_COMPATIBILITY_MESSAGES[lang]) {
            compatTextEl.textContent = LANGUAGE_COMPATIBILITY_MESSAGES[lang];
        }
    }

    function setRunControlsBusy(busy) {
        if (runBtn) {
            runBtn.disabled = busy || !RUNNER_ORIGIN;
            runBtn.classList.toggle("d-none", busy);
        }
        if (stopBtn) {
            stopBtn.classList.toggle("d-none", !busy);
            stopBtn.disabled = !busy;
        }
        if (tcRunAllBtn) {
            tcRunAllBtn.disabled = busy || !RUNNER_ORIGIN || testCases.length === 0;
        }
        if (tcStopBtn) {
            tcStopBtn.classList.toggle("d-none", !isBatchRunning);
            tcStopBtn.disabled = !isBatchRunning;
        }
        if (tcAddBtn) {
            const atCap = testCases.length >= PRACTICE_LIMITS.maxTestCasesPerProblem;
            tcAddBtn.disabled = busy || atCap;
            tcAddBtn.title = atCap
                ? `Maximum ${PRACTICE_LIMITS.maxTestCasesPerProblem} combined tests reached (${curatedTests.length} curated + ${customTests.length} custom).`
                : "Add a custom test case";
        }
        if (tcListEl) {
            tcListEl.querySelectorAll(".tc-item-action").forEach((btn) => {
                btn.disabled = busy;
            });
        }
    }

    function clearParentWatchdog() {
        if (parentWatchdogId !== null) {
            clearTimeout(parentWatchdogId);
            parentWatchdogId = null;
        }
    }

    function saveLocalPracticeOnly(entry) {
        try {
            window.sessionStorage.setItem(LOCAL_PRACTICE_STORAGE_KEY, JSON.stringify({
                ...entry,
                localPracticeOnly: true,
                serverVerified: false,
                savedAt: Date.now(),
            }));
        } catch (_) {}
    }

    function settleActiveJob(resultObj) {
        if (activeJobResolver) {
            const resolver = activeJobResolver;
            activeJobResolver = null;
            resolver(resultObj);
        }
    }

    function destroyRunnerIframe() {
        clearParentWatchdog();
        const hadJob = Boolean(activeJobId);
        activeJobId = null;
        initJobId = null;
        pendingRequestAfterReady = null;
        iframeReady = false;
        if (hadJob) {
            settleActiveJob({
                type: "RUN_CANCEL",
                status: "CANCELLED",
                stdout: "",
                stderr: "Isolated runner iframe restarted.",
                durationMs: 0,
            });
        }
        if (activeIframe && activeIframe.parentNode) {
            activeIframe.parentNode.removeChild(activeIframe);
        }
        if (activeFrameLang && activeFrameLang !== "javascript") {
            runtimeLoadedForLang[activeFrameLang] = false;
        }
        activeIframe = null;
        activeFrameLang = null;
        isBatchRunning = false;
        batchAbortRequested = false;
        if (tcProgressWrapEl) tcProgressWrapEl.classList.add("d-none");
        setRunControlsBusy(false);
    }

    function mountRunnerForLanguage(lang, triggerLazyInit = true) {
        if (!RUNNER_ORIGIN || !frameHost || !RUNNER_PAGES[lang]) {
            setRunnerStatus("Browser code execution is currently unavailable. You can still explore problems and hints.", false);
            showRecoveryBar("origin_missing", { language: lang });
            return;
        }
        if (activeIframe && activeFrameLang === lang) {
            return;
        }

        destroyRunnerIframe();
        activeFrameLang = lang;
        iframeReady = false;

        const iframe = document.createElement("iframe");
        iframe.className = "runner-iframe";
        iframe.title = `Isolated ${lang} browser execution runner`;
        iframe.setAttribute("sandbox", "allow-scripts allow-same-origin");
        iframe.setAttribute("referrerpolicy", "no-referrer");
        iframe.src = `${RUNNER_ORIGIN}${RUNNER_PAGES[lang]}?parentOrigin=${encodeURIComponent(window.location.origin)}`;
        activeIframe = iframe;
        frameHost.appendChild(iframe);

        setRunnerStatus(
            lang === "javascript"
                ? "Connecting to JavaScript Web Worker..."
                : `Connecting to isolated ${lang} runner...`,
            true
        );

        if (triggerLazyInit && lang !== "javascript") {
            initJobId = generateJobId();
        }
    }

    function postToRunner(payload) {
        if (!activeIframe || !activeIframe.contentWindow || !RUNNER_ORIGIN) return false;
        activeIframe.contentWindow.postMessage(
            {
                protocolVersion: PROTOCOL_VERSION,
                ...payload,
            },
            RUNNER_ORIGIN
        );
        return true;
    }

    function sendInitRuntime(lang) {
        if (!iframeReady || activeFrameLang !== lang || runtimeLoadedForLang[lang]) return;
        const jobId = initJobId || generateJobId();
        initJobId = jobId;
        setRunnerStatus(`Loading self-hosted ${lang} runtime...`, true);
        postToRunner({
            type: "INIT_RUNTIME",
            jobId,
            language: lang,
        });
    }

    function executeOnceInRunner(lang, code, stdin, { updateConsole = false, isolateGlobal = false } = {}) {
        return new Promise((resolve) => {
            if (!RUNNER_ORIGIN) {
                resolve({
                    type: "RUN_ERROR",
                    status: "INTERNAL_ERROR",
                    errorCode: "RUNNER_DISABLED",
                    message: "Browser execution runner is not configured.",
                    stderr: "Browser execution runner is not configured.",
                    stdout: "",
                    durationMs: 0,
                });
                return;
            }
            if (activeJobId) {
                resolve({
                    type: "RUN_ERROR",
                    status: "INTERNAL_ERROR",
                    errorCode: "BUSY",
                    message: "Another execution is already in progress.",
                    stderr: "Another execution is already in progress.",
                    stdout: "",
                    durationMs: 0,
                });
                return;
            }

            const jobId = generateJobId();
            activeJobId = jobId;
            const waitingForActiveInit = Boolean(
                initJobId && activeFrameLang === lang && !runtimeLoadedForLang[lang]
            );
            if (!waitingForActiveInit) {
                initJobId = null;
            }

            if (updateConsole) {
                setRunnerBanner("");
                if (stdoutEl) stdoutEl.textContent = "";
                if (stderrEl) stderrEl.textContent = "";
                if (stdoutMetaEl) stdoutMetaEl.textContent = "";
                if (stderrMetaEl) stderrMetaEl.textContent = "";
                if (durationEl) durationEl.textContent = "Duration: running...";
                if (practiceBadgeEl) practiceBadgeEl.classList.add("d-none");
            }

            setRunControlsBusy(true);
            setRunnerStatus(
                waitingForActiveInit
                    ? `Waiting for self-hosted ${lang} runtime to finish initializing...`
                    : `Starting ${lang} locally in browser...`,
                true
            );

            const req = {
                type: "RUN_REQUEST",
                jobId,
                language: lang,
                code,
                stdin,
                timeoutMs: TIMEOUTS_MS[lang] || 3000,
                maxStdoutBytes: MAX_STDOUT_BYTES,
                maxStderrBytes: MAX_STDERR_BYTES,
            };
            if (lang === "cpp") {
                req.maxWasmMemoryBytes = CPP_MAX_MEMORY_BYTES;
            }
            if (lang === "javascript" && isolateGlobal) {
                req.isolateGlobal = true;
            }

            activeJobResolver = resolve;

            clearParentWatchdog();
            parentWatchdogId = setTimeout(() => {
                if (activeJobId !== jobId) return;
                const timeoutRes = {
                    type: "RUN_ERROR",
                    jobId,
                    language: lang,
                    status: "INTERNAL_ERROR",
                    errorCode: "WATCHDOG_TIMEOUT",
                    message: "Execution runner became unresponsive and was restarted.",
                    stderr: "Execution runner became unresponsive and was restarted.",
                    stdout: "",
                    durationMs: 85000,
                };
                activeJobResolver = null;
                destroyRunnerIframe();
                if (updateConsole) {
                    setRunnerBanner(timeoutRes.message, "danger");
                    setRunnerStatus("Runner reset after watchdog timeout.", false);
                    showRecoveryBar("watchdog_timeout", { language: lang });
                }
                resolve(timeoutRes);
            }, 85000);

            if (waitingForActiveInit) {
                // Keep the in-flight INIT_RUNTIME alive instead of colliding with BUSY.
                pendingRequestAfterReady = req;
            } else if (iframeReady && activeFrameLang === lang) {
                postToRunner(req);
            } else {
                pendingRequestAfterReady = req;
                mountRunnerForLanguage(lang, false);
            }
        });
    }

    async function startSingleConsoleRun(lang, code, stdin) {
        const res = await executeOnceInRunner(lang, code, stdin, { updateConsole: true, isolateGlobal: false });
        if (!res) return;

        if (res.type === "RUN_COMPLETED") {
            const compileMs = Number(res.compileMs || 0);
            const runMs = Number(res.runMs || 0);
            const totalMs = Number(res.durationMs || 0);
            if (durationEl) {
                const cacheNote = res.cachedCompile ? " (cached compile)" : "";
                durationEl.textContent = compileMs >= 1
                    ? `Compile: ${Math.round(compileMs)} ms${cacheNote} | Run: ${Math.round(runMs)} ms | Total: ${Math.round(totalMs)} ms`
                    : `Run: ${Math.round(runMs)} ms${cacheNote} | Total: ${Math.round(totalMs)} ms`;
            }
            if (practiceBadgeEl) {
                practiceBadgeEl.classList.remove("d-none");
                practiceBadgeEl.textContent = "Browser-local output — Not Server-Verified";
            }
            if (stdoutEl) stdoutEl.textContent = String(res.stdout || "");
            if (stderrEl) stderrEl.textContent = String(res.stderr || "");
            if (stdoutMetaEl) {
                const dropped = Number(res.stdoutDroppedBytes || 0);
                stdoutMetaEl.textContent = dropped > 0
                    ? `${res.stdoutBytes} B (truncated, +${dropped} B dropped)`
                    : (res.stdoutBytes ? `${res.stdoutBytes} B` : "");
            }
            if (stderrMetaEl) {
                const dropped = Number(res.stderrDroppedBytes || 0);
                stderrMetaEl.textContent = dropped > 0
                    ? `${res.stderrBytes} B (truncated, +${dropped} B dropped)`
                    : (res.stderrBytes ? `${res.stderrBytes} B` : "");
            }

            if (res.status === "OUTPUT_LIMIT_EXCEEDED" || res.truncated) {
                setRunnerBanner(
                    `Output limit reached (${MAX_STDOUT_BYTES.toLocaleString()} bytes per stream). Execution stopped and remaining output was truncated.`,
                    "warning"
                );
                setRunnerStatus("Finished — output limit exceeded.", false);
                announceStatus("Local run stopped: output limit exceeded.");
            } else if (res.status === "COMPILATION_ERROR") {
                setRunnerBanner("Did not compile — solution was not executed. Check the Errors / Diagnostics panel.", "danger");
                setRunnerStatus("Compilation error.", false);
                announceStatus("Compilation error. Solution was not executed.");
            } else if (res.status === "RUNTIME_ERROR") {
                setRunnerBanner(`Program exited with runtime error (exit code ${res.exitCode ?? "unknown"}).`, "danger");
                setRunnerStatus("Runtime error.", false);
                announceStatus("Local run ended with a runtime error.");
            } else if (res.status === "OK") {
                setRunnerBanner("");
                setRunnerStatus("Execution completed locally (exit 0).", false);
                announceStatus("Local run completed with exit code 0.");
            } else {
                setRunnerBanner(`Finished with status: ${res.status}.`, "warning");
                setRunnerStatus(`Status: ${res.status}.`, false);
                announceStatus(`Local run finished with status ${res.status}.`);
            }

            saveLocalPracticeOnly({
                language: res.language,
                status: res.status,
                compileMs,
                runMs,
                durationMs: totalMs,
                truncated: Boolean(res.truncated),
            });
        } else if (res.type === "RUN_TIMEOUT") {
            setRunnerBanner(
                res.message || `Execution timed out after ${res.timeoutMs} ms. Worker terminated.`,
                "warning"
            );
            setRunnerStatus(`Timed out (${res.phase || "execution"}).`, false);
            showRecoveryBar(res.phase === "compile" ? "compile_timeout" : "exec_timeout", { language: res.language });
            if (durationEl) durationEl.textContent = `Duration: timed out (${Math.round(res.durationMs || 0)} ms)`;
        } else if (res.type === "RUN_CANCEL") {
            setRunnerBanner("Execution cancelled and worker stopped.", "secondary");
            setRunnerStatus("Cancelled.", false);
            showRecoveryBar("cancelled", { language: res.language });
            if (durationEl) durationEl.textContent = `Duration: cancelled (${Math.round(res.durationMs || 0)} ms)`;
        } else if (res.type === "RUN_ERROR") {
            const errMsg = res.message || res.stderr || "Runner error.";
            if (stderrEl) stderrEl.textContent = String(errMsg);
            setRunnerBanner(errMsg, "danger");
            setRunnerStatus(`Error (${res.errorCode || "RUNNER_ERROR"}).`, false);
            const kind = res.errorCode === "RUNTIME_INIT_ERROR"
                ? "init_failure"
                : (res.errorCode === "WORKER_CRASH"
                    ? "worker_crash"
                    : (res.errorCode === "WATCHDOG_TIMEOUT" ? "watchdog_timeout" : "generic"));
            showRecoveryBar(kind, { language: res.language });
        }
    }

    function stopActiveRun() {
        batchAbortRequested = true;
        if (!activeJobId || !activeFrameLang) {
            isBatchRunning = false;
            if (tcProgressWrapEl) tcProgressWrapEl.classList.add("d-none");
            setRunControlsBusy(false);
            return;
        }
        const jobId = activeJobId;
        const lang = activeFrameLang;
        const cancelTargetId = (pendingRequestAfterReady && initJobId) ? initJobId : jobId;
        pendingRequestAfterReady = null;
        setRunnerStatus("Stopping execution...", true);
        postToRunner({
            type: "RUN_CANCEL",
            jobId: cancelTargetId,
            language: lang,
        });
        clearParentWatchdog();
        parentWatchdogId = setTimeout(() => {
            if (activeJobId !== jobId) return;
            const res = {
                type: "RUN_CANCEL",
                jobId,
                language: lang,
                status: "CANCELLED",
                stdout: "",
                stderr: "Execution cancelled (isolated runner frame terminated).",
                durationMs: 0,
            };
            destroyRunnerIframe();
            settleActiveJob(res);
            setRunnerBanner("Execution cancelled (isolated runner frame terminated).", "secondary");
            setRunnerStatus("Runner stopped and reset.", false);
            mountRunnerForLanguage(lang, false);
        }, 1200);
    }

    window.addEventListener("message", (event) => {
        if (!RUNNER_ORIGIN || !activeIframe) return;
        if (event.origin !== RUNNER_ORIGIN) return;
        if (event.source !== activeIframe.contentWindow) return;

        const msg = event.data;
        if (!msg || typeof msg !== "object" || Array.isArray(msg)) return;
        if (msg.protocolVersion !== PROTOCOL_VERSION) return;
        if (!ALLOWED_INBOUND_TYPES.has(msg.type)) return;
        if (msg.language !== activeFrameLang) return;

        if (msg.type === "RUNNER_READY") {
            iframeReady = true;
            if (msg.runtimeReady) {
                runtimeLoadedForLang[msg.language] = true;
                if (msg.jobId && msg.jobId === initJobId) initJobId = null;
                setRunnerStatus(`${msg.runtimeVersion || msg.language} ready (local, self-hosted).`, false);
            } else {
                setRunnerStatus(`${msg.language} runner connected (lazy runtime loads on selection/run).`, false);
            }
            if (pendingRequestAfterReady && pendingRequestAfterReady.language === msg.language) {
                const req = pendingRequestAfterReady;
                pendingRequestAfterReady = null;
                postToRunner(req);
            } else if (!msg.runtimeReady && initJobId && msg.language !== "javascript") {
                sendInitRuntime(msg.language);
            }
            return;
        }

        const matchesActive = Boolean(activeJobId && msg.jobId === activeJobId);
        const matchesInit = Boolean(initJobId && msg.jobId === initJobId);
        if (!matchesActive && !matchesInit) return;

        if (msg.type === "RUN_STARTED") {
            const labelMap = {
                loading_runtime: `Downloading/initializing self-hosted ${msg.language} runtime...`,
                compiling: `Compiling ${msg.language} in browser...`,
                running: `Executing ${msg.language} locally...`,
            };
            setRunnerStatus(labelMap[msg.stage] || `Running ${msg.language}...`, true);
            return;
        }

        if (msg.type === "RUN_OUTPUT" && matchesActive) {
            return;
        }

        if (msg.type === "RUN_COMPLETED" && matchesActive) {
            clearParentWatchdog();
            activeJobId = null;
            runtimeLoadedForLang[msg.language] = true;
            if (!isBatchRunning) setRunControlsBusy(false);
            settleActiveJob(msg);
            return;
        }

        if (msg.type === "RUN_TIMEOUT") {
            clearParentWatchdog();
            if (matchesInit) {
                initJobId = null;
                runtimeLoadedForLang[msg.language] = false;
                pendingRequestAfterReady = null;
                setRunnerBanner(msg.message || "Runtime loading timed out.", "warning");
                setRunnerStatus("Runtime load timed out.", false);
                showRecoveryBar("init_failure", { language: msg.language });
                if (activeJobId) {
                    activeJobId = null;
                    if (!isBatchRunning) setRunControlsBusy(false);
                    settleActiveJob({
                        ...msg,
                        type: "RUN_ERROR",
                        errorCode: "RUNTIME_INIT_TIMEOUT",
                        stderr: msg.message || "Runtime loading timed out.",
                    });
                }
                return;
            }
            activeJobId = null;
            if (msg.language !== "java" || msg.phase === "compile") {
                runtimeLoadedForLang[msg.language] = false;
            }
            if (!isBatchRunning) setRunControlsBusy(false);
            settleActiveJob(msg);
            return;
        }

        if (msg.type === "RUN_CANCEL" && (matchesActive || (matchesInit && activeJobId))) {
            clearParentWatchdog();
            if (matchesInit) initJobId = null;
            pendingRequestAfterReady = null;
            activeJobId = null;
            if (!isBatchRunning) setRunControlsBusy(false);
            settleActiveJob(msg);
            return;
        }

        if (msg.type === "RUN_ERROR") {
            clearParentWatchdog();
            if (matchesInit) {
                initJobId = null;
                pendingRequestAfterReady = null;
                const isBusy = msg.errorCode === "BUSY";
                if (!isBusy) runtimeLoadedForLang[msg.language] = false;
                const errMsg = isBusy
                    ? "Runtime is busy completing another operation. Please retry shortly."
                    : (msg.message || msg.stderr || "Runner error.");
                if (stderrEl) stderrEl.textContent = String(errMsg);
                setRunnerBanner(errMsg, isBusy ? "warning" : "danger");
                setRunnerStatus(
                    isBusy ? "Runtime busy — retry in a moment." : `Error (${msg.errorCode || "RUNNER_ERROR"}).`,
                    false
                );
                if (!isBusy) showRecoveryBar("init_failure", { language: msg.language });
                if (activeJobId) {
                    activeJobId = null;
                    if (!isBatchRunning) setRunControlsBusy(false);
                    settleActiveJob({ ...msg, message: errMsg, stderr: errMsg });
                }
                return;
            }
            activeJobId = null;
            if (!isBatchRunning) setRunControlsBusy(false);
            settleActiveJob(msg);
        }
    });

    // -----------------------------------------------------------------------
    // Custom Local Test-Case Manager & Deterministic Evaluation (Phase 5D-C)
    // -----------------------------------------------------------------------

    function updateFloatOptionVisibility() {
        const isFloat = tcModeSelect && tcModeSelect.value === "floating_point";
        document.querySelectorAll(".tc-float-opts").forEach((el) => {
            el.classList.toggle("d-none", !isFloat);
        });
    }

    function openTestEditor(existing = null) {
        if (!tcEditorCardEl) return;
        editingTestCaseId = existing ? existing.testCaseId : null;
        if (tcEditorTitleEl) {
            tcEditorTitleEl.textContent = existing ? "Edit Custom Test Case" : "Add Custom Test Case";
        }
        if (tcNameInput) tcNameInput.value = existing ? existing.name : "";
        if (tcModeSelect) tcModeSelect.value = existing ? existing.comparisonMode : "normalized_lines";
        if (tcAbsTolInput) {
            tcAbsTolInput.value = existing?.comparatorOptions?.absTol ?? DEFAULT_FLOAT_ABS_TOL;
        }
        if (tcRelTolInput) {
            tcRelTolInput.value = existing?.comparatorOptions?.relTol ?? DEFAULT_FLOAT_REL_TOL;
        }
        if (tcDescInput) tcDescInput.value = existing?.description || "";
        if (tcStdinInput) tcStdinInput.value = existing ? existing.stdin : "";
        if (tcExpectedInput) tcExpectedInput.value = existing ? existing.expectedStdout : "";
        if (tcEditorErrorEl) {
            tcEditorErrorEl.classList.add("d-none");
            tcEditorErrorEl.textContent = "";
        }
        updateFloatOptionVisibility();
        tcEditorCardEl.classList.remove("d-none");
        if (tcNameInput) tcNameInput.focus();
    }

    function closeTestEditor() {
        editingTestCaseId = null;
        if (tcEditorCardEl) tcEditorCardEl.classList.add("d-none");
        if (tcEditorErrorEl) {
            tcEditorErrorEl.classList.add("d-none");
            tcEditorErrorEl.textContent = "";
        }
    }

    function persistCurrentTests() {
        if (!currentProblemKey) return;
        const userOnly = customTests.filter((item) => !isCuratedTestCase(item));
        const saved = saveProblemTests(safeLocalStorage(), currentProblemKey, userOnly);
        if (!saved.ok) {
            showStorageNotice(saved.message || "Unable to save custom test cases locally.", "warning");
        } else {
            showStorageNotice("");
        }
    }

    function rebuildCombinedTestCases() {
        const merged = mergeCuratedAndCustomTests(curatedTests, customTests);
        curatedTests = merged.curated;
        customTests = merged.custom;
        testCases = merged.combined;
    }

    function renderPracticeHistory() {
        if (!tcHistoryListEl) return;
        tcHistoryListEl.replaceChildren();
        if (!currentProblemKey) {
            tcHistoryListEl.textContent = "History appears after generating a problem and running local tests.";
            return;
        }
        const loaded = loadPracticeHistory(safeLocalStorage(), currentProblemKey);
        if (!loaded.ok) {
            tcHistoryListEl.textContent = "Browser local storage is unavailable.";
            return;
        }
        if (!loaded.entries.length) {
            tcHistoryListEl.textContent = "No local practice runs recorded for this problem yet.";
            return;
        }
        const items = [...loaded.entries].reverse();
        items.forEach((entry) => {
            const formatted = formatPracticeHistoryEntry(entry);
            if (!formatted) return;
            const row = document.createElement("div");
            row.className = "tc-history-row d-flex flex-wrap justify-content-between gap-2 font-monospace";
            const dt = new Date(entry.savedAt).toLocaleTimeString();
            const left = document.createElement("span");
            left.textContent = `${dt} · ${entry.language} · ${formatted.summaryText}`;
            const right = document.createElement("span");
            right.className = "text-secondary";
            right.textContent = formatted.durationText;
            row.appendChild(left);
            row.appendChild(right);
            tcHistoryListEl.appendChild(row);
        });
    }

    function renderSummaryCard() {
        if (!tcSummaryCardEl || !tcSummaryPctEl || !tcSummaryMetricsEl) return;
        const orderedResults = testCases
            .map((tc) => testResultsById[tc.testCaseId])
            .filter(Boolean);
        if (!orderedResults.length) {
            tcSummaryCardEl.classList.add("d-none");
            return;
        }
        const summary = computePracticeSummary(orderedResults, testCases.length);
        const display = formatPracticeSummaryDisplay(summary);
        tcSummaryCardEl.classList.remove("d-none");
        tcSummaryPctEl.textContent = display.badgeText;
        let summaryTone = "coding-summary-neutral";
        if (String(display.badgeVariant || "").includes("bg-success")) summaryTone = "coding-summary-pass";
        else if (String(display.badgeVariant || "").includes("bg-warning")) summaryTone = "coding-summary-partial";
        tcSummaryPctEl.className = `coding-summary-badge font-monospace ${summaryTone}`;
        tcSummaryMetricsEl.replaceChildren();
        display.metrics.forEach((m) => {
            const span = document.createElement("span");
            span.textContent = m;
            tcSummaryMetricsEl.appendChild(span);
        });
    }

    function renderTestCases() {
        if (tabCountEl) {
            tabCountEl.textContent = `${testCases.length}/${PRACTICE_LIMITS.maxTestCasesPerProblem}`;
        }
        if (tcEmptyStateEl) {
            tcEmptyStateEl.classList.toggle("d-none", testCases.length > 0);
        }
        if (!tcListEl) return;
        tcListEl.replaceChildren();

        testCases.forEach((tc) => {
            const isCurated = isCuratedTestCase(tc);
            const res = testResultsById[tc.testCaseId] || null;
            const card = document.createElement("div");
            card.className = isCurated ? "tc-card tc-card-curated" : "tc-card";
            card.setAttribute("role", "listitem");
            card.dataset.testCaseId = tc.testCaseId;

            const header = document.createElement("div");
            header.className = "tc-card-header";

            const titleWrap = document.createElement("div");
            titleWrap.className = "d-flex flex-wrap align-items-center gap-2";
            const nameEl = document.createElement("strong");
            nameEl.className = "small";
            nameEl.textContent = tc.name;
            titleWrap.appendChild(nameEl);

            const provBadge = document.createElement("span");
            provBadge.className = isCurated
                ? "ui-evidence ui-evidence-verified ui-evidence-compact"
                : "ui-evidence ui-evidence-candidate ui-evidence-compact";
            provBadge.textContent = isCurated ? "Curated Public Test" : "My Custom Test";
            provBadge.title = tc.provenance;
            titleWrap.appendChild(provBadge);

            const modeBadge = document.createElement("span");
            modeBadge.className = "coding-meta-chip";
            modeBadge.textContent = MODE_LABELS[tc.comparisonMode] || tc.comparisonMode;
            titleWrap.appendChild(modeBadge);

            if (res) {
                const stBadge = document.createElement("span");
                stBadge.className = `tc-status-badge tc-status-${res.status}`;
                stBadge.textContent = res.status;
                titleWrap.appendChild(stBadge);

                const durSpan = document.createElement("span");
                durSpan.className = "small text-secondary font-monospace";
                durSpan.textContent = `${Math.round(res.durationMs)} ms` + (res.cachedCompile ? " (cached compile)" : "");
                titleWrap.appendChild(durSpan);
            }

            const actions = document.createElement("div");
            actions.className = "d-flex flex-wrap gap-1";

            const runOneBtn = document.createElement("button");
            runOneBtn.type = "button";
            runOneBtn.className = "ui-btn ui-btn-secondary ui-btn-sm tc-item-action";
            runOneBtn.textContent = "Run";
            runOneBtn.disabled = !RUNNER_ORIGIN || Boolean(activeJobId) || isBatchRunning;
            runOneBtn.addEventListener("click", () => runSingleTestCase(tc.testCaseId));
            actions.appendChild(runOneBtn);

            if (isCurated) {
                const dupCuratedBtn = document.createElement("button");
                dupCuratedBtn.type = "button";
                dupCuratedBtn.className = "ui-btn ui-btn-ghost ui-btn-sm tc-item-action";
                dupCuratedBtn.textContent = "Duplicate to Custom";
                dupCuratedBtn.disabled = Boolean(activeJobId) || isBatchRunning || testCases.length >= PRACTICE_LIMITS.maxTestCasesPerProblem;
                dupCuratedBtn.addEventListener("click", () => {
                    if (testCases.length >= PRACTICE_LIMITS.maxTestCasesPerProblem) {
                        showStorageNotice(`Maximum ${PRACTICE_LIMITS.maxTestCasesPerProblem} combined test cases allowed per problem.`, "warning");
                        return;
                    }
                    const copy = duplicateCuratedAsCustom(tc);
                    if (!copy) return;
                    customTests.push(copy);
                    rebuildCombinedTestCases();
                    persistCurrentTests();
                    renderTestCases();
                });
                actions.appendChild(dupCuratedBtn);
            } else {
                const editBtn = document.createElement("button");
                editBtn.type = "button";
                editBtn.className = "ui-btn ui-btn-secondary ui-btn-sm tc-item-action";
                editBtn.textContent = "Edit";
                editBtn.disabled = Boolean(activeJobId) || isBatchRunning;
                editBtn.addEventListener("click", () => openTestEditor(tc));
                actions.appendChild(editBtn);

                const dupBtn = document.createElement("button");
                dupBtn.type = "button";
                dupBtn.className = "ui-btn ui-btn-secondary ui-btn-sm tc-item-action";
                dupBtn.textContent = "Duplicate";
                dupBtn.disabled = Boolean(activeJobId) || isBatchRunning || testCases.length >= PRACTICE_LIMITS.maxTestCasesPerProblem;
                dupBtn.addEventListener("click", () => {
                    if (testCases.length >= PRACTICE_LIMITS.maxTestCasesPerProblem) return;
                    const copy = {
                        ...tc,
                        testCaseId: generateTestCaseId(),
                        name: `${tc.name} (Copy)`.slice(0, PRACTICE_LIMITS.maxNameChars),
                        provenance: "user_defined",
                    };
                    customTests.push(copy);
                    rebuildCombinedTestCases();
                    persistCurrentTests();
                    renderTestCases();
                });
                actions.appendChild(dupBtn);

                const delBtn = document.createElement("button");
                delBtn.type = "button";
                delBtn.className = "ui-btn ui-btn-danger-outline ui-btn-sm tc-item-action";
                delBtn.textContent = "Delete";
                delBtn.disabled = Boolean(activeJobId) || isBatchRunning;
                delBtn.addEventListener("click", () => {
                    customTests = customTests.filter((item) => item.testCaseId !== tc.testCaseId);
                    delete testResultsById[tc.testCaseId];
                    rebuildCombinedTestCases();
                    persistCurrentTests();
                    renderTestCases();
                });
                actions.appendChild(delBtn);
            }

            header.appendChild(titleWrap);
            header.appendChild(actions);
            card.appendChild(header);

            if (tc.description) {
                const descEl = document.createElement("div");
                descEl.className = "small text-secondary mt-1";
                descEl.textContent = tc.description;
                card.appendChild(descEl);
            }

            if (res) {
                const details = document.createElement("details");
                details.className = "mt-2";
                details.open = res.status !== "PASSED";
                const sumEl = document.createElement("summary");
                sumEl.className = "small text-secondary tc-history-summary";
                sumEl.textContent = res.status === "PASSED"
                    ? "View output details"
                    : (res.firstDifference?.summary || `Inspect ${res.status} details`);
                details.appendChild(sumEl);

                const body = document.createElement("div");
                body.className = "row g-2 mt-1";

                if (res.firstDifference) {
                    const diffCol = document.createElement("div");
                    diffCol.className = "col-12";
                    const diffBox = document.createElement("div");
                    diffBox.className = "tc-diff-box coding-warning-text font-monospace";
                    diffBox.textContent = `First difference: ${res.firstDifference.summary}\nExpected: ${res.firstDifference.expectedPreview}\nActual:   ${res.firstDifference.actualPreview}`;
                    diffCol.appendChild(diffBox);
                    body.appendChild(diffCol);
                }

                const expCol = document.createElement("div");
                expCol.className = "col-md-6";
                const expLbl = document.createElement("div");
                expLbl.className = "small text-secondary mb-1";
                expLbl.textContent = `Expected stdout (${utf8ByteLength(res.expectedStdout)} B)`;
                const expPre = document.createElement("pre");
                expPre.className = "tc-diff-box font-monospace mb-0";
                expPre.textContent = res.expectedStdout === "" ? "<empty>" : res.expectedStdout;
                expCol.appendChild(expLbl);
                expCol.appendChild(expPre);
                body.appendChild(expCol);

                const actCol = document.createElement("div");
                actCol.className = "col-md-6";
                const actLbl = document.createElement("div");
                actLbl.className = "small text-secondary mb-1";
                actLbl.textContent = `Actual stdout (${utf8ByteLength(res.actualStdout)} B)${res.truncated ? " — TRUNCATED" : ""}`;
                const actPre = document.createElement("pre");
                actPre.className = "tc-diff-box font-monospace mb-0";
                actPre.textContent = res.actualStdout === "" ? "<empty>" : res.actualStdout;
                actCol.appendChild(actLbl);
                actCol.appendChild(actPre);
                body.appendChild(actCol);

                if (res.stderr) {
                    const errCol = document.createElement("div");
                    errCol.className = "col-12";
                    const errLbl = document.createElement("div");
                    errLbl.className = "small text-danger mb-1";
                    errLbl.textContent = "stderr / compiler diagnostics";
                    const errPre = document.createElement("pre");
                    errPre.className = "tc-diff-box runner-stderr-box font-monospace mb-0";
                    errPre.textContent = res.stderr;
                    errCol.appendChild(errLbl);
                    errCol.appendChild(errPre);
                    body.appendChild(errCol);
                }

                details.appendChild(body);
                card.appendChild(details);
            }

            tcListEl.appendChild(card);
        });

        renderSummaryCard();
        setRunControlsBusy(Boolean(activeJobId) || isBatchRunning);
    }

    function restoreSavedTestsForCurrentProblem() {
        if (!currentProblemKey) return;
        const loaded = loadProblemTests(safeLocalStorage(), currentProblemKey);
        if (!loaded.ok) {
            showStorageNotice(`Local storage unavailable (${loaded.message}). Custom tests work in memory for this session.`, "warning");
            customTests = [];
            rebuildCombinedTestCases();
            testResultsById = {};
            renderTestCases();
            renderPracticeHistory();
            return;
        }
        customTests = loaded.cases.filter((item) => !isCuratedTestCase(item));
        rebuildCombinedTestCases();
        testResultsById = {};
        if (loaded.reset) {
            showStorageNotice(loaded.message, "warning");
        } else {
            showStorageNotice("");
        }
        renderTestCases();
        renderPracticeHistory();
    }

    function validateCodeForExecution() {
        const code = codeEditor.value;
        if (!RUNNER_ORIGIN) {
            setRunnerBanner("Browser execution runner is not configured.", "warning");
            showRecoveryBar("origin_missing", { language: languageSelect ? languageSelect.value : "javascript" });
            return null;
        }
        if (!code.trim()) {
            setRunnerBanner("Please write some code before running.", "warning");
            if (codeEditor) codeEditor.focus();
            return null;
        }
        if (code.length > MAX_CODE_CHARS) {
            setRunnerBanner(`Code exceeds ${MAX_CODE_CHARS} characters.`, "danger");
            return null;
        }
        return code;
    }

    async function runSingleTestCase(testCaseId) {
        const tc = testCases.find((item) => item.testCaseId === testCaseId);
        if (!tc) return;
        const code = validateCodeForExecution();
        if (code === null) return;
        const lang = languageSelect ? languageSelect.value : "javascript";
        isBatchRunning = true;
        batchAbortRequested = false;
        setRunControlsBusy(true);
        try {
            const rawRes = await executeOnceInRunner(lang, code, tc.stdin, {
                updateConsole: false,
                isolateGlobal: lang === "javascript",
            });
            testResultsById[tc.testCaseId] = classifyTestResult(rawRes, tc);
            const st = testResultsById[tc.testCaseId].status;
            if (st === "TIME_LIMIT_EXCEEDED") showRecoveryBar("exec_timeout", { language: lang });
            else if (st === "CANCELLED") showRecoveryBar("cancelled", { language: lang });
            else if (st === "INTERNAL_ERROR") showRecoveryBar("worker_crash", { language: lang });
            setRunnerStatus(`Test "${tc.name}": ${st}.`, false);
            setGuidedStep("review");
        } finally {
            isBatchRunning = false;
            batchAbortRequested = false;
            renderTestCases();
        }
    }

    async function runAllTestCases() {
        if (!testCases.length) {
            setRunnerBanner("Add at least one custom test case first.", "info");
            return;
        }
        const code = validateCodeForExecution();
        if (code === null) return;
        if (activeJobId || isBatchRunning) return;

        const lang = languageSelect ? languageSelect.value : "javascript";
        isBatchRunning = true;
        batchAbortRequested = false;
        testResultsById = {};
        setRunnerBanner("");
        hideRecoveryBar();
        setGuidedStep("test");
        if (tcProgressWrapEl) tcProgressWrapEl.classList.remove("d-none");
        renderTestCases();

        const snapshot = [...testCases];
        let completed = 0;

        try {
            for (let i = 0; i < snapshot.length; i++) {
                const tc = snapshot[i];
                if (batchAbortRequested) break;
                if (tcProgressTextEl) tcProgressTextEl.textContent = `Running "${tc.name}"...`;
                if (tcProgressCountEl) tcProgressCountEl.textContent = `${i + 1} / ${snapshot.length}`;
                if (tcProgressBarEl) {
                    const pct = Math.round((i / snapshot.length) * 100);
                    tcProgressBarEl.style.width = `${pct}%`;
                    tcProgressBarEl.setAttribute("aria-valuenow", String(pct));
                }

                const rawRes = await executeOnceInRunner(lang, code, tc.stdin, {
                    updateConsole: false,
                    isolateGlobal: lang === "javascript",
                });
                testResultsById[tc.testCaseId] = classifyTestResult(rawRes, tc);
                completed++;
                renderTestCases();

                if (batchAbortRequested || testResultsById[tc.testCaseId].status === "CANCELLED") {
                    break;
                }
            }

            if (tcProgressBarEl) {
                const pct = Math.round((completed / snapshot.length) * 100);
                tcProgressBarEl.style.width = `${pct}%`;
                tcProgressBarEl.setAttribute("aria-valuenow", String(pct));
            }
            if (tcProgressTextEl) {
                tcProgressTextEl.textContent = batchAbortRequested
                    ? `Stopped after ${completed} of ${snapshot.length} test(s).`
                    : `Finished ${completed} of ${snapshot.length} local test(s).`;
            }

            const ordered = snapshot.map((tc) => testResultsById[tc.testCaseId]).filter(Boolean);
            const summary = computePracticeSummary(ordered, snapshot.length);
            if (currentProblemKey && ordered.length > 0) {
                appendPracticeHistory(safeLocalStorage(), currentProblemKey, lang, summary);
                renderPracticeHistory();
            }
            const display = formatPracticeSummaryDisplay(summary);
            if (!summary.isComplete) {
                showRecoveryBar(summary.completed === 0 && summary.cancelled > 0 ? "cancelled" : "partial_batch", { language: lang });
            } else {
                hideRecoveryBar();
            }
            setGuidedStep("review");
            const summaryMsg = summary.isComplete
                ? `Local practice complete: ${summary.passed}/${summary.completed} passed (${summary.percentage}%).`
                : (display.statusLabel === "Cancelled"
                    ? `${display.statusLabel}: ${display.badgeText}.`
                    : `${display.badgeText}.`);
            setRunnerStatus(summaryMsg, false);
            announceStatus(summaryMsg);
        } finally {
            isBatchRunning = false;
            batchAbortRequested = false;
            renderTestCases();
        }
    }

    if (tcModeSelect) tcModeSelect.addEventListener("change", updateFloatOptionVisibility);
    if (tcAddBtn) tcAddBtn.addEventListener("click", () => openTestEditor(null));
    if (tcCancelEditBtn) tcCancelEditBtn.addEventListener("click", closeTestEditor);
    if (tcRunAllBtn) tcRunAllBtn.addEventListener("click", runAllTestCases);
    if (tcStopBtn) tcStopBtn.addEventListener("click", stopActiveRun);
    if (tcClearResultsBtn) {
        tcClearResultsBtn.addEventListener("click", () => {
            testResultsById = {};
            if (tcProgressWrapEl) tcProgressWrapEl.classList.add("d-none");
            renderTestCases();
        });
    }
    if (tcRestoreBtn) {
        tcRestoreBtn.addEventListener("click", () => {
            restoreSavedTestsForCurrentProblem();
            setRunnerStatus("Custom test cases reloaded from browser storage.", false);
            announceStatus("Custom test cases reloaded from browser storage.");
        });
    }
    if (tcSaveBtn) {
        tcSaveBtn.addEventListener("click", () => {
            const mode = tcModeSelect ? tcModeSelect.value : "normalized_lines";
            const candidate = {
                schemaVersion: PRACTICE_SCHEMA_VERSION,
                testCaseId: editingTestCaseId || generateTestCaseId(),
                name: tcNameInput ? tcNameInput.value : "",
                stdin: tcStdinInput ? tcStdinInput.value : "",
                expectedStdout: tcExpectedInput ? tcExpectedInput.value : "",
                comparisonMode: mode,
                provenance: "user_defined",
            };
            const desc = tcDescInput ? tcDescInput.value.trim() : "";
            if (desc) candidate.description = desc;
            if (mode === "floating_point") {
                candidate.comparatorOptions = {
                    absTol: Number(tcAbsTolInput?.value),
                    relTol: Number(tcRelTolInput?.value),
                };
            }
            const check = validateTestCase(candidate);
            if (!check.ok) {
                if (tcEditorErrorEl) {
                    tcEditorErrorEl.textContent = check.message;
                    tcEditorErrorEl.classList.remove("d-none");
                }
                return;
            }
            if (!editingTestCaseId && testCases.length >= PRACTICE_LIMITS.maxTestCasesPerProblem) {
                if (tcEditorErrorEl) {
                    tcEditorErrorEl.textContent = `Maximum ${PRACTICE_LIMITS.maxTestCasesPerProblem} test cases allowed per problem.`;
                    tcEditorErrorEl.classList.remove("d-none");
                }
                return;
            }
            if (editingTestCaseId) {
                const idx = customTests.findIndex((item) => item.testCaseId === editingTestCaseId);
                if (idx >= 0) customTests[idx] = check.value;
                delete testResultsById[editingTestCaseId];
            } else {
                customTests.push(check.value);
            }
            rebuildCombinedTestCases();
            persistCurrentTests();
            closeTestEditor();
            renderTestCases();
        });
    }

    // D5: Opt-in Tab indentation (default OFF so Tab navigates normally); Escape exits indentation mode.
    codeEditor.addEventListener("input", () => {
        setGuidedStep("attempt");
        scheduleLocalDraftSave();
    });
    if (stdinEl) stdinEl.addEventListener("input", scheduleLocalDraftSave);
    if (tabIndentToggleEl) {
        tabIndentToggleEl.addEventListener("change", () => {
            updateShortcutHint();
            announceStatus(
                tabIndentToggleEl.checked
                    ? "Tab indentation enabled. Press Escape in the editor to exit indentation mode."
                    : "Tab indentation disabled. Tab now moves focus normally."
            );
        });
    }
    if (tabConsoleBtn) tabConsoleBtn.addEventListener("shown.bs.tab", updateShortcutHint);
    if (tabTestsBtn) tabTestsBtn.addEventListener("shown.bs.tab", updateShortcutHint);
    mobilePaneBtns.forEach((btn) => {
        btn.addEventListener("click", () => setMobilePane(btn.dataset.targetPane));
    });
    codeEditor.addEventListener("keydown", function (e) {
        if (e.key === "Escape" && tabIndentToggleEl && tabIndentToggleEl.checked) {
            e.preventDefault();
            e.stopPropagation();
            tabIndentToggleEl.checked = false;
            updateShortcutHint();
            announceStatus("Exited indentation mode. Tab now moves focus out of the editor.");
            return;
        }
        if (e.key === "Tab" && tabIndentToggleEl && tabIndentToggleEl.checked) {
            e.preventDefault();
            const start = this.selectionStart;
            const end = this.selectionEnd;
            this.value = this.value.substring(0, start) + "    " + this.value.substring(end);
            this.selectionStart = this.selectionEnd = start + 4;
            scheduleLocalDraftSave();
        } else if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
            e.preventDefault();
            if (!RUNNER_ORIGIN || activeJobId || isBatchRunning) return;
            const testsTabActive = tabTestsBtn && tabTestsBtn.classList.contains("active");
            if (testsTabActive && testCases.length > 0) runAllTestCases();
            else if (runBtn && !runBtn.disabled) runBtn.click();
        }
    });
    updateShortcutHint();

    document.addEventListener("keydown", (e) => {
        if (e.key !== "Escape") return;
        if (tcEditorCardEl && !tcEditorCardEl.classList.contains("d-none")) {
            closeTestEditor();
        } else if (pbPreviewPanelEl && !pbPreviewPanelEl.classList.contains("d-none")) {
            pbPreviewPanelEl.classList.add("d-none");
        }
    });

    if (revealNextHintBtn) {
        revealNextHintBtn.addEventListener("click", () => {
            hintStepper = revealNextHint(hintStepper);
            setGuidedStep("hints");
            renderHints();
            announceStatus(`Hint ${hintStepper.revealedCount} of ${hintStepper.totalCount} revealed.`);
        });
    }
    if (resetHintsBtn) {
        resetHintsBtn.addEventListener("click", () => {
            hintStepper = resetHints(hintStepper);
            renderHints();
        });
    }
    if (recoveryRestartBtn) recoveryRestartBtn.addEventListener("click", restartRunnerSafely);
    if (recoveryDismissBtn) recoveryDismissBtn.addEventListener("click", hideRecoveryBar);

    if (languageSelect) {
        languageSelect.addEventListener("change", () => {
            updateCompatNotice();
            const nextLang = languageSelect.value;
            // Only auto-swap starter template when editor is untouched/empty (never overwrite user code!).
            if (activeCuratedProblem && (codeEditor.value === "" || codeEditor.value === lastLoadedStarterCode)) {
                const nextStarter = activeCuratedProblem.starter_code?.[nextLang] || STARTER_TEMPLATES[nextLang] || "";
                codeEditor.value = nextStarter;
                lastLoadedStarterCode = nextStarter;
            }
            scheduleLocalDraftSave();
            if (activeJobId || isBatchRunning) {
                stopActiveRun();
            }
            if (workspaceVisible && RUNNER_ORIGIN) {
                mountRunnerForLanguage(nextLang, true);
            }
        });
    }

    if (loadStarterBtn) {
        loadStarterBtn.addEventListener("click", () => {
            const lang = languageSelect ? languageSelect.value : "javascript";
            const curatedStarter = activeCuratedProblem?.starter_code?.[lang];
            const chosen = curatedStarter || STARTER_TEMPLATES[lang] || "";
            if (chosen) {
                codeEditor.value = chosen;
                lastLoadedStarterCode = chosen;
                scheduleLocalDraftSave();
            }
        });
    }

    if (runBtn) {
        runBtn.addEventListener("click", () => {
            const code = validateCodeForExecution();
            if (code === null) return;
            const stdin = stdinEl ? stdinEl.value : "";
            if (stdin.length > MAX_STDIN_CHARS) {
                setRunnerBanner(`Input exceeds ${MAX_STDIN_CHARS} characters.`, "danger");
                return;
            }
            const lang = languageSelect ? languageSelect.value : "javascript";
            startSingleConsoleRun(lang, code, stdin);
        });
    }

    if (stopBtn) {
        stopBtn.addEventListener("click", stopActiveRun);
    }

    if (resetRunnerBtn) {
        resetRunnerBtn.addEventListener("click", restartRunnerSafely);
    }

    updateCompatNotice();

    // Generate Problem
    setupForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        clearSetupError();
        clearSubmitError();
        if (timerElapsedNoticeEl) timerElapsedNoticeEl.classList.add("d-none");
        setButtonLoading(generateBtn, "Generating...");
        generateBtn.disabled = true;

        const payload = {
            role: document.getElementById("code-role").value,
            difficulty: document.getElementById("code-diff").value,
        };

        try {
            const res = await fetch("/api/coding/generate", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": document.querySelector('meta[name="csrf-token"]').getAttribute("content"),
                },
                body: JSON.stringify(payload),
            });
            const data = await window.parseJsonSafe(res);

            if (res.ok && data.status === "success") {
                activeCuratedProblem = null;
                curatedTests = [];
                customTests = [];
                testCases = [];
                testResultsById = {};
                lastLoadedStarterCode = "";
                codeEditor.value = "";
                setRunnerBanner("");
                hideRecoveryBar();
                if (stdoutEl) stdoutEl.textContent = "";
                if (stderrEl) stderrEl.textContent = "";
                if (stdoutMetaEl) stdoutMetaEl.textContent = "";
                if (stderrMetaEl) stderrMetaEl.textContent = "";
                if (durationEl) durationEl.textContent = "Duration: —";
                if (practiceBadgeEl) practiceBadgeEl.classList.add("d-none");
                if (tcProgressWrapEl) tcProgressWrapEl.classList.add("d-none");
                if (draftSaveIndicatorEl) draftSaveIndicatorEl.textContent = "";

                populateWorkspace(data.data, data.provenance || "ai_generated");
                currentProblemKey = sanitizeProblemKey(data.data.problem_id) || `session_${generateTestCaseId()}`;
                restoreSavedTestsForCurrentProblem();
                setGuidedStep("understand");

                codingSetupEl.classList.add("d-none");
                workspaceEl.classList.remove("d-none");
                workspaceEl.classList.add("d-flex");
                setMobilePane("editor");
                workspaceVisible = true;
                updateCompatNotice();
                updateShortcutHint();

                if (RUNNER_ORIGIN) {
                    mountRunnerForLanguage(languageSelect ? languageSelect.value : "javascript", true);
                }

                let parsedMins = parseInt(data.data.expected_time, 10);
                if (isNaN(parsedMins) || parsedMins <= 0) {
                    parsedMins = 20;
                }
                startTimer(parsedMins * 60);
                const probHeading = document.getElementById("problem-title");
                if (probHeading) probHeading.focus();
            } else if (res.status === 403 && data.redirect) {
                window.location.href = data.redirect;
                return;
            } else {
                showSetupError(data.message || "Failed to generate challenge. Any previous valid challenge was preserved.");
                generateBtn.textContent = "Generate Personal Challenge";
                generateBtn.disabled = false;
            }
        } catch (err) {
            showSetupError("Network error generating challenge. Please try again. Any previous valid challenge was preserved.");
            generateBtn.textContent = "Generate Personal Challenge";
            generateBtn.disabled = false;
        }
    });

    async function submitSolution() {
        if (isSubmittingCode) return;
        clearSubmitError();
        const code = codeEditor.value.trim();
        if (!code) {
            showSubmitError("Please write some code before submitting for AI static review.", codeEditor);
            return;
        }

        if (activeJobId || isBatchRunning) {
            stopActiveRun();
        }

        isSubmittingCode = true;
        if (timerIntervalId !== null) {
            clearInterval(timerIntervalId);
            timerIntervalId = null;
        }
        setButtonLoading(submitBtn, "Reviewing solution...");
        submitBtn.disabled = true;

        try {
            // Explicitly send ONLY code and language — never browser-local practice results.
            const res = await fetch("/api/coding/submit", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": document.querySelector('meta[name="csrf-token"]').getAttribute("content"),
                },
                body: JSON.stringify({
                    code: code,
                    language: languageSelect ? languageSelect.value : "python",
                }),
            });
            const data = await window.parseJsonSafe(res);

            if (res.ok && data.status === "success") {
                window.location.href = data.redirect;
            } else if (res.status === 403 && data.redirect) {
                window.location.href = data.redirect;
                return;
            } else {
                showSubmitError((data.message || "Failed to review code.") + " Your code was preserved so you can retry.");
                submitBtn.textContent = "Submit Solution for AI Review";
                submitBtn.disabled = false;
                isSubmittingCode = false;
            }
        } catch (err) {
            showSubmitError("Network error submitting code. Your code was preserved so you can retry.");
            submitBtn.textContent = "Submit Solution for AI Review";
            submitBtn.disabled = false;
            isSubmittingCode = false;
        }
    }

    submitBtn.addEventListener("click", () => submitSolution());

    function populateWorkspace(prob, provenance = "ai_generated") {
        activeProblemTitle = prob.title || "";
        activeProblemProvenance = provenance || "ai_generated";
        document.getElementById("problem-title").textContent = prob.title;
        const bodyText = prob.statement || prob.problem || "";
        document.getElementById("prob-desc").textContent = bodyText;
        document.getElementById("prob-diff").textContent = prob.difficulty;
        document.getElementById("prob-time").textContent = prob.expected_time;

        if (problemProvenanceBadgeEl) {
            if (provenance === "curated_verified") {
                problemProvenanceBadgeEl.className = "ui-evidence ui-evidence-verified ui-evidence-compact";
                problemProvenanceBadgeEl.setAttribute("data-evidence-state", "verified");
                problemProvenanceBadgeEl.textContent = `Curated — Spec Verified v${prob.problem_version || "1.0.0"}`;
            } else if (provenance === "fallback") {
                problemProvenanceBadgeEl.className = "ui-evidence ui-evidence-unassessed ui-evidence-compact";
                problemProvenanceBadgeEl.setAttribute("data-evidence-state", "unassessed");
                problemProvenanceBadgeEl.textContent = "Provisional Fallback";
            } else {
                problemProvenanceBadgeEl.className = "ui-evidence ui-evidence-ai ui-evidence-compact";
                problemProvenanceBadgeEl.setAttribute("data-evidence-state", "ai");
                problemProvenanceBadgeEl.textContent = "AI-Generated — Unverified";
            }
        }

        if (probTopicsEl) {
            probTopicsEl.replaceChildren();
            (prob.topics || []).forEach((t) => {
                const badge = document.createElement("span");
                badge.className = "coding-meta-chip";
                badge.textContent = String(t);
                probTopicsEl.appendChild(badge);
            });
        }

        if (probComplexityEl) {
            if (prob.expected_time_complexity || prob.expected_space_complexity) {
                probComplexityEl.textContent = `Target: Time ${prob.expected_time_complexity || "—"} | Space ${prob.expected_space_complexity || "—"}`;
            } else {
                probComplexityEl.textContent = "";
            }
        }

        if (probComplexityCardEl && probComplexityTargetsEl && probComplexityExplanationEl) {
            if (prob.expected_time_complexity || prob.expected_space_complexity || prob.complexity_explanation) {
                probComplexityTargetsEl.textContent = `Expected Time: ${prob.expected_time_complexity || "—"}  |  Expected Space: ${prob.expected_space_complexity || "—"}`;
                probComplexityExplanationEl.textContent = prob.complexity_explanation || "Complexity guidance is for learning and is evaluated separately from local browser pass/fail checks.";
                probComplexityCardEl.classList.remove("d-none");
            } else {
                probComplexityCardEl.classList.add("d-none");
                probComplexityTargetsEl.textContent = "";
                probComplexityExplanationEl.textContent = "";
            }
        }

        if (probIoFormatsEl && probInputFormatEl && probOutputFormatEl) {
            if (prob.input_format || prob.output_format) {
                probIoFormatsEl.classList.remove("d-none");
                probInputFormatEl.textContent = prob.input_format || "";
                probOutputFormatEl.textContent = prob.output_format || "";
            } else {
                probIoFormatsEl.classList.add("d-none");
                probInputFormatEl.textContent = "";
                probOutputFormatEl.textContent = "";
            }
        }

        const examples = Array.isArray(prob.examples) ? prob.examples : [];
        const formattedExamples = examples.map((ex, idx) => {
            if (typeof ex === "string") return ex;
            const inp = ex.input === "" ? "<empty>" : String(ex.input ?? "");
            const out = ex.output === "" ? "<empty>" : String(ex.output ?? "");
            return `Example ${idx + 1}:\nInput:\n${inp}\nOutput:\n${out}\nExplanation: ${ex.explanation || ""}`;
        });
        document.getElementById("prob-examples").textContent = formattedExamples.join("\n\n");

        const constraintsList = document.getElementById("prob-constraints");
        constraintsList.replaceChildren();
        (prob.constraints || []).forEach((c) => {
            const li = document.createElement("li");
            li.textContent = String(c);
            constraintsList.appendChild(li);
        });

        // Progressive staged hints: always reset to 0 revealed on every problem load!
        hintStepper = createHintStepperState(prob.hints || []);
        renderHints();
    }

    // -----------------------------------------------------------------------
    // Curated Problem Bank Catalogue, Caching & Selection (Phase 5E)
    // -----------------------------------------------------------------------

    function setPbBanner(message, variant = "info") {
        if (!pbStatusBannerEl) return;
        if (!message) {
            pbStatusBannerEl.classList.add("d-none");
            pbStatusBannerEl.textContent = "";
            return;
        }
        pbStatusBannerEl.className = `ui-alert ui-alert-${mapAlertTone(variant)} mb-3`;
        pbStatusBannerEl.textContent = message;
    }

    function readJsonCache(key) {
        const st = safeLocalStorage();
        if (!st) return null;
        try {
            const raw = st.getItem(key);
            return raw ? JSON.parse(raw) : null;
        } catch (_) {
            return null;
        }
    }

    function writeJsonCache(key, value) {
        const st = safeLocalStorage();
        if (!st) return;
        try {
            st.setItem(key, JSON.stringify(value));
        } catch (_) {}
    }

    function getLocalPracticeBadgeText(problemId) {
        const loaded = loadPracticeHistory(safeLocalStorage(), problemId);
        if (!loaded.ok || !loaded.entries.length) return null;
        const latest = loaded.entries[loaded.entries.length - 1];
        const fmt = formatPracticeHistoryEntry(latest);
        if (!fmt) return null;
        const s = fmt.summary;
        if (s.isComplete && s.passed === s.total) {
            return { text: `Local practice: ${s.passed}/${s.total} passed`, cls: "coding-meta-chip pb-diff-Easy" };
        }
        if (s.completed > 0) {
            return { text: `Local practice: ${s.passed}/${s.completed} (${s.isComplete ? "complete" : "partial"})`, cls: "coding-meta-chip pb-diff-Medium" };
        }
        return { text: "Local practice attempted", cls: "coding-meta-chip" };
    }

    function populateFilterOptions(data) {
        if (pbFilterTopic && pbFilterTopic.options.length <= 1) {
            (data.available_topics || []).forEach((t) => {
                const opt = document.createElement("option");
                opt.value = t;
                opt.textContent = t;
                pbFilterTopic.appendChild(opt);
            });
        }
        if (pbFilterRole && pbFilterRole.options.length <= 1) {
            (data.available_roles || []).forEach((r) => {
                const opt = document.createElement("option");
                opt.value = r;
                opt.textContent = r;
                pbFilterRole.appendChild(opt);
            });
        }
    }

    function renderProblemCards() {
        if (!pbGridEl) return;
        pbGridEl.replaceChildren();
        const all = catalogueData && Array.isArray(catalogueData.problems) ? catalogueData.problems : [];
        const q = (pbSearchInput?.value || "").trim().toLowerCase();
        const diff = pbFilterDiff?.value || "";
        const topic = (pbFilterTopic?.value || "").toLowerCase();
        const role = pbFilterRole?.value || "";

        const filtered = all.filter((p) => {
            if (diff && p.difficulty !== diff) return false;
            if (role && !(p.role_tags || []).includes(role)) return false;
            if (topic && !(p.topics || []).some((t) => String(t).toLowerCase() === topic)) return false;
            if (q) {
                const hay = [p.title, p.problem_id, ...(p.topics || []), ...(p.skills || [])].join(" ").toLowerCase();
                if (!hay.includes(q)) return false;
            }
            return true;
        });

        if (pbCatalogueMetaEl && catalogueData) {
            pbCatalogueMetaEl.textContent = `Catalogue v${catalogueData.catalogue_version || "1"} · ${filtered.length}/${all.length} Spec Verified`;
        }
        if (pbEmptyStateEl) {
            pbEmptyStateEl.classList.toggle("d-none", filtered.length > 0);
        }

        filtered.forEach((p) => {
            const col = document.createElement("div");
            col.className = "col-xl-4 col-md-6";
            col.setAttribute("role", "listitem");

            const card = document.createElement("div");
            card.className = "pb-card h-100 p-3 d-flex flex-column";
            card.dataset.problemId = p.problem_id;

            const top = document.createElement("div");
            top.className = "d-flex justify-content-between align-items-start gap-2 mb-2";
            const title = document.createElement("h3");
            title.className = "h6 fw-bold mb-0";
            title.textContent = p.title;
            const dBadge = document.createElement("span");
            dBadge.className = `coding-meta-chip pb-diff-${p.difficulty}`;
            dBadge.textContent = p.difficulty;
            top.appendChild(title);
            top.appendChild(dBadge);
            card.appendChild(top);

            const badges = document.createElement("div");
            badges.className = "d-flex flex-wrap gap-1 mb-2";
            const verBadge = document.createElement("span");
            verBadge.className = "ui-evidence ui-evidence-verified ui-evidence-compact";
            verBadge.textContent = "Spec Verified";
            badges.appendChild(verBadge);

            (p.topics || []).forEach((t) => {
                const tb = document.createElement("span");
                tb.className = "coding-meta-chip";
                tb.textContent = t;
                badges.appendChild(tb);
            });

            const practiceInfo = getLocalPracticeBadgeText(p.problem_id);
            if (practiceInfo) {
                const pb = document.createElement("span");
                pb.className = practiceInfo.cls;
                pb.textContent = practiceInfo.text;
                badges.appendChild(pb);
            }
            card.appendChild(badges);

            // D6: Only show role/skill recommendation when genuine resume/role context exists.
            if (HAS_RESUME_ANALYSIS && p.recommendation_reason) {
                const recEl = document.createElement("div");
                recEl.className = "small text-secondary mb-2";
                recEl.textContent = p.recommendation_reason;
                card.appendChild(recEl);
            }

            const meta = document.createElement("div");
            meta.className = "small text-secondary font-monospace mt-auto mb-2";
            meta.textContent = `${p.public_test_count} public tests · ${p.expected_time_complexity} · ${p.expected_time}`;
            card.appendChild(meta);

            const btns = document.createElement("div");
            btns.className = "d-flex gap-2";
            const prevBtn = document.createElement("button");
            prevBtn.type = "button";
            prevBtn.className = "ui-btn ui-btn-secondary ui-btn-sm flex-grow-1 pb-preview-btn";
            prevBtn.textContent = "Preview";
            prevBtn.addEventListener("click", () => previewCuratedProblem(p.problem_id, p.problem_version));

            const startBtn = document.createElement("button");
            startBtn.type = "button";
            startBtn.className = "ui-btn ui-btn-primary ui-btn-sm flex-grow-1 pb-start-btn";
            startBtn.textContent = "Start Problem";
            startBtn.addEventListener("click", () => selectCuratedProblem(p.problem_id));

            btns.appendChild(prevBtn);
            btns.appendChild(startBtn);
            card.appendChild(btns);

            col.appendChild(card);
            pbGridEl.appendChild(col);
        });
    }

    function getCachedProblemDetail(problemId, problemVersion) {
        const cache = readJsonCache(PB_DETAIL_CACHE_KEY);
        if (!cache || typeof cache !== "object") return null;
        const key = `${problemId}@${problemVersion || ""}`;
        if (cache[key]) return cache[key];
        const fallbackKey = Object.keys(cache).find((k) => k.startsWith(`${problemId}@`));
        return fallbackKey ? cache[fallbackKey] : null;
    }

    function setCachedProblemDetail(prob) {
        if (!prob || !prob.problem_id || !prob.problem_version) return;
        const cache = readJsonCache(PB_DETAIL_CACHE_KEY) || {};
        cache[`${prob.problem_id}@${prob.problem_version}`] = prob;
        const keys = Object.keys(cache);
        while (keys.length > PB_MAX_CACHED_DETAILS) {
            delete cache[keys.shift()];
        }
        writeJsonCache(PB_DETAIL_CACHE_KEY, cache);
    }

    function showPreviewPanel(prob) {
        if (!pbPreviewPanelEl || !prob) return;
        previewedProblemId = prob.problem_id;
        pbPrevTitleEl.textContent = prob.title;
        pbPrevDiffEl.textContent = prob.difficulty;
        pbPrevTimeEl.textContent = prob.expected_time;
        pbPrevStatementEl.textContent = prob.statement;
        pbPrevInputEl.textContent = prob.input_format;
        pbPrevOutputEl.textContent = prob.output_format;
        pbPrevComplexityEl.textContent = `Time: ${prob.expected_time_complexity} · Space: ${prob.expected_space_complexity} · Languages: ${(prob.supported_languages || []).join(", ")}`;
        pbPrevTopicsEl.replaceChildren();
        (prob.topics || []).forEach((t) => {
            const b = document.createElement("span");
            b.className = "coding-meta-chip";
            b.textContent = t;
            pbPrevTopicsEl.appendChild(b);
        });
        pbPrevConstraintsEl.replaceChildren();
        (prob.constraints || []).forEach((c) => {
            const li = document.createElement("li");
            li.textContent = c;
            pbPrevConstraintsEl.appendChild(li);
        });
        pbPrevExamplesEl.textContent = (prob.examples || []).map((ex, i) => {
            const inp = ex.input === "" ? "<empty>" : ex.input;
            const out = ex.output === "" ? "<empty>" : ex.output;
            return `Example ${i + 1}\nIn:\n${inp}\nOut:\n${out}\n${ex.explanation || ""}`;
        }).join("\n\n");
        pbPrevMetaEl.textContent = `Problem v${prob.problem_version} · Test Suite v${prob.test_suite_version} (${(prob.curated_public_tests || []).length} verified public tests)`;
        pbPreviewPanelEl.classList.remove("d-none");
        pbPreviewPanelEl.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }

    async function previewCuratedProblem(problemId, problemVersion) {
        const cached = getCachedProblemDetail(problemId, problemVersion);
        if (cached && (!problemVersion || cached.problem_version === problemVersion)) {
            showPreviewPanel(cached);
            return;
        }
        try {
            const res = await fetch(`/api/coding/problems/${encodeURIComponent(problemId)}`);
            const data = await window.parseJsonSafe(res);
            if (res.ok && data.status === "success" && data.data) {
                setCachedProblemDetail(data.data);
                showPreviewPanel(data.data);
            } else {
                setPbBanner(data.message || "Unable to load problem details.", "warning");
            }
        } catch (_) {
            if (cached) {
                setPbBanner("Offline mode: showing cached problem details.", "warning");
                showPreviewPanel(cached);
            } else {
                setPbBanner("Network error loading problem details (not cached offline).", "danger");
            }
        }
    }

    async function selectCuratedProblem(problemId, { restoreDraft = true } = {}) {
        if (isSelectingProblem) return;
        isSelectingProblem = true;
        document.querySelectorAll(".pb-start-btn, #pb-prev-start-btn, #pb-draft-resume-btn").forEach((b) => { b.disabled = true; });
        if (activeJobId || isBatchRunning) {
            stopActiveRun();
        }
        try {
            const res = await fetch(`/api/coding/problems/${encodeURIComponent(problemId)}/select`, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": document.querySelector('meta[name="csrf-token"]').getAttribute("content"),
                },
                body: JSON.stringify({}),
            });
            const data = await window.parseJsonSafe(res);
            if (res.status === 403 && data.redirect) {
                window.location.href = data.redirect;
                return;
            }
            if (!res.ok || data.status !== "success" || !data.data) {
                showSetupError(data.message || "Unable to open problem.");
                return;
            }
            clearSetupError();
            clearSubmitError();
            if (timerElapsedNoticeEl) timerElapsedNoticeEl.classList.add("d-none");
            const prob = data.data;
            setCachedProblemDetail(prob);
            activeCuratedProblem = prob;
            curatedTests = Array.isArray(prob.curated_public_tests) ? prob.curated_public_tests : [];
            customTests = [];
            testResultsById = {};
            setRunnerBanner("");
            hideRecoveryBar();
            if (stdoutEl) stdoutEl.textContent = "";
            if (stderrEl) stderrEl.textContent = "";
            if (stdoutMetaEl) stdoutMetaEl.textContent = "";
            if (stderrMetaEl) stderrMetaEl.textContent = "";
            if (durationEl) durationEl.textContent = "Duration: —";
            if (practiceBadgeEl) practiceBadgeEl.classList.add("d-none");
            if (stdinEl) stdinEl.value = "";
            if (tcProgressWrapEl) tcProgressWrapEl.classList.add("d-none");
            if (tcProgressBarEl) {
                tcProgressBarEl.style.width = "0%";
                tcProgressBarEl.setAttribute("aria-valuenow", "0");
            }

            let lang = languageSelect ? languageSelect.value : "javascript";
            const savedDraftRes = restoreDraft ? loadPracticeDraft(safeLocalStorage(), prob.problem_id) : { ok: false, draft: null };
            const draft = savedDraftRes.ok ? savedDraftRes.draft : null;
            const starter = prob.starter_code?.[lang] || STARTER_TEMPLATES[lang] || "";
            lastLoadedStarterCode = starter;

            if (draft && draft.code.trim().length > 0) {
                lang = draft.language;
                if (languageSelect) languageSelect.value = lang;
                codeEditor.value = draft.code;
                if (stdinEl) stdinEl.value = draft.stdin || "";
                lastLoadedStarterCode = prob.starter_code?.[lang] || STARTER_TEMPLATES[lang] || "";
                if (draftSaveIndicatorEl) draftSaveIndicatorEl.textContent = "Restored local draft (re-run tests)";
                setRunnerBanner("Restored your saved local draft. Past test results are not restored as passing — re-run tests to verify.", "info");
            } else {
                codeEditor.value = starter;
                if (draftSaveIndicatorEl) draftSaveIndicatorEl.textContent = "";
            }

            populateWorkspace(prob, "curated_verified");
            currentProblemKey = sanitizeProblemKey(prob.problem_id);
            restoreSavedTestsForCurrentProblem();
            setGuidedStep("understand");

            codingSetupEl.classList.add("d-none");
            workspaceEl.classList.remove("d-none");
            workspaceEl.classList.add("d-flex");
            setMobilePane("editor");
            workspaceVisible = true;
            updateCompatNotice();
            updateShortcutHint();
            if (pbPreviewPanelEl) pbPreviewPanelEl.classList.add("d-none");
            if (pbDraftRecoveryBannerEl) pbDraftRecoveryBannerEl.classList.add("d-none");

            if (RUNNER_ORIGIN) {
                mountRunnerForLanguage(lang, true);
            } else {
                showRecoveryBar("origin_missing", { language: lang });
            }

            let parsedMins = parseInt(prob.expected_time, 10);
            if (isNaN(parsedMins) || parsedMins <= 0) parsedMins = 20;
            startTimer(parsedMins * 60);
            const probHeading = document.getElementById("problem-title");
            if (probHeading) probHeading.focus();
        } catch (_) {
            showSetupError("Network error selecting curated problem. Please try again.");
        } finally {
            isSelectingProblem = false;
            document.querySelectorAll(".pb-start-btn, #pb-prev-start-btn, #pb-draft-resume-btn").forEach((b) => { b.disabled = false; });
        }
    }

    async function loadProblemBankCatalogue() {
        if (!pbGridEl) return;
        const cached = readJsonCache(PB_CATALOGUE_CACHE_KEY);
        if (cached && Array.isArray(cached.problems)) {
            catalogueData = cached;
            populateFilterOptions(cached);
            renderProblemCards();
            if (pbLoadingEl) pbLoadingEl.classList.add("d-none");
        }
        try {
            const res = await fetch("/api/coding/problems");
            const data = await window.parseJsonSafe(res);
            if (res.ok && data.status === "success" && Array.isArray(data.problems)) {
                catalogueData = data;
                writeJsonCache(PB_CATALOGUE_CACHE_KEY, data);
                populateFilterOptions(data);
                renderProblemCards();
                setPbBanner("");
            } else if (!cached) {
                setPbBanner(data.message || "Unable to load verified problem catalogue.", "warning");
            }
        } catch (_) {
            if (cached) {
                setPbBanner("Offline mode: showing cached verified problem catalogue metadata.", "warning");
            } else {
                setPbBanner("Unable to reach the problem catalogue. Check your connection and retry.", "danger");
            }
        } finally {
            if (pbLoadingEl) pbLoadingEl.classList.add("d-none");
        }
    }

    function clearCatalogueFilters() {
        if (pbSearchInput) pbSearchInput.value = "";
        if (pbFilterDiff) pbFilterDiff.value = "";
        if (pbFilterTopic) pbFilterTopic.value = "";
        if (pbFilterRole) pbFilterRole.value = "";
        renderProblemCards();
    }

    if (pbSearchInput) pbSearchInput.addEventListener("input", renderProblemCards);
    if (pbFilterDiff) pbFilterDiff.addEventListener("change", renderProblemCards);
    if (pbFilterTopic) pbFilterTopic.addEventListener("change", renderProblemCards);
    if (pbFilterRole) pbFilterRole.addEventListener("change", renderProblemCards);
    if (pbClearFiltersBtn) pbClearFiltersBtn.addEventListener("click", clearCatalogueFilters);
    if (pbShowAllBtn) pbShowAllBtn.addEventListener("click", clearCatalogueFilters);
    if (pbPrevCloseBtn) pbPrevCloseBtn.addEventListener("click", () => pbPreviewPanelEl?.classList.add("d-none"));
    if (pbPrevStartBtn) {
        pbPrevStartBtn.addEventListener("click", () => {
            if (previewedProblemId) selectCuratedProblem(previewedProblemId);
        });
    }
    if (pbDraftResumeBtn) {
        pbDraftResumeBtn.addEventListener("click", () => {
            if (resumableDraft) selectCuratedProblem(resumableDraft.problemId, { restoreDraft: true });
        });
    }
    if (pbDraftDiscardBtn) {
        pbDraftDiscardBtn.addEventListener("click", () => {
            if (resumableDraft) {
                deletePracticeDraft(safeLocalStorage(), resumableDraft.problemId);
                refreshDraftRecoveryBanner();
            }
        });
    }
    if (backToBankBtn) {
        backToBankBtn.addEventListener("click", () => {
            flushLocalDraftSave();
            if (timerIntervalId !== null) {
                clearInterval(timerIntervalId);
                timerIntervalId = null;
            }
            if (activeJobId || isBatchRunning) stopActiveRun();
            testResultsById = {};
            hideRecoveryBar();
            clearSubmitError();
            if (timerElapsedNoticeEl) timerElapsedNoticeEl.classList.add("d-none");
            workspaceVisible = false;
            workspaceEl.classList.add("d-none");
            workspaceEl.classList.remove("d-flex");
            codingSetupEl.classList.remove("d-none");
            refreshDraftRecoveryBanner();
            renderProblemCards();
            const setupHeading = document.getElementById("coding-setup-heading");
            if (setupHeading) {
                setupHeading.setAttribute("tabindex", "-1");
                setupHeading.focus();
            }
        });
    }

    refreshDraftRecoveryBanner();
    loadProblemBankCatalogue();

    // D1: Timer is strictly advisory — reaching 00:00 NEVER auto-submits code to AI.
    function startTimer(duration) {
        if (timerIntervalId !== null) {
            clearInterval(timerIntervalId);
        }
        if (timerElapsedNoticeEl) timerElapsedNoticeEl.classList.add("d-none");
        let timer = duration;
        let minutes;
        let seconds;
        const display = document.getElementById("timer");
        function renderTick() {
            minutes = parseInt(timer / 60, 10);
            seconds = parseInt(timer % 60, 10);
            minutes = minutes < 10 ? "0" + minutes : minutes;
            seconds = seconds < 10 ? "0" + seconds : seconds;
            display.textContent = minutes + ":" + seconds;
        }
        renderTick();
        timerIntervalId = setInterval(function () {
            if (--timer < 0) {
                clearInterval(timerIntervalId);
                timerIntervalId = null;
                display.textContent = "00:00";
                if (timerElapsedNoticeEl) timerElapsedNoticeEl.classList.remove("d-none");
                announceStatus("Estimated time elapsed — keep practicing or submit for AI review when ready.");
                return;
            }
            renderTick();
        }, 1000);
    }

    function handlePageExit() {
        flushLocalDraftSave();
        if (timerIntervalId !== null) {
            clearInterval(timerIntervalId);
            timerIntervalId = null;
        }
        destroyRunnerIframe();
    }
    window.addEventListener("pagehide", handlePageExit);
    window.addEventListener("beforeunload", handlePageExit);
});
