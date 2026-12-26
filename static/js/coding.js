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

    const LANGUAGE_COMPATIBILITY_MESSAGES = Object.freeze({
        javascript: "Runs in a browser JavaScript Worker. Node.js-specific modules such as fs, process, and require are not supported.",
        python: "Runs locally using Pyodide in the browser. Compatibility depends on available Python packages and browser runtime limitations.",
        cpp: "Runs using Clang compiled to WebAssembly/WASI Preview 1. Threads, sockets and some native system facilities are not supported.",
        java: "Runs using TeaVM-Javac with AceCompat. Common competitive-programming input patterns are supported, but this is a documented Java compatibility subset rather than a complete JDK.",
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
            // Fail closed: never mount allow-scripts + allow-same-origin against our own origin.
            if (parsed.origin === window.location.origin) return "";
            return parsed.origin;
        } catch (_) {
            return "";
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
    let pendingRequestAfterReady = null;
    let initJobId = null;
    let parentWatchdogId = null;
    let workspaceVisible = false;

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
        alertBannerEl.className = `alert alert-${variant} py-2 px-3 small mb-2`;
        alertBannerEl.textContent = message;
    }

    function updateCompatNotice() {
        const lang = languageSelect ? languageSelect.value : "python";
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
    }

    function clearParentWatchdog() {
        if (parentWatchdogId !== null) {
            clearTimeout(parentWatchdogId);
            parentWatchdogId = null;
        }
    }

    function saveLocalPracticeOnly(entry) {
        // Strictly browser-local practice record; NEVER sent to Flask or official scores.
        try {
            window.sessionStorage.setItem(LOCAL_PRACTICE_STORAGE_KEY, JSON.stringify({
                ...entry,
                localPracticeOnly: true,
                serverVerified: false,
                savedAt: Date.now(),
            }));
        } catch (_) {}
    }

    function destroyRunnerIframe() {
        clearParentWatchdog();
        activeJobId = null;
        initJobId = null;
        pendingRequestAfterReady = null;
        iframeReady = false;
        if (activeIframe && activeIframe.parentNode) {
            activeIframe.parentNode.removeChild(activeIframe);
        }
        activeIframe = null;
        activeFrameLang = null;
        setRunControlsBusy(false);
    }

    function mountRunnerForLanguage(lang, triggerLazyInit = true) {
        if (!RUNNER_ORIGIN || !frameHost || !RUNNER_PAGES[lang]) {
            setRunnerStatus("Browser runner unavailable (CODE_RUNNER_ORIGIN not configured or same-origin).", false);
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
        const src = `${RUNNER_ORIGIN}${RUNNER_PAGES[lang]}?parentOrigin=${encodeURIComponent(window.location.origin)}`;
        iframe.src = src;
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

    function startRunInRunner(lang, code, stdin) {
        const jobId = generateJobId();
        activeJobId = jobId;
        initJobId = null;
        setRunnerBanner("");
        if (stdoutEl) stdoutEl.textContent = "";
        if (stderrEl) stderrEl.textContent = "";
        if (stdoutMetaEl) stdoutMetaEl.textContent = "";
        if (stderrMetaEl) stderrMetaEl.textContent = "";
        if (durationEl) durationEl.textContent = "Duration: running...";
        if (practiceBadgeEl) practiceBadgeEl.classList.add("d-none");
        setRunControlsBusy(true);
        setRunnerStatus(`Starting ${lang} locally in browser...`, true);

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

        // Defense-in-depth parent watchdog in case iframe hangs (init + compile + exec + buffer)
        clearParentWatchdog();
        parentWatchdogId = setTimeout(() => {
            if (activeJobId !== jobId) return;
            destroyRunnerIframe();
            setRunnerBanner("Execution runner became unresponsive and was restarted. Please try again.", "danger");
            setRunnerStatus("Runner reset after watchdog timeout.", false);
        }, 85000);

        if (iframeReady && activeFrameLang === lang) {
            postToRunner(req);
        } else {
            pendingRequestAfterReady = req;
            mountRunnerForLanguage(lang, false);
        }
    }

    function stopActiveRun() {
        if (!activeJobId || !activeFrameLang) return;
        const jobId = activeJobId;
        const lang = activeFrameLang;
        setRunnerStatus("Stopping execution...", true);
        postToRunner({
            type: "RUN_CANCEL",
            jobId,
            language: lang,
        });
        // If runner does not acknowledge cancellation promptly, force-terminate iframe.
        clearParentWatchdog();
        parentWatchdogId = setTimeout(() => {
            if (activeJobId !== jobId) return;
            destroyRunnerIframe();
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

        // Strict stale-message rejection: must match active jobId or active initJobId.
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
            if (stdoutEl) stdoutEl.textContent = String(msg.stdout || "");
            if (stderrEl) stderrEl.textContent = String(msg.stderr || "");
            if (stdoutMetaEl) {
                stdoutMetaEl.textContent = msg.stdoutBytes ? `${msg.stdoutBytes} B` : "";
            }
            if (stderrMetaEl) {
                stderrMetaEl.textContent = msg.stderrBytes ? `${msg.stderrBytes} B` : "";
            }
            return;
        }

        if (msg.type === "RUN_COMPLETED" && matchesActive) {
            clearParentWatchdog();
            activeJobId = null;
            runtimeLoadedForLang[msg.language] = true;
            setRunControlsBusy(false);

            const compileMs = Number(msg.compileMs || 0);
            const runMs = Number(msg.runMs || 0);
            const totalMs = Number(msg.durationMs || 0);
            if (durationEl) {
                durationEl.textContent = compileMs >= 1
                    ? `Compile: ${Math.round(compileMs)} ms | Run: ${Math.round(runMs)} ms | Total: ${Math.round(totalMs)} ms`
                    : `Run: ${Math.round(runMs)} ms | Total: ${Math.round(totalMs)} ms`;
            }
            if (practiceBadgeEl) {
                practiceBadgeEl.classList.remove("d-none");
                practiceBadgeEl.textContent = "Local Practice Run (Not Server-Verified)";
            }

            if (stdoutEl) stdoutEl.textContent = String(msg.stdout || "");
            if (stderrEl) stderrEl.textContent = String(msg.stderr || "");
            if (stdoutMetaEl) {
                const dropped = Number(msg.stdoutDroppedBytes || 0);
                stdoutMetaEl.textContent = dropped > 0
                    ? `${msg.stdoutBytes} B (truncated, +${dropped} B dropped)`
                    : (msg.stdoutBytes ? `${msg.stdoutBytes} B` : "");
            }
            if (stderrMetaEl) {
                const dropped = Number(msg.stderrDroppedBytes || 0);
                stderrMetaEl.textContent = dropped > 0
                    ? `${msg.stderrBytes} B (truncated, +${dropped} B dropped)`
                    : (msg.stderrBytes ? `${msg.stderrBytes} B` : "");
            }

            if (msg.status === "OUTPUT_LIMIT_EXCEEDED" || msg.truncated) {
                setRunnerBanner(
                    `Output limit reached (${MAX_STDOUT_BYTES.toLocaleString()} bytes per stream). Execution stopped and remaining output was truncated.`,
                    "warning"
                );
                setRunnerStatus("Finished — output limit exceeded.", false);
            } else if (msg.status === "COMPILATION_ERROR") {
                setRunnerBanner("Compilation or syntax error. Check the Errors / Diagnostics panel.", "danger");
                setRunnerStatus("Compilation error.", false);
            } else if (msg.status === "RUNTIME_ERROR") {
                setRunnerBanner(`Program exited with runtime error (exit code ${msg.exitCode ?? "unknown"}).`, "danger");
                setRunnerStatus("Runtime error.", false);
            } else if (msg.status === "OK") {
                setRunnerBanner("");
                setRunnerStatus("Execution completed locally (exit 0).", false);
            } else {
                setRunnerBanner(`Finished with status: ${msg.status}.`, "warning");
                setRunnerStatus(`Status: ${msg.status}.`, false);
            }

            saveLocalPracticeOnly({
                language: msg.language,
                status: msg.status,
                compileMs,
                runMs,
                durationMs: totalMs,
                truncated: Boolean(msg.truncated),
            });
            return;
        }

        if (msg.type === "RUN_TIMEOUT") {
            clearParentWatchdog();
            if (matchesInit) {
                initJobId = null;
                setRunnerBanner(msg.message || "Runtime loading timed out.", "warning");
                setRunnerStatus("Runtime load timed out.", false);
                return;
            }
            activeJobId = null;
            setRunControlsBusy(false);
            if (msg.language !== "java" || msg.phase === "compile") {
                runtimeLoadedForLang[msg.language] = false;
            }
            setRunnerBanner(
                msg.message || `Execution timed out after ${msg.timeoutMs} ms. Worker terminated.`,
                "warning"
            );
            setRunnerStatus(`Timed out (${msg.phase || "execution"}).`, false);
            if (durationEl) durationEl.textContent = `Duration: timed out (${Math.round(msg.durationMs || 0)} ms)`;
            return;
        }

        if (msg.type === "RUN_CANCEL" && matchesActive) {
            clearParentWatchdog();
            activeJobId = null;
            setRunControlsBusy(false);
            setRunnerBanner("Execution cancelled and worker stopped.", "secondary");
            setRunnerStatus("Cancelled.", false);
            if (durationEl) durationEl.textContent = `Duration: cancelled (${Math.round(msg.durationMs || 0)} ms)`;
            return;
        }

        if (msg.type === "RUN_ERROR") {
            clearParentWatchdog();
            if (matchesInit) {
                initJobId = null;
                runtimeLoadedForLang[msg.language] = false;
            } else {
                activeJobId = null;
                setRunControlsBusy(false);
            }
            const errMsg = msg.message || msg.stderr || "Runner error.";
            if (stderrEl) stderrEl.textContent = String(errMsg);
            setRunnerBanner(errMsg, "danger");
            setRunnerStatus(`Error (${msg.errorCode || "RUNNER_ERROR"}).`, false);
        }
    });

    // Enable basic Tab key support in text area
    codeEditor.addEventListener("keydown", function (e) {
        if (e.key === "Tab") {
            e.preventDefault();
            const start = this.selectionStart;
            const end = this.selectionEnd;
            this.value = this.value.substring(0, start) + "    " + this.value.substring(end);
            this.selectionStart = this.selectionEnd = start + 4;
        }
    });

    if (languageSelect) {
        languageSelect.addEventListener("change", () => {
            updateCompatNotice();
            if (activeJobId) {
                stopActiveRun();
            }
            if (workspaceVisible && RUNNER_ORIGIN) {
                const lang = languageSelect.value;
                mountRunnerForLanguage(lang, true);
            }
        });
    }

    if (loadStarterBtn) {
        loadStarterBtn.addEventListener("click", () => {
            const lang = languageSelect ? languageSelect.value : "python";
            if (STARTER_TEMPLATES[lang]) {
                codeEditor.value = STARTER_TEMPLATES[lang];
            }
        });
    }

    if (runBtn) {
        runBtn.addEventListener("click", () => {
            if (!RUNNER_ORIGIN) {
                window.showToast("Browser execution runner is not configured.", "danger");
                return;
            }
            const code = codeEditor.value;
            if (!code.trim()) {
                window.showToast("Please write some code before running.", "danger");
                return;
            }
            if (code.length > MAX_CODE_CHARS) {
                window.showToast(`Code exceeds ${MAX_CODE_CHARS} characters.`, "danger");
                return;
            }
            const stdin = stdinEl ? stdinEl.value : "";
            if (stdin.length > MAX_STDIN_CHARS) {
                window.showToast(`Input exceeds ${MAX_STDIN_CHARS} characters.`, "danger");
                return;
            }
            const lang = languageSelect ? languageSelect.value : "python";
            startRunInRunner(lang, code, stdin);
        });
    }

    if (stopBtn) {
        stopBtn.addEventListener("click", stopActiveRun);
    }

    if (resetRunnerBtn) {
        resetRunnerBtn.addEventListener("click", () => {
            if (!RUNNER_ORIGIN) return;
            const lang = languageSelect ? languageSelect.value : "python";
            runtimeLoadedForLang[lang] = false;
            destroyRunnerIframe();
            setRunnerBanner("Isolated runner iframe restarted.", "secondary");
            mountRunnerForLanguage(lang, true);
        });
    }

    updateCompatNotice();

    // Generate Problem
    setupForm.addEventListener("submit", async (e) => {
        e.preventDefault();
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
                populateWorkspace(data.data);
                document.getElementById("coding-setup").classList.add("d-none");
                workspaceEl.classList.remove("d-none");
                workspaceEl.classList.add("d-flex");
                workspaceVisible = true;
                updateCompatNotice();

                // Lazy load only the currently selected language runtime.
                if (RUNNER_ORIGIN) {
                    mountRunnerForLanguage(languageSelect ? languageSelect.value : "python", true);
                }

                let parsedMins = parseInt(data.data.expected_time, 10);
                if (isNaN(parsedMins) || parsedMins <= 0) {
                    parsedMins = 20;
                }
                startTimer(parsedMins * 60);
            } else if (res.status === 403 && data.redirect) {
                window.location.href = data.redirect;
                return;
            } else {
                window.showToast("Error: " + (data.message || "Failed to generate challenge."));
                generateBtn.textContent = "Generate Personal Challenge";
                generateBtn.disabled = false;
            }
        } catch (err) {
            window.showToast("Network error generating challenge. Please try again.");
            generateBtn.textContent = "Generate Personal Challenge";
            generateBtn.disabled = false;
        }
    });

    async function submitSolution(isAutoSubmit = false) {
        if (isSubmittingCode) return;
        const code = codeEditor.value.trim();
        if (!code) {
            if (isAutoSubmit) {
                window.showToast("Time is up! Write your solution and submit when ready.", "primary");
            } else {
                window.showToast("Please write some code before submitting!", "danger");
            }
            return;
        }

        if (activeJobId) {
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
            // Explicitly send ONLY code and language — never browser-local run results.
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
                window.showToast("Error: " + (data.message || "Failed to review code."));
                submitBtn.textContent = "Submit Solution for AI Review";
                submitBtn.disabled = false;
                isSubmittingCode = false;
            }
        } catch (err) {
            window.showToast("Network error submitting code. Please try again.");
            submitBtn.textContent = "Submit Solution for AI Review";
            submitBtn.disabled = false;
            isSubmittingCode = false;
        }
    }

    // Submit code solution for AI-assisted static review (separate from Run Code)
    submitBtn.addEventListener("click", () => submitSolution(false));

    function populateWorkspace(prob) {
        document.getElementById("problem-title").textContent = prob.title;
        document.getElementById("prob-desc").textContent = prob.problem;
        document.getElementById("prob-diff").textContent = prob.difficulty;
        document.getElementById("prob-time").textContent = prob.expected_time;

        document.getElementById("prob-examples").textContent = prob.examples.join("\n\n");

        const constraintsList = document.getElementById("prob-constraints");
        constraintsList.replaceChildren();
        prob.constraints.forEach((c) => {
            const li = document.createElement("li");
            li.textContent = String(c);
            constraintsList.appendChild(li);
        });

        const hintsContainer = document.getElementById("prob-hints");
        hintsContainer.replaceChildren();
        prob.hints.forEach((h) => {
            const p = document.createElement("p");
            p.className = "mb-1";
            p.textContent = "- " + String(h);
            hintsContainer.appendChild(p);
        });
    }

    function startTimer(duration) {
        if (timerIntervalId !== null) {
            clearInterval(timerIntervalId);
        }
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
                if (codeEditor.value.trim()) {
                    window.showToast("Time is up! Auto-submitting your code...", "primary");
                }
                submitSolution(true);
                return;
            }
            renderTick();
        }, 1000);
    }

    window.addEventListener("beforeunload", () => {
        if (timerIntervalId !== null) {
            clearInterval(timerIntervalId);
            timerIntervalId = null;
        }
        destroyRunnerIframe();
    });
});
