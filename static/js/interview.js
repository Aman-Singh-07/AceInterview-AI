document.addEventListener("DOMContentLoaded", () => {
    const MAX_ANSWER_CHARS = 10000;
    const WARN_ANSWER_CHARS = 9000;

    const setupSection = document.getElementById("setup-section");
    const setupHeading = document.getElementById("setup-heading");
    const chatSection = document.getElementById("chat-section");
    const sessionHeading = document.getElementById("session-heading");
    const sessionRoleLabel = document.getElementById("session-role-label");
    const setupForm = document.getElementById("setup-form");
    const setupErrorAlert = document.getElementById("setup-error-alert");
    const setupErrorTitle = document.getElementById("setup-error-title");
    const setupErrorBody = document.getElementById("setup-error-body");
    const setupProgressNote = document.getElementById("setup-progress-note");
    const existingSessionBanner = document.getElementById("existing-session-banner");
    const existingSessionText = document.getElementById("existing-session-text");
    const returnToSessionBtn = document.getElementById("return-to-session-btn");
    const headerRestartBtn = document.getElementById("header-restart-btn");

    const chatForm = document.getElementById("chat-form");
    const chatComposer = document.getElementById("chat-composer");
    const composerErrorAlert = document.getElementById("composer-error-alert");
    const composerErrorTitle = document.getElementById("composer-error-title");
    const composerErrorBody = document.getElementById("composer-error-body");
    const chatHistory = document.getElementById("chat-history");
    const userAnswerInput = document.getElementById("user-answer");
    const charCounter = document.getElementById("answer-char-counter");
    const liveStatus = document.getElementById("interview-live-status");
    const startBtn = document.getElementById("start-btn");
    const sendBtn = document.getElementById("send-btn");
    const intCountInput = document.getElementById("int-count");
    const presetBadge = document.getElementById("session-preset-badge");
    const presetRadios = Array.from(document.querySelectorAll('input[name="interview-preset"]'));

    let totalQuestions = 0;
    let currentQuestionIndex = 0;
    let useCustomCount = false;
    let isSubmittingAnswer = false;
    let isTransitioning = false;
    let lastCounterMilestone = "";
    let hasExistingSession = false;
    let existingSessionStatus = "not_attempted";
    const activeRetries = new Set();
    const activeFollowups = new Set();

    function announceStatus(message) {
        if (!liveStatus || !message) return;
        liveStatus.textContent = "";
        liveStatus.textContent = String(message);
    }

    function setStartButtonLabel(label) {
        if (!startBtn) return;
        const icon = document.createElement("i");
        icon.className = "bi bi-play-fill";
        icon.setAttribute("aria-hidden", "true");
        const span = document.createElement("span");
        span.textContent = String(label);
        startBtn.replaceChildren(icon, span);
    }

    function setSendButtonDefault() {
        if (!sendBtn) return;
        const icon = document.createElement("i");
        icon.className = "bi bi-send-fill";
        icon.setAttribute("aria-hidden", "true");
        const span = document.createElement("span");
        span.textContent = "Submit Answer";
        sendBtn.replaceChildren(icon, span);
    }

    function setButtonLoading(btn, label) {
        const spinner = document.createElement("span");
        spinner.className = "spinner-border spinner-border-sm";
        spinner.setAttribute("aria-hidden", "true");
        const span = document.createElement("span");
        span.textContent = String(label);
        btn.replaceChildren(spinner, span);
    }

    function showInlineError(alertEl, titleEl, bodyEl, titleText, bodyText, focusTarget) {
        if (!alertEl) return;
        if (titleEl && titleText) titleEl.textContent = String(titleText);
        if (bodyEl) bodyEl.textContent = String(bodyText || "");
        alertEl.classList.remove("d-none");
        if (focusTarget && typeof focusTarget.focus === "function") {
            focusTarget.focus();
        } else {
            alertEl.focus();
        }
    }

    function clearInlineError(alertEl, bodyEl) {
        if (!alertEl) return;
        alertEl.classList.add("d-none");
        if (bodyEl) bodyEl.textContent = "";
    }

    function createEvidenceBadge(state, label, compact) {
        const specs = {
            verified: { defaultLabel: "Verified", icon: "bi-check-circle-fill", cls: "ui-evidence-verified" },
            candidate: { defaultLabel: "Candidate-provided", icon: "bi-person-check", cls: "ui-evidence-candidate" },
            ai: { defaultLabel: "AI-generated", icon: "bi-stars", cls: "ui-evidence-ai" },
            unassessed: { defaultLabel: "Unassessed", icon: "bi-dash-circle", cls: "ui-evidence-unassessed" },
        };
        const key = Object.prototype.hasOwnProperty.call(specs, state) ? state : "unassessed";
        const spec = specs[key];
        const badge = document.createElement("span");
        badge.className = `ui-evidence ${spec.cls}${compact ? " ui-evidence-compact" : ""}`;
        badge.setAttribute("data-evidence-state", key);
        const icon = document.createElement("i");
        icon.className = `bi ${spec.icon}`;
        icon.setAttribute("aria-hidden", "true");
        const text = document.createElement("span");
        text.textContent = label || spec.defaultLabel;
        badge.appendChild(icon);
        badge.appendChild(text);
        return badge;
    }

    function getScoreToneSpec(percentScore) {
        if (typeof percentScore !== "number" || !Number.isFinite(percentScore)) {
            return { tone: "unassessed", label: "Unassessed" };
        }
        if (percentScore >= 90) return { tone: "strong", label: "Strong" };
        if (percentScore >= 75) return { tone: "good", label: "Good" };
        if (percentScore >= 60) return { tone: "moderate", label: "Moderate" };
        return { tone: "needs_work", label: "Needs Work" };
    }

    function createScoreBar(label, value, maxValue, tone, caption) {
        const isValid = typeof value === "number" && Number.isFinite(value) && typeof maxValue === "number" && maxValue > 0;
        const pct = isValid ? Math.max(0, Math.min(100, Math.round((value / maxValue) * 100))) : 0;
        const allowedTones = new Set(["strong", "good", "moderate", "needs_work", "unassessed"]);
        const safeTone = allowedTones.has(tone) ? tone : "unassessed";

        const wrap = document.createElement("div");
        wrap.className = "ui-score-bar";

        const header = document.createElement("div");
        header.className = "ui-score-bar-header";
        const lbl = document.createElement("span");
        lbl.className = "ui-score-bar-label";
        lbl.textContent = String(label);
        const val = document.createElement("span");
        val.className = "ui-score-bar-value";
        val.textContent = isValid ? `${value} / ${maxValue}` : "Unassessed";
        header.appendChild(lbl);
        header.appendChild(val);

        const track = document.createElement("div");
        track.className = "ui-score-bar-track";
        const fill = document.createElement("div");
        fill.className = `ui-score-bar-fill ui-score-bar-${safeTone}`;
        fill.setAttribute("role", "progressbar");
        fill.setAttribute("aria-label", String(label));
        fill.setAttribute("aria-valuemin", "0");
        fill.setAttribute("aria-valuemax", String(isValid ? maxValue : 100));
        fill.setAttribute("aria-valuenow", String(isValid ? value : 0));
        fill.setAttribute("data-width-pct", String(pct));
        fill.style.width = `${pct}%`;
        track.appendChild(fill);

        wrap.appendChild(header);
        wrap.appendChild(track);
        if (caption) {
            const cap = document.createElement("p");
            cap.className = "ui-score-bar-caption";
            cap.textContent = String(caption);
            wrap.appendChild(cap);
        }
        return wrap;
    }

    function createTurnInlineError(attrName, qIdx, message) {
        const alert = document.createElement("div");
        alert.className = "ui-alert ui-alert-error mt-2";
        alert.setAttribute("role", "alert");
        alert.setAttribute("tabindex", "-1");
        alert.setAttribute(attrName, String(qIdx));
        const icon = document.createElement("i");
        icon.className = "bi bi-exclamation-octagon ui-alert-icon";
        icon.setAttribute("aria-hidden", "true");
        const body = document.createElement("p");
        body.className = "ui-alert-body";
        body.textContent = String(message);
        alert.appendChild(icon);
        alert.appendChild(body);
        return alert;
    }

    function getSelectedPresetRadio() {
        return presetRadios.find(r => r.checked) || null;
    }

    function updatePresetBadge(meta) {
        const m = meta && typeof meta === "object" ? meta : {};
        if (sessionRoleLabel) {
            if (m.interview_role) {
                sessionRoleLabel.textContent = String(m.interview_role);
                sessionRoleLabel.classList.remove("d-none");
            } else {
                sessionRoleLabel.classList.add("d-none");
            }
        }
        if (!presetBadge) return;
        const presetKey = m.preset;
        const estMin = m.estimated_minutes;
        if (presetKey && estMin) {
            const label = String(presetKey).charAt(0).toUpperCase() + String(presetKey).slice(1);
            presetBadge.textContent = `${label} · ~${estMin} min estimate`;
            presetBadge.classList.remove("d-none");
        } else if (presetKey) {
            const label = String(presetKey).charAt(0).toUpperCase() + String(presetKey).slice(1);
            presetBadge.textContent = label;
            presetBadge.classList.remove("d-none");
        } else {
            presetBadge.classList.add("d-none");
        }
    }

    function formatAiErrorMessage(data, fallbackMsg) {
        const state = data && data.availability_state ? String(data.availability_state) : "";
        const rawMsg = (data && data.message) ? String(data.message) : fallbackMsg;
        const labels = {
            ai_not_configured: "AI not configured",
            auth_failure: "AI configuration error",
            rate_limit: "Rate limit reached",
            timeout: "AI request timed out",
            provider_unavailable: "AI provider unavailable",
            invalid_response: "Invalid AI response",
        };
        if (state && labels[state]) {
            return `${labels[state]}: ${rawMsg}`;
        }
        return rawMsg;
    }

    function openSetupView() {
        clearInlineError(setupErrorAlert, setupErrorBody);
        if (hasExistingSession && existingSessionBanner) {
            if (existingSessionText) {
                if (existingSessionStatus === "completed") {
                    existingSessionText.textContent = "Starting a new interview replaces your completed attempt and clears its recorded score and downstream Preparation Plan eligibility. If generating replacement questions fails, your completed attempt is preserved.";
                } else {
                    existingSessionText.textContent = "Starting a new interview replaces your current session and clears its recorded progress. If generating replacement questions fails, your current attempt is preserved.";
                }
            }
            existingSessionBanner.classList.remove("d-none");
            setStartButtonLabel("Start Replacement Interview");
        } else {
            if (existingSessionBanner) existingSessionBanner.classList.add("d-none");
            setStartButtonLabel("Start Interview");
        }
        startBtn.disabled = false;
        if (setupProgressNote) {
            setupProgressNote.textContent = "";
            setupProgressNote.classList.add("d-none");
        }
        setupSection.classList.remove("d-none");
        chatSection.classList.add("d-none");
        if (setupHeading) {
            setupHeading.focus();
        }
    }

    function returnToCurrentSession() {
        if (!hasExistingSession) return;
        clearInlineError(setupErrorAlert, setupErrorBody);
        setupSection.classList.add("d-none");
        chatSection.classList.remove("d-none");
        if (existingSessionStatus === "in_progress" && userAnswerInput && !chatComposer.classList.contains("d-none") && !userAnswerInput.disabled) {
            userAnswerInput.focus();
        } else if (sessionHeading) {
            sessionHeading.focus();
        }
    }

    if (returnToSessionBtn) {
        returnToSessionBtn.addEventListener("click", returnToCurrentSession);
    }
    if (headerRestartBtn) {
        headerRestartBtn.addEventListener("click", openSetupView);
    }

    presetRadios.forEach(radio => {
        radio.addEventListener("change", () => {
            if (radio.checked) {
                useCustomCount = false;
                if (intCountInput && radio.dataset.numQuestions) {
                    intCountInput.value = radio.dataset.numQuestions;
                }
            }
        });
    });

    if (intCountInput) {
        intCountInput.addEventListener("input", () => {
            const selected = getSelectedPresetRadio();
            if (selected && selected.dataset.numQuestions === intCountInput.value.trim()) {
                useCustomCount = false;
            } else {
                useCustomCount = true;
            }
        });
    }

    function getCsrfToken() {
        const meta = document.querySelector('meta[name="csrf-token"]');
        return meta ? meta.getAttribute("content") : "";
    }

    function syncWorkflow(workflow) {
        if (typeof window.syncNavbarWorkflow === "function" && workflow && typeof workflow === "object") {
            window.syncNavbarWorkflow(workflow);
        }
    }

    function updateCharCounter() {
        if (!userAnswerInput || !charCounter) return;
        const rawLen = userAnswerInput.value.length;
        const count = Math.min(rawLen, MAX_ANSWER_CHARS);
        const formatted = `${count.toLocaleString("en-US")} / 10,000 characters`;
        if (count >= MAX_ANSWER_CHARS) {
            charCounter.className = "char-counter small char-counter-max";
            charCounter.textContent = `${formatted} (limit reached)`;
            if (lastCounterMilestone !== "max") {
                lastCounterMilestone = "max";
                charCounter.setAttribute("aria-live", "assertive");
            }
        } else if (count >= WARN_ANSWER_CHARS) {
            charCounter.className = "char-counter small char-counter-warn";
            charCounter.textContent = `${formatted} (approaching limit)`;
            if (lastCounterMilestone !== "warn") {
                lastCounterMilestone = "warn";
                charCounter.setAttribute("aria-live", "polite");
            }
        } else {
            charCounter.className = "char-counter small text-secondary";
            charCounter.textContent = formatted;
            lastCounterMilestone = "";
            charCounter.setAttribute("aria-live", "off");
        }
    }

    if (userAnswerInput) {
        userAnswerInput.addEventListener("input", updateCharCounter);
        userAnswerInput.addEventListener("keydown", (e) => {
            if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
                e.preventDefault();
                if (isSubmittingAnswer || isTransitioning || userAnswerInput.disabled) {
                    return;
                }
                if (typeof chatForm.requestSubmit === "function") {
                    chatForm.requestSubmit();
                } else {
                    chatForm.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
                }
            }
        });
        updateCharCounter();
    }

    // --- State-driven turn helpers (zero duplicate question rendering) ---
    function getOrCreateTurn(qIdx) {
        let turn = chatHistory.querySelector(`[data-question-index="${qIdx}"]`);
        if (!turn) {
            turn = document.createElement("article");
            turn.className = "interview-turn";
            turn.setAttribute("data-question-index", String(qIdx));
            chatHistory.appendChild(turn);
        }
        return turn;
    }

    function appendQuestionBubble(qIdx, questionText, metaInfo) {
        const turn = getOrCreateTurn(qIdx);
        let qBubble = turn.querySelector(`[data-q-bubble="${qIdx}"]`);
        if (!qBubble) {
            qBubble = document.createElement("div");
            qBubble.className = "interview-turn-card interview-question-card";
            qBubble.setAttribute("data-q-bubble", String(qIdx));

            const top = document.createElement("div");
            top.className = "d-flex flex-wrap align-items-center justify-content-between gap-2 mb-2";

            const heading = document.createElement("h2");
            heading.className = "interview-question-label";
            heading.textContent = `Question ${Number(qIdx) + 1}`;
            top.appendChild(heading);

            const badges = document.createElement("div");
            badges.className = "d-flex flex-wrap align-items-center gap-2";
            const info = metaInfo && typeof metaInfo === "object" ? metaInfo : {};
            if (info.category) {
                const catChip = document.createElement("span");
                catChip.className = "interview-meta-chip";
                catChip.textContent = String(info.category);
                badges.appendChild(catChip);
            }
            if (info.difficulty) {
                const diffChip = document.createElement("span");
                diffChip.className = "interview-meta-chip";
                diffChip.textContent = String(info.difficulty);
                badges.appendChild(diffChip);
            }
            if (info.is_fallback) {
                badges.appendChild(createEvidenceBadge("unassessed", "Fallback prompt", true));
            } else {
                badges.appendChild(createEvidenceBadge("ai", "AI-generated", true));
            }
            top.appendChild(badges);

            const qPara = document.createElement("p");
            qPara.className = "interview-question-text";
            qPara.textContent = String(questionText);

            qBubble.appendChild(top);
            qBubble.appendChild(qPara);
            turn.appendChild(qBubble);
        }
        return qBubble;
    }

    function appendUserBubbleToTurn(qIdx, answerText) {
        const turn = getOrCreateTurn(qIdx);
        let uBubble = turn.querySelector(`[data-user-bubble="${qIdx}"]`);
        if (!uBubble) {
            uBubble = document.createElement("div");
            uBubble.className = "interview-turn-card interview-answer-card";
            uBubble.setAttribute("data-user-bubble", String(qIdx));

            const top = document.createElement("div");
            top.className = "d-flex flex-wrap align-items-center justify-content-between gap-2 mb-2";
            const label = document.createElement("span");
            label.className = "interview-sub-heading mb-0";
            label.textContent = "Your Answer";
            top.appendChild(label);
            top.appendChild(createEvidenceBadge("candidate", "Candidate-provided", true));

            const body = document.createElement("p");
            body.className = "interview-answer-text";
            body.textContent = String(answerText);

            uBubble.appendChild(top);
            uBubble.appendChild(body);
            turn.appendChild(uBubble);
        }
        return uBubble;
    }

    function syncRubricDisclosures(latestIdx) {
        chatHistory.querySelectorAll("details.rubric-disclosure").forEach(detailsEl => {
            const owner = detailsEl.getAttribute("data-rubric-for");
            if (owner === String(latestIdx)) {
                detailsEl.open = true;
            } else {
                detailsEl.open = false;
            }
        });
    }

    function buildFeedbackCardElement(feedback, qIdx, options = {}) {
        const isUnscored = Boolean(options.isUnscored);
        const isSupplementary = Boolean(options.isSupplementary);
        const expandRubric = options.expandRubric !== undefined ? Boolean(options.expandRubric) : true;
        const retryCount = Number(options.retryCount || 0);
        const safeStrengths = Array.isArray(feedback.strengths) ? feedback.strengths : [String(feedback.strengths || "Feedback unavailable.")];
        const safeWeaknesses = Array.isArray(feedback.weaknesses) ? feedback.weaknesses : [String(feedback.weaknesses || "Feedback unavailable.")];

        const div = document.createElement("div");
        div.className = "interview-turn-card interview-feedback-card";
        div.setAttribute("data-feedback-for", String(qIdx));

        const header = document.createElement("div");
        header.className = "d-flex flex-wrap justify-content-between align-items-center gap-2 pb-2 mb-3 border-bottom";

        const headerTitleWrap = document.createElement("div");
        headerTitleWrap.className = "d-flex flex-wrap align-items-center gap-2";

        const headerTitle = document.createElement("h3");
        headerTitle.className = "interview-card-heading";
        headerTitle.textContent = isSupplementary ? "Follow-up Feedback" : "AI Feedback";
        headerTitleWrap.appendChild(headerTitle);

        const evalStatus = feedback.evaluation_status || (feedback.is_fallback ? "fallback" : (feedback.is_partial ? "partial" : "valid"));
        const isNotScored = evalStatus === "not_evaluable" || Boolean(feedback.is_fallback) || Boolean(feedback.score_is_fallback);

        headerTitleWrap.appendChild(
            isNotScored
                ? createEvidenceBadge("unassessed", "Unassessed", true)
                : createEvidenceBadge("ai", "AI-generated", true)
        );

        if (feedback.rubric_type === "Technical" || feedback.rubric_type === "HR") {
            const rubricPill = document.createElement("span");
            rubricPill.className = "interview-meta-chip";
            rubricPill.textContent = feedback.rubric_type === "HR" ? "HR Rubric" : "Technical Rubric";
            headerTitleWrap.appendChild(rubricPill);
        }

        if (retryCount > 0) {
            const retryBadge = document.createElement("span");
            retryBadge.className = "interview-meta-chip interview-meta-chip-info";
            retryBadge.textContent = `Re-evaluated (Retry #${retryCount})`;
            headerTitleWrap.appendChild(retryBadge);
        }

        if (isSupplementary) {
            const suppBadge = document.createElement("span");
            suppBadge.className = "interview-meta-chip interview-meta-chip-info";
            suppBadge.textContent = "Supplementary Practice";
            headerTitleWrap.appendChild(suppBadge);
        }

        const scoreChip = document.createElement("div");
        if (evalStatus === "not_evaluable") {
            scoreChip.className = "interview-score-chip interview-score-chip-unassessed";
            scoreChip.textContent = "Not Evaluable (Not Scored)";
        } else if (feedback.is_fallback || feedback.score_is_fallback) {
            scoreChip.className = "interview-score-chip interview-score-chip-unassessed";
            scoreChip.textContent = "Fallback (Not Scored)";
        } else {
            const numericScore = Number(feedback.score);
            const toneSpec = getScoreToneSpec(Number.isFinite(numericScore) ? numericScore * 10 : null);
            scoreChip.className = `interview-score-chip interview-score-chip-${toneSpec.tone}`;
            const prefix = document.createElement("span");
            prefix.textContent = feedback.is_partial ? "Partial Score: " : "Score: ";
            const numSpan = document.createElement("span");
            numSpan.className = "interview-score-chip-num";
            numSpan.textContent = `${feedback.score}/10`;
            const toneSpan = document.createElement("span");
            toneSpan.className = "interview-score-chip-tone";
            toneSpan.textContent = ` ${toneSpec.label}`;
            scoreChip.appendChild(prefix);
            scoreChip.appendChild(numSpan);
            scoreChip.appendChild(toneSpan);
        }

        header.appendChild(headerTitleWrap);
        header.appendChild(scoreChip);
        div.appendChild(header);

        // Rubric Breakdown inside native accessible <details> (latest expanded, older collapsed)
        if (Array.isArray(feedback.dimensions) && feedback.dimensions.length > 0) {
            const rubricDetails = document.createElement("details");
            rubricDetails.className = "ui-disclosure interview-disclosure rubric-disclosure mb-3";
            rubricDetails.setAttribute("data-rubric-for", String(qIdx));
            if (expandRubric) {
                rubricDetails.open = true;
            }

            const summary = document.createElement("summary");
            summary.className = "ui-disclosure-summary";
            const covText = (typeof feedback.applicable_weight_total === "number" && typeof feedback.total_weight === "number" && feedback.applicable_weight_total < feedback.total_weight)
                ? ` — Applicable coverage: ${feedback.applicable_weight_total}/${feedback.total_weight}`
                : "";
            summary.textContent = `Rubric Breakdown (${feedback.rubric_type || "Interview"}, ${feedback.dimensions.length} dimensions${covText})`;
            rubricDetails.appendChild(summary);

            const body = document.createElement("div");
            body.className = "ui-disclosure-body";

            const mathNote = document.createElement("p");
            mathNote.className = "small text-secondary mb-3";
            mathNote.textContent = "AI assigns integer dimension ratings (0–4 or N/A). Python computes the weighted 0–10 score deterministically.";
            body.appendChild(mathNote);

            const rubricBox = document.createElement("div");
            rubricBox.className = "rubric-breakdown";
            rubricBox.setAttribute("role", "region");
            rubricBox.setAttribute("aria-label", `${feedback.rubric_type || "Interview"} rubric breakdown`);

            feedback.dimensions.forEach(dim => {
                const dimRow = document.createElement("div");
                dimRow.className = "rubric-dim-row";

                const dimLabel = `${String(dim.label || dim.key || "")} (${dim.weight}%)`;
                if (dim.applicable === false) {
                    const topLine = document.createElement("div");
                    topLine.className = "d-flex flex-wrap justify-content-between align-items-center gap-2";
                    const nameSpan = document.createElement("span");
                    nameSpan.className = "fw-semibold small";
                    nameSpan.textContent = dimLabel;
                    const naBadge = createEvidenceBadge("unassessed", "Not Applicable", true);
                    topLine.appendChild(nameSpan);
                    topLine.appendChild(naBadge);
                    dimRow.appendChild(topLine);
                } else {
                    const ratingNum = typeof dim.rating === "number" && Number.isFinite(dim.rating) ? dim.rating : null;
                    const dimTone = getScoreToneSpec(ratingNum !== null ? (ratingNum / 4) * 100 : null).tone;
                    dimRow.appendChild(createScoreBar(dimLabel, ratingNum, 4, dimTone, null));
                }

                const rationale = document.createElement("p");
                rationale.className = "small text-secondary mb-0 mt-1";
                rationale.textContent = String(dim.applicable === false ? (dim.non_applicable_reason || dim.rationale || "") : (dim.rationale || ""));
                dimRow.appendChild(rationale);

                if (dim.applicable !== false && typeof dim.supporting_excerpt === "string" && dim.supporting_excerpt.trim()) {
                    const quote = document.createElement("blockquote");
                    quote.className = "interview-excerpt-quote";
                    const qLabel = document.createElement("span");
                    qLabel.className = "interview-excerpt-label";
                    qLabel.textContent = "Candidate-provided — excerpt from your answer";
                    const qText = document.createElement("p");
                    qText.className = "interview-excerpt-text";
                    qText.textContent = `"${dim.supporting_excerpt.trim()}"`;
                    quote.appendChild(qLabel);
                    quote.appendChild(qText);
                    dimRow.appendChild(quote);
                }

                rubricBox.appendChild(dimRow);
            });

            body.appendChild(rubricBox);
            rubricDetails.appendChild(body);
            div.appendChild(rubricDetails);
        }

        const row = document.createElement("div");
        row.className = "row g-3";

        const colStrengths = document.createElement("div");
        colStrengths.className = "col-md-6";
        const strengthsLabel = document.createElement("h4");
        strengthsLabel.className = "interview-sub-heading";
        strengthsLabel.textContent = "Strengths";
        const strengthsList = document.createElement("ul");
        strengthsList.className = "list-unstyled mb-0 small d-flex flex-column gap-1";
        safeStrengths.forEach(s => {
            const li = document.createElement("li");
            li.className = isNotScored ? "text-secondary" : "interview-list-positive";
            const check = document.createElement("i");
            check.className = isNotScored ? "bi bi-info-circle me-1" : "bi bi-check2 me-1";
            check.setAttribute("aria-hidden", "true");
            li.appendChild(check);
            li.appendChild(document.createTextNode(String(s)));
            strengthsList.appendChild(li);
        });
        colStrengths.appendChild(strengthsLabel);
        colStrengths.appendChild(strengthsList);

        const colWeaknesses = document.createElement("div");
        colWeaknesses.className = "col-md-6";
        const weaknessesLabel = document.createElement("h4");
        weaknessesLabel.className = "interview-sub-heading";
        weaknessesLabel.textContent = "Areas for Improvement";
        const weaknessesList = document.createElement("ul");
        weaknessesList.className = "list-unstyled mb-0 small d-flex flex-column gap-1";
        safeWeaknesses.forEach(w => {
            const li = document.createElement("li");
            li.className = "interview-list-caution";
            const warn = document.createElement("i");
            warn.className = "bi bi-exclamation-triangle me-1";
            warn.setAttribute("aria-hidden", "true");
            li.appendChild(warn);
            li.appendChild(document.createTextNode(String(w)));
            weaknessesList.appendChild(li);
        });
        colWeaknesses.appendChild(weaknessesLabel);
        colWeaknesses.appendChild(weaknessesList);

        row.appendChild(colStrengths);
        row.appendChild(colWeaknesses);
        div.appendChild(row);

        const colImproved = document.createElement("div");
        colImproved.className = "interview-feedback-divider";
        const improvedLabel = document.createElement("h4");
        improvedLabel.className = "interview-sub-heading";
        improvedLabel.textContent = "How to Improve Your Answer";
        const improvedSpan = document.createElement("p");
        improvedSpan.className = "small mb-0";
        improvedSpan.textContent = String(feedback.improved_answer || "");
        colImproved.appendChild(improvedLabel);
        colImproved.appendChild(improvedSpan);
        div.appendChild(colImproved);

        const colTip = document.createElement("div");
        colTip.className = "interview-feedback-divider";
        const tipLabel = document.createElement("h4");
        tipLabel.className = "interview-sub-heading";
        const tipIcon = document.createElement("i");
        tipIcon.className = "bi bi-lightbulb me-1";
        tipIcon.setAttribute("aria-hidden", "true");
        tipLabel.appendChild(tipIcon);
        tipLabel.appendChild(document.createTextNode("Interview Tip"));
        const tipSpan = document.createElement("p");
        tipSpan.className = "small text-secondary mb-0";
        tipSpan.textContent = String(feedback.interview_tip || "");
        colTip.appendChild(tipLabel);
        colTip.appendChild(tipSpan);
        div.appendChild(colTip);

        const studyCol = document.createElement("div");
        studyCol.className = "interview-feedback-divider";
        studyCol.setAttribute("data-study-next-for", String(qIdx));
        const studyHeading = document.createElement("h4");
        studyHeading.className = "interview-sub-heading";
        const studyIcon = document.createElement("i");
        studyIcon.className = "bi bi-journal-bookmark me-1";
        studyIcon.setAttribute("aria-hidden", "true");
        studyHeading.appendChild(studyIcon);
        studyHeading.appendChild(document.createTextNode("Study next:"));
        studyCol.appendChild(studyHeading);

        const studyItems = Array.isArray(feedback.study_next) ? feedback.study_next : [];
        const studyStatus = feedback.study_next_status || (studyItems.length ? "available" : "unavailable");
        if (studyItems.length > 0) {
            const kindLabels = {
                demonstrated_gap: ["Demonstrated gap", "interview-kind-gap"],
                not_demonstrated: ["Not demonstrated in this answer", "interview-kind-missing"],
                additional_practice: ["Additional practice", "interview-kind-practice"],
            };
            const list = document.createElement("ul");
            list.className = "list-unstyled mb-0 d-flex flex-column gap-2";
            studyItems.slice(0, 3).forEach(item => {
                if (!item || typeof item !== "object" || !item.topic) return;
                const li = document.createElement("li");
                li.className = "study-next-item";
                const top = document.createElement("div");
                top.className = "d-flex flex-wrap align-items-center gap-2";
                const topicEl = document.createElement("span");
                topicEl.className = "fw-semibold small";
                topicEl.textContent = String(item.topic);
                top.appendChild(topicEl);

                const kSpec = kindLabels[item.kind] || kindLabels.additional_practice;
                const kindBadge = document.createElement("span");
                kindBadge.className = `interview-kind-badge ${kSpec[1]}`;
                kindBadge.textContent = kSpec[0];
                top.appendChild(kindBadge);

                if (item.source === "deterministic_fallback") {
                    top.appendChild(createEvidenceBadge("unassessed", "Local fallback mapping", true));
                } else {
                    top.appendChild(createEvidenceBadge("ai", "AI-generated", true));
                }
                li.appendChild(top);
                if (item.reason) {
                    const reasonEl = document.createElement("p");
                    reasonEl.className = "small text-secondary mb-0 mt-1";
                    reasonEl.textContent = String(item.reason);
                    li.appendChild(reasonEl);
                }
                list.appendChild(li);
            });
            studyCol.appendChild(list);
        } else {
            const msg = document.createElement("p");
            msg.className = "small text-secondary mb-0";
            if (studyStatus === "not_needed") {
                msg.textContent = "No specific study gaps identified from this answer.";
            } else if (studyStatus === "ai_not_configured") {
                msg.textContent = "Study recommendations are unavailable because AI is not configured.";
            } else {
                msg.textContent = "Study recommendations are unavailable for this response.";
            }
            studyCol.appendChild(msg);
        }
        div.appendChild(studyCol);

        if (isSupplementary) {
            const note = document.createElement("p");
            note.className = "small text-secondary mb-0 interview-feedback-divider";
            note.textContent = "Supplementary practice feedback — not included in your official interview score.";
            div.appendChild(note);
        }

        if (isUnscored && !isSupplementary) {
            const retryWrap = document.createElement("div");
            retryWrap.className = "interview-feedback-divider";
            const explanation = document.createElement("p");
            explanation.className = "small text-secondary mb-2";
            explanation.textContent = "This answer was saved without a valid score. Retrying re-evaluates your original stored answer without re-typing it.";
            const retryBtn = document.createElement("button");
            retryBtn.type = "button";
            retryBtn.className = "ui-btn ui-btn-secondary ui-btn-sm";
            retryBtn.id = `retry-unscored-btn-${qIdx}`;
            retryBtn.textContent = `Retry Evaluation (Q${qIdx + 1})`;
            retryBtn.addEventListener("click", () => retryUnscoredQuestion(qIdx, retryBtn, retryWrap));
            retryWrap.appendChild(explanation);
            retryWrap.appendChild(retryBtn);
            div.appendChild(retryWrap);
        }

        return div;
    }

    function setTurnFeedbackCard(qIdx, feedback, options = {}) {
        const turn = getOrCreateTurn(qIdx);
        const newCard = buildFeedbackCardElement(feedback, qIdx, options);
        const existing = turn.querySelector(`[data-feedback-for="${qIdx}"]`);
        if (existing) {
            existing.replaceWith(newCard);
        } else {
            turn.appendChild(newCard);
        }
        return newCard;
    }

    function showFollowupInlineError(slot, qIdx, message) {
        const prev = slot.querySelector(`[data-followup-error-for="${qIdx}"]`);
        if (prev) prev.remove();
        const errEl = createTurnInlineError("data-followup-error-for", qIdx, message);
        slot.appendChild(errEl);
        errEl.focus();
    }

    function clearFollowupInlineError(slot, qIdx) {
        const prev = slot.querySelector(`[data-followup-error-for="${qIdx}"]`);
        if (prev) prev.remove();
    }

    function renderFollowupSlot(qIdx, followupRecord, followupEligible) {
        const turn = getOrCreateTurn(qIdx);
        let slot = turn.querySelector(`[data-followup-for="${qIdx}"]`);
        if (!slot) {
            slot = document.createElement("div");
            slot.setAttribute("data-followup-for", String(qIdx));
            turn.appendChild(slot);
        }
        slot.replaceChildren();

        if (!followupRecord && !followupEligible) {
            return;
        }

        if (!followupRecord && followupEligible) {
            const genBtn = document.createElement("button");
            genBtn.type = "button";
            genBtn.className = "ui-btn ui-btn-secondary ui-btn-sm";
            genBtn.id = `followup-gen-btn-${qIdx}`;
            genBtn.textContent = `Practice Follow-up (Q${qIdx + 1})`;
            genBtn.addEventListener("click", () => requestFollowup(qIdx, genBtn, slot));
            slot.appendChild(genBtn);
            return;
        }

        const card = document.createElement("div");
        card.className = "followup-card";

        const title = document.createElement("div");
        title.className = "d-flex flex-wrap justify-content-between align-items-center gap-2 mb-2";
        const label = document.createElement("h3");
        label.className = "interview-sub-heading mb-0";
        label.textContent = `Adaptive Follow-up (Q${qIdx + 1} Practice)`;
        const badgeWrap = document.createElement("div");
        badgeWrap.className = "d-flex flex-wrap align-items-center gap-2";
        badgeWrap.appendChild(createEvidenceBadge("ai", "AI-generated", true));
        const statusChip = document.createElement("span");
        statusChip.className = "interview-meta-chip";
        statusChip.textContent = followupRecord.status === "answered"
            ? "Answered (Supplementary)"
            : (followupRecord.status === "skipped" ? "Skipped" : "Optional Practice");
        badgeWrap.appendChild(statusChip);
        title.appendChild(label);
        title.appendChild(badgeWrap);
        card.appendChild(title);

        const qPara = document.createElement("p");
        qPara.className = "interview-question-text mb-2";
        qPara.textContent = String(followupRecord.question || "");
        card.appendChild(qPara);

        if (followupRecord.status === "skipped") {
            const skippedNote = document.createElement("p");
            skippedNote.className = "small text-secondary mb-0";
            skippedNote.textContent = "Follow-up skipped. Your official interview score and progress are unaffected.";
            card.appendChild(skippedNote);
            slot.appendChild(card);
            return;
        }

        if (followupRecord.status === "answered") {
            const ansCard = document.createElement("div");
            ansCard.className = "interview-turn-card interview-answer-card mb-2";
            const ansHead = document.createElement("div");
            ansHead.className = "d-flex flex-wrap align-items-center justify-content-between gap-2 mb-1";
            const ansTitle = document.createElement("span");
            ansTitle.className = "interview-sub-heading mb-0";
            ansTitle.textContent = "Your Follow-up Answer";
            ansHead.appendChild(ansTitle);
            ansHead.appendChild(createEvidenceBadge("candidate", "Candidate-provided", true));
            const ansBody = document.createElement("p");
            ansBody.className = "interview-answer-text";
            ansBody.textContent = String(followupRecord.answer || "");
            ansCard.appendChild(ansHead);
            ansCard.appendChild(ansBody);
            card.appendChild(ansCard);
            if (followupRecord.feedback) {
                card.appendChild(buildFeedbackCardElement(followupRecord.feedback, `fu-${qIdx}`, {
                    isSupplementary: true,
                    expandRubric: true,
                }));
            }
            slot.appendChild(card);
            return;
        }

        // Offered follow-up: allow answering or skipping
        const note = document.createElement("p");
        note.className = "small text-secondary mb-2";
        note.textContent = "Optional supplementary question — feedback is separate and does not alter your base question score or completion status.";
        card.appendChild(note);

        const form = document.createElement("form");
        const labelEl = document.createElement("label");
        labelEl.className = "visually-hidden";
        labelEl.setAttribute("for", `followup-input-${qIdx}`);
        labelEl.textContent = `Answer follow-up for question ${qIdx + 1}`;
        const textarea = document.createElement("textarea");
        textarea.id = `followup-input-${qIdx}`;
        textarea.className = "form-control interview-form-control mb-2";
        textarea.rows = 2;
        textarea.maxLength = MAX_ANSWER_CHARS;
        textarea.placeholder = "Write your follow-up answer... (Ctrl+Enter or Cmd+Enter to submit)";
        textarea.required = true;

        textarea.addEventListener("keydown", (e) => {
            if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
                e.preventDefault();
                if (activeFollowups.has(qIdx) || textarea.disabled) return;
                if (typeof form.requestSubmit === "function") {
                    form.requestSubmit();
                } else {
                    form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
                }
            }
        });

        const actions = document.createElement("div");
        actions.className = "d-flex flex-wrap gap-2";
        const submitBtn = document.createElement("button");
        submitBtn.type = "submit";
        submitBtn.className = "ui-btn ui-btn-secondary ui-btn-sm";
        submitBtn.textContent = "Submit Follow-up";
        const skipBtn = document.createElement("button");
        skipBtn.type = "button";
        skipBtn.className = "ui-btn ui-btn-ghost ui-btn-sm";
        skipBtn.textContent = "Skip Follow-up";
        skipBtn.addEventListener("click", () => skipFollowup(qIdx, skipBtn, submitBtn, textarea, slot));

        actions.appendChild(submitBtn);
        actions.appendChild(skipBtn);
        form.appendChild(labelEl);
        form.appendChild(textarea);
        form.appendChild(actions);
        form.addEventListener("submit", (e) => {
            e.preventDefault();
            submitFollowupAnswer(qIdx, textarea, submitBtn, skipBtn, slot);
        });
        card.appendChild(form);
        slot.appendChild(card);
    }

    async function requestFollowup(qIdx, btn, slot) {
        if (activeFollowups.has(qIdx)) return;
        activeFollowups.add(qIdx);
        clearFollowupInlineError(slot, qIdx);
        btn.disabled = true;
        setButtonLoading(btn, "Generating...");
        try {
            const res = await fetch("/api/interview/followup/generate", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": getCsrfToken(),
                },
                body: JSON.stringify({ question_index: qIdx }),
            });
            const data = await window.parseJsonSafe(res);
            if (res.ok && data.status === "success" && data.followup) {
                renderFollowupSlot(qIdx, data.followup, false);
                syncWorkflow(data.workflow);
                announceStatus(`Follow-up question ready for question ${qIdx + 1}.`);
                const inputEl = document.getElementById(`followup-input-${qIdx}`);
                if (inputEl) inputEl.focus();
            } else {
                btn.disabled = false;
                btn.textContent = `Practice Follow-up (Q${qIdx + 1})`;
                showFollowupInlineError(slot, qIdx, data.message || "Could not generate a follow-up question. Please try again.");
            }
        } catch (err) {
            btn.disabled = false;
            btn.textContent = `Practice Follow-up (Q${qIdx + 1})`;
            showFollowupInlineError(slot, qIdx, "Network error generating follow-up. Please try again.");
        } finally {
            activeFollowups.delete(qIdx);
        }
    }

    async function submitFollowupAnswer(qIdx, textarea, submitBtn, skipBtn, slot) {
        if (activeFollowups.has(qIdx)) return;
        const ans = textarea.value;
        if (!ans || !ans.trim()) return;
        activeFollowups.add(qIdx);
        clearFollowupInlineError(slot, qIdx);
        textarea.disabled = true;
        submitBtn.disabled = true;
        skipBtn.disabled = true;
        setButtonLoading(submitBtn, "Evaluating...");
        try {
            const res = await fetch("/api/interview/followup/answer", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": getCsrfToken(),
                },
                body: JSON.stringify({ question_index: qIdx, answer: ans }),
            });
            const data = await window.parseJsonSafe(res);
            if (res.ok && data.status === "success" && data.followup) {
                renderFollowupSlot(qIdx, data.followup, false);
                syncWorkflow(data.workflow);
                announceStatus(`Follow-up feedback ready for question ${qIdx + 1}.`);
            } else {
                textarea.disabled = false;
                submitBtn.disabled = false;
                skipBtn.disabled = false;
                submitBtn.textContent = "Submit Follow-up";
                showFollowupInlineError(slot, qIdx, data.message || "Could not evaluate follow-up answer. Your answer was preserved.");
            }
        } catch (err) {
            textarea.disabled = false;
            submitBtn.disabled = false;
            skipBtn.disabled = false;
            submitBtn.textContent = "Submit Follow-up";
            showFollowupInlineError(slot, qIdx, "Network error submitting follow-up. Your answer was preserved so you can retry.");
        } finally {
            activeFollowups.delete(qIdx);
        }
    }

    async function skipFollowup(qIdx, skipBtn, submitBtn, textarea, slot) {
        if (activeFollowups.has(qIdx)) return;
        activeFollowups.add(qIdx);
        clearFollowupInlineError(slot, qIdx);
        skipBtn.disabled = true;
        submitBtn.disabled = true;
        textarea.disabled = true;
        try {
            const res = await fetch("/api/interview/followup/skip", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": getCsrfToken(),
                },
                body: JSON.stringify({ question_index: qIdx }),
            });
            const data = await window.parseJsonSafe(res);
            if (res.ok && data.status === "success" && data.followup) {
                renderFollowupSlot(qIdx, data.followup, false);
                syncWorkflow(data.workflow);
                announceStatus(`Follow-up skipped for question ${qIdx + 1}.`);
            } else {
                skipBtn.disabled = false;
                submitBtn.disabled = false;
                textarea.disabled = false;
                showFollowupInlineError(slot, qIdx, data.message || "Could not skip follow-up.");
            }
        } catch (err) {
            skipBtn.disabled = false;
            submitBtn.disabled = false;
            textarea.disabled = false;
            showFollowupInlineError(slot, qIdx, "Network error skipping follow-up.");
        } finally {
            activeFollowups.delete(qIdx);
        }
    }

    function renderGenerationBanner(data) {
        const banner = document.getElementById("generation-status-banner");
        if (!banner) return;
        const meta = (data && data.interview_metadata && typeof data.interview_metadata === "object") ? data.interview_metadata : {};
        const genStatus = data.generation_status || meta.generation_status || (data.is_fallback || meta.questions_is_fallback ? "fallback" : (data.is_partial || meta.questions_is_partial ? "partial" : "valid"));
        const validCount = typeof data.valid_ai_question_count === "number"
            ? data.valid_ai_question_count
            : (typeof meta.valid_ai_question_count === "number" ? meta.valid_ai_question_count : 0);
        const fallbackCount = typeof data.fallback_question_count === "number"
            ? data.fallback_question_count
            : (typeof meta.fallback_question_count === "number" ? meta.fallback_question_count : 0);
        const total = typeof data.total_questions === "number" ? data.total_questions : (meta.configured_num_questions || 0);
        const personalized = data.personalization_available !== undefined
            ? Boolean(data.personalization_available)
            : Boolean(meta.personalization_available);

        let variant = "ui-alert-neutral";
        let iconClass = "bi-info-circle";
        let message = "";

        if (genStatus === "fallback" || data.is_fallback || meta.questions_is_fallback) {
            variant = "ui-alert-warning";
            iconClass = "bi-exclamation-triangle";
            message = "Fallback practice mode: AI question generation could not return valid questions, so generic practice prompts are shown. Completing this session will be marked provisional and will not unlock the Preparation Plan.";
        } else if (genStatus === "partial" || data.is_partial || meta.questions_is_partial) {
            variant = "ui-alert-warning";
            iconClass = "bi-exclamation-triangle";
            message = `Partial question generation: ${validCount} of ${total} questions were generated by AI and ${fallbackCount} used fallback prompts. This session is provisional for practice and will not unlock the Preparation Plan.`;
        } else if (personalized) {
            variant = "ui-alert-neutral";
            iconClass = "bi-stars";
            message = "Questions generated by AI using your resume analysis and any candidate-reviewed edits (not independently verified).";
        } else {
            variant = "ui-alert-neutral";
            iconClass = "bi-info-circle";
            const roleLabel = meta.interview_role ? ` for ${meta.interview_role}` : "";
            message = `Role-only interview${roleLabel} — AI-generated questions are not personalized from a resume.`;
        }

        banner.className = `ui-alert ${variant} mb-3`;
        banner.replaceChildren();
        const icon = document.createElement("i");
        icon.className = `bi ${iconClass} ui-alert-icon`;
        icon.setAttribute("aria-hidden", "true");
        const body = document.createElement("p");
        body.className = "ui-alert-body";
        body.textContent = message;
        banner.appendChild(icon);
        banner.appendChild(body);
    }

    function clearResolvedPrereqFlashes(stages) {
        stages.forEach(stage => {
            document.querySelectorAll(`[data-flash-prereq="${stage}"]`).forEach(el => el.remove());
        });
        const container = document.getElementById("flash-container");
        if (container && container.children.length === 0) container.remove();
    }

    async function retryUnscoredQuestion(idx, btn, retryWrap) {
        if (activeRetries.has(idx)) return;
        activeRetries.add(idx);
        const prevErr = retryWrap.querySelector(`[data-retry-error-for="${idx}"]`);
        if (prevErr) prevErr.remove();
        const origLabel = btn.textContent;
        btn.disabled = true;
        setButtonLoading(btn, "Retrying...");
        try {
            const res = await fetch("/api/interview/retry-question", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": getCsrfToken(),
                },
                body: JSON.stringify({ question_index: idx }),
            });
            const data = await window.parseJsonSafe(res);
            if (res.ok && data.status === "success") {
                const stillUnscored = Array.isArray(data.unscored_indices) && data.unscored_indices.includes(idx);
                setTurnFeedbackCard(idx, data.feedback, {
                    isUnscored: stillUnscored,
                    retryCount: data.retry_count || 1,
                    expandRubric: true,
                });
                if (data.followup_eligible) {
                    renderFollowupSlot(idx, null, true);
                }
                const oldCard = document.getElementById("interview-completion-card");
                if (data.is_complete || oldCard) {
                    if (oldCard) oldCard.remove();
                    if (data.is_complete) {
                        appendCompletionSummary(data, true);
                    }
                }
                syncWorkflow(data.workflow);
                if (data.interview_status) {
                    existingSessionStatus = data.interview_status;
                }
                announceStatus(`Question ${idx + 1} re-evaluated.`);
                if (!data.is_complete) {
                    const newCard = chatHistory.querySelector(`[data-feedback-for="${idx}"]`);
                    if (newCard) {
                        newCard.setAttribute("tabindex", "-1");
                        newCard.focus();
                    }
                }
            } else {
                btn.disabled = false;
                btn.textContent = origLabel || `Retry Evaluation (Q${idx + 1})`;
                const errEl = createTurnInlineError("data-retry-error-for", idx, data.message || "Retry failed. Your previous feedback was preserved.");
                retryWrap.appendChild(errEl);
                errEl.focus();
            }
        } catch (err) {
            btn.disabled = false;
            btn.textContent = origLabel || `Retry Evaluation (Q${idx + 1})`;
            const errEl = createTurnInlineError("data-retry-error-for", idx, "Network error retrying question. Your previous feedback was preserved.");
            retryWrap.appendChild(errEl);
            errEl.focus();
        } finally {
            activeRetries.delete(idx);
        }
    }

    function appendCompletionSummary(completionData, shouldFocusHeading = false) {
        const old = document.getElementById("interview-completion-card");
        if (old) old.remove();

        const overallScore = completionData.overall_interview_score;
        const interviewStatus = completionData.interview_status;
        const isProvisional = Boolean(completionData.interview_is_provisional) || interviewStatus === "provisional";
        const practiceScore = completionData.interview_practice_score;
        const workflow = completionData.workflow || null;
        const scoredCount = completionData.interview_scored_count;
        const unscoredCount = completionData.interview_unscored_count || 0;
        const partialAvg = completionData.interview_partial_average;

        const isCompleted = !isProvisional && interviewStatus === "completed" && overallScore !== null && overallScore !== undefined && unscoredCount === 0;
        hasExistingSession = true;
        existingSessionStatus = isCompleted ? "completed" : (isProvisional ? "provisional" : (interviewStatus || "fallback"));

        syncWorkflow(workflow);
        if (workflow && workflow.roadmap_unlocked) {
            clearResolvedPrereqFlashes(["interview", "roadmap"]);
        } else if (isCompleted) {
            clearResolvedPrereqFlashes(["interview"]);
        }

        const div = document.createElement("section");
        div.id = "interview-completion-card";
        div.className = `interview-completion-card ${isCompleted ? "is-completed" : (isProvisional ? "is-provisional" : "is-incomplete")}`;
        div.setAttribute("aria-labelledby", "interview-completion-heading");

        const topRow = document.createElement("div");
        topRow.className = "d-flex flex-wrap align-items-center justify-content-between gap-2 mb-2";

        const title = document.createElement("h2");
        title.id = "interview-completion-heading";
        title.className = "interview-completion-heading mb-0";
        title.setAttribute("tabindex", "-1");
        const icon = document.createElement("i");
        icon.className = isCompleted ? "bi bi-check-circle-fill me-2 interview-list-positive" : "bi bi-exclamation-triangle me-2 interview-list-caution";
        icon.setAttribute("aria-hidden", "true");
        title.appendChild(icon);
        const totalEvaluated = (typeof scoredCount === "number" ? scoredCount : 0) + unscoredCount;
        title.appendChild(document.createTextNode(
            isCompleted
                ? "Interview Completed"
                : (isProvisional
                    ? "Practice Session Finished (Provisional)"
                    : (scoredCount > 0 && unscoredCount > 0
                        ? `Interview Incomplete (${scoredCount} of ${totalEvaluated} Scored)`
                        : "Interview Finished (Not Scored)"))
        ));
        topRow.appendChild(title);
        topRow.appendChild(
            isCompleted
                ? createEvidenceBadge("ai", "AI rubric ratings · Python average", true)
                : createEvidenceBadge("unassessed", isProvisional ? "Provisional practice" : "Not scored", true)
        );
        div.appendChild(topRow);

        if (isCompleted) {
            const numericOverall = Number(overallScore);
            const toneSpec = getScoreToneSpec(numericOverall);
            const barWrap = document.createElement("div");
            barWrap.className = "mb-3";
            barWrap.appendChild(createScoreBar(
                `Overall Interview Score (${toneSpec.label})`,
                numericOverall,
                100,
                toneSpec.tone,
                "Weighted average of AI rubric ratings computed in Python. Not an independently verified assessment."
            ));
            div.appendChild(barWrap);
        }

        const summary = document.createElement("p");
        summary.className = "text-secondary mb-3";
        if (isProvisional) {
            const pText = (practiceScore !== null && practiceScore !== undefined) ? ` Practice average: ${practiceScore}% (not an official score).` : "";
            summary.textContent = `Your answers and feedback are preserved above.${pText} Because this session used fallback or partial questions, it does not record an official score or unlock the Preparation Plan. You can review partial results in the report or start a new interview.`;
        } else if (!isCompleted && scoredCount > 0 && unscoredCount > 0) {
            const avgText = (partialAvg !== null && partialAvg !== undefined) ? ` Scored answers average: ${partialAvg}% (incomplete).` : "";
            summary.textContent = `Your valid feedback and scores are preserved above.${avgText} Use Retry Evaluation on the unscored question card(s) above, review partial results in the report, or start a new interview.`;
        } else if (!isCompleted) {
            summary.textContent = "Your session finished, but fallback or not-evaluable results were excluded from an official score. Use Retry Evaluation above, view partial report details, or start a new interview.";
        } else if (workflow && workflow.roadmap_unlocked) {
            summary.textContent = `Overall Interview Score: ${overallScore}%. Both assessments are complete — your Preparation Plan is now unlocked.`;
        } else {
            summary.textContent = `Overall Interview Score: ${overallScore}%. Complete the Coding Challenge next to unlock your Preparation Plan.`;
        }
        div.appendChild(summary);

        const actions = document.createElement("div");
        actions.className = "d-flex flex-wrap gap-2";

        if (isCompleted && workflow && workflow.roadmap_unlocked) {
            const roadmapLink = document.createElement("a");
            roadmapLink.id = "proceed-to-roadmap-btn";
            roadmapLink.href = "/roadmap";
            roadmapLink.className = "ui-btn ui-btn-primary";
            roadmapLink.textContent = "Open Preparation Workspace";
            actions.appendChild(roadmapLink);

            const codingLink = document.createElement("a");
            codingLink.id = "proceed-to-coding-btn";
            codingLink.href = "/coding";
            codingLink.className = "ui-btn ui-btn-secondary";
            codingLink.textContent = "Retry Coding Challenge";
            actions.appendChild(codingLink);
        } else if (isCompleted) {
            const proceedLink = document.createElement("a");
            proceedLink.id = "proceed-to-coding-btn";
            proceedLink.href = "/coding";
            proceedLink.className = "ui-btn ui-btn-primary";
            proceedLink.textContent = "Continue to Coding Challenge";
            actions.appendChild(proceedLink);
        } else {
            const proceedLink = document.createElement("a");
            proceedLink.id = "proceed-to-coding-btn";
            proceedLink.href = "/coding";
            proceedLink.className = "ui-btn ui-btn-secondary";
            proceedLink.textContent = "Continue to Coding Challenge";
            actions.appendChild(proceedLink);
        }

        // D3: Always expose non-blocking View Report link in completed, provisional, and incomplete states
        const reportLink = document.createElement("a");
        reportLink.id = "view-report-btn";
        reportLink.href = "/report";
        reportLink.className = "ui-btn ui-btn-secondary";
        reportLink.textContent = isCompleted ? "View Report" : "View Report (Partial)";
        actions.appendChild(reportLink);

        const restartBtn = document.createElement("button");
        restartBtn.type = "button";
        restartBtn.className = "ui-btn ui-btn-ghost";
        restartBtn.textContent = isCompleted ? "Start New Interview" : "Restart / New Interview";
        restartBtn.addEventListener("click", openSetupView);
        actions.appendChild(restartBtn);

        div.appendChild(actions);
        chatHistory.appendChild(div);

        if (shouldFocusHeading) {
            title.focus();
            announceStatus(isCompleted ? `Interview completed. Overall score ${overallScore} percent.` : "Interview session finished. Review results above.");
        }
    }

    function showTypingIndicator() {
        const id = "typing-" + Date.now();
        const div = document.createElement("div");
        div.id = id;
        div.className = "interview-turn-card interview-question-card";
        div.setAttribute("aria-hidden", "true");
        const dots = document.createElement("div");
        dots.className = "d-flex align-items-center gap-1";
        ["typing-dot", "typing-dot", "typing-dot"].forEach(cls => {
            const dot = document.createElement("div");
            dot.className = cls;
            dots.appendChild(dot);
        });
        div.appendChild(dots);
        chatHistory.appendChild(div);
        return id;
    }

    function removeTypingIndicator(id) {
        const el = document.getElementById(id);
        if (el) el.remove();
    }

    function updateProgress(currentQ) {
        const safeTotal = Math.max(1, Number(totalQuestions) || 1);
        const displayedQ = Math.min(Math.max(Number(currentQ) || 1, 1), safeTotal);
        document.getElementById("current-q-num").textContent = displayedQ;
        const percent = currentQ > safeTotal
            ? 100
            : Math.max(0, Math.round(((displayedQ - 1) / safeTotal) * 100));
        const bar = document.getElementById("interview-progress");
        bar.style.width = percent + "%";
        bar.setAttribute("aria-valuenow", String(percent));
    }

    function scrollElementIntoView(el) {
        if (!el || typeof el.scrollIntoView !== "function") return;
        const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        el.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "nearest" });
    }

    function restoreInterviewState(stateData) {
        if (!stateData || !stateData.has_active_interview || !Array.isArray(stateData.questions) || stateData.questions.length === 0) {
            hasExistingSession = false;
            existingSessionStatus = "not_attempted";
            return;
        }
        hasExistingSession = true;
        existingSessionStatus = stateData.interview_status || "in_progress";

        syncWorkflow(stateData.workflow);
        totalQuestions = stateData.total_questions || stateData.questions.length;
        currentQuestionIndex = typeof stateData.current_q_index === "number" ? stateData.current_q_index : 0;
        document.getElementById("total-q-num").textContent = totalQuestions;

        chatHistory.replaceChildren();
        setupSection.classList.add("d-none");
        chatSection.classList.remove("d-none");
        updatePresetBadge(stateData.interview_metadata);
        renderGenerationBanner(stateData);

        const unscoredSet = new Set(Array.isArray(stateData.unscored_indices) ? stateData.unscored_indices : []);
        const followups = stateData.followups && typeof stateData.followups === "object" ? stateData.followups : {};
        const questionsByIdx = {};
        stateData.questions.forEach((q, idx) => {
            if (q && typeof q === "object") {
                const qi = typeof q.index === "number" ? q.index : idx;
                questionsByIdx[qi] = q;
            }
        });
        const answeredSet = new Set();
        const resultsList = Array.isArray(stateData.results) ? stateData.results : [];
        let latestRubricIdx = -1;
        resultsList.forEach(item => {
            if (item && item.feedback && Array.isArray(item.feedback.dimensions) && item.feedback.dimensions.length > 0) {
                latestRubricIdx = item.question_index;
            }
        });

        resultsList.forEach(item => {
            const qIdx = item.question_index;
            answeredSet.add(qIdx);
            appendQuestionBubble(qIdx, item.question, questionsByIdx[qIdx]);
            appendUserBubbleToTurn(qIdx, item.answer);
            setTurnFeedbackCard(qIdx, item.feedback || {}, {
                isUnscored: unscoredSet.has(qIdx),
                retryCount: item.retry_count || 0,
                expandRubric: qIdx === latestRubricIdx,
            });
            renderFollowupSlot(qIdx, followups[String(qIdx)] || null, Boolean(item.followup_eligible));
        });

        const isFinalized = stateData.interview_status !== "in_progress";
        if (!isFinalized && stateData.next_question) {
            const missingList = Array.isArray(stateData.missing_indices) ? stateData.missing_indices : [];
            const nextIdx = missingList.length > 0 ? missingList[0] : currentQuestionIndex;
            currentQuestionIndex = nextIdx;
            if (!answeredSet.has(nextIdx)) {
                appendQuestionBubble(nextIdx, stateData.next_question, questionsByIdx[nextIdx]);
            }
            updateProgress(nextIdx + 1);
            chatComposer.classList.remove("d-none");
            userAnswerInput.disabled = false;
            sendBtn.disabled = false;
            setSendButtonDefault();
        } else {
            updateProgress(totalQuestions + 1);
            chatComposer.classList.add("d-none");
            appendCompletionSummary(stateData, false);
        }
    }

    // 1. Restore server-side state on page load (INT-08, zero AI calls)
    (async function initStateRecovery() {
        try {
            const res = await fetch("/api/interview/state", { cache: "no-store" });
            if (!res.ok) return;
            const stateData = await window.parseJsonSafe(res);
            if (stateData && stateData.status === "success") {
                restoreInterviewState(stateData);
            }
        } catch (err) {
            // Leave setup view accessible if state probe fails transiently
        }
    })();

    // Role-only custom role input visibility toggle
    const intRoleSelect = document.getElementById("int-role");
    const intCustomRoleGroup = document.getElementById("int-custom-role-group");
    const intCustomRoleInput = document.getElementById("int-custom-role");
    const intSenioritySelect = document.getElementById("int-seniority");
    if (intRoleSelect && intCustomRoleGroup) {
        const syncIntCustomRole = () => {
            const opt = intRoleSelect.options[intRoleSelect.selectedIndex];
            const isCustom = intRoleSelect.value === "Other / Custom" || (opt && opt.getAttribute("data-role-id") === "custom");
            intCustomRoleGroup.classList.toggle("d-none", !isCustom);
        };
        intRoleSelect.addEventListener("change", syncIntCustomRole);
        syncIntCustomRole();
    }

    // 2. Start Interview
    setupForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        clearInlineError(setupErrorAlert, setupErrorBody);
        const isRoleOnly = setupForm.dataset.roleOnly === "1";
        const selectedPresetRadio = getSelectedPresetRadio();
        const payload = {
            type: document.getElementById("int-type").value,
            difficulty: document.getElementById("int-diff").value,
        };
        if (useCustomCount && intCountInput) {
            payload.preset = "custom";
            payload.num_questions = intCountInput.value;
        } else if (selectedPresetRadio) {
            payload.preset = selectedPresetRadio.value;
        } else if (intCountInput) {
            payload.num_questions = intCountInput.value;
        }
        if (isRoleOnly && intRoleSelect) {
            const selectedRole = (intRoleSelect.value || "").trim();
            if (!selectedRole) {
                showInlineError(
                    setupErrorAlert,
                    setupErrorTitle,
                    setupErrorBody,
                    "Target role required",
                    "Please select a target role before starting a role-only interview.",
                    intRoleSelect
                );
                return;
            }
            payload.role = selectedRole;
            const opt = intRoleSelect.options[intRoleSelect.selectedIndex];
            const isCustom = selectedRole === "Other / Custom" || (opt && opt.getAttribute("data-role-id") === "custom");
            if (isCustom) {
                const customVal = intCustomRoleInput ? intCustomRoleInput.value.trim() : "";
                if (!customVal) {
                    showInlineError(
                        setupErrorAlert,
                        setupErrorTitle,
                        setupErrorBody,
                        "Custom target role required",
                        "Please enter a custom target role before starting a role-only interview.",
                        intCustomRoleInput
                    );
                    return;
                }
                payload.custom_role = customVal;
            }
            if (intSenioritySelect) {
                payload.seniority = intSenioritySelect.value || "unspecified";
            }
        }

        const hadPreviousSession = hasExistingSession;
        setupForm.setAttribute("aria-busy", "true");
        setButtonLoading(startBtn, "Preparing your interview...");
        startBtn.disabled = true;
        if (setupProgressNote) {
            setupProgressNote.textContent = "Generating questions — please wait.";
            setupProgressNote.classList.remove("d-none");
        }
        announceStatus("Generating interview questions.");

        try {
            const res = await fetch("/api/interview/start", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": getCsrfToken(),
                },
                body: JSON.stringify(payload),
            });
            const data = await window.parseJsonSafe(res);

            if (res.ok && data.status === "success") {
                hasExistingSession = true;
                existingSessionStatus = "in_progress";
                totalQuestions = data.total_questions;
                currentQuestionIndex = 0;
                document.getElementById("total-q-num").textContent = totalQuestions;

                syncWorkflow(data.workflow);
                chatHistory.replaceChildren();
                clearInlineError(composerErrorAlert, composerErrorBody);
                chatComposer.classList.remove("d-none");
                userAnswerInput.value = "";
                updateCharCounter();

                setupSection.classList.add("d-none");
                chatSection.classList.remove("d-none");
                if (existingSessionBanner) existingSessionBanner.classList.add("d-none");
                updatePresetBadge(data.interview_metadata);
                renderGenerationBanner(data);
                appendQuestionBubble(0, data.first_question, {
                    category: data.interview_metadata && data.interview_metadata.interview_type !== "Mixed" ? data.interview_metadata.interview_type : null,
                    difficulty: data.interview_metadata ? data.interview_metadata.difficulty : null,
                    is_fallback: Boolean(data.is_fallback),
                });
                updateProgress(1);
                userAnswerInput.disabled = false;
                sendBtn.disabled = false;
                setSendButtonDefault();
                announceStatus(`Interview started. Question 1 of ${totalQuestions} ready.`);
                userAnswerInput.focus();
            } else if (res.status === 403 && data.redirect) {
                window.location.href = data.redirect;
                return;
            } else {
                const msg = formatAiErrorMessage(data, "Unable to start interview.");
                const suffix = hadPreviousSession ? " Your previous interview session was preserved." : "";
                showInlineError(
                    setupErrorAlert,
                    setupErrorTitle,
                    setupErrorBody,
                    "Unable to start interview",
                    msg + suffix
                );
                setStartButtonLabel(hadPreviousSession ? "Start Replacement Interview" : "Start Interview");
                startBtn.disabled = false;
            }
        } catch (err) {
            const suffix = hadPreviousSession ? " Your previous interview session was preserved." : "";
            showInlineError(
                setupErrorAlert,
                setupErrorTitle,
                setupErrorBody,
                "Network error",
                "Could not reach the server to start the interview. Please check your connection and retry." + suffix
            );
            setStartButtonLabel(hadPreviousSession ? "Start Replacement Interview" : "Start Interview");
            startBtn.disabled = false;
        } finally {
            setupForm.removeAttribute("aria-busy");
            if (setupProgressNote) {
                setupProgressNote.textContent = "";
                setupProgressNote.classList.add("d-none");
            }
        }
    });

    // 3. Submit Answer — explicit state-driven sequencing (zero 600ms race, INT-11)
    chatForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        if (isSubmittingAnswer || isTransitioning) return;
        const rawAnswer = userAnswerInput.value;
        if (!rawAnswer || !rawAnswer.trim()) return;

        clearInlineError(composerErrorAlert, composerErrorBody);
        const submittedIdx = currentQuestionIndex;
        isSubmittingAnswer = true;
        isTransitioning = true;
        chatForm.setAttribute("aria-busy", "true");
        userAnswerInput.disabled = true;
        sendBtn.disabled = true;
        setButtonLoading(sendBtn, "Evaluating...");
        announceStatus(`Evaluating answer for question ${submittedIdx + 1}.`);

        const typingId = showTypingIndicator();
        let shouldUnlockComposer = true;

        try {
            const res = await fetch("/api/interview/answer", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": getCsrfToken(),
                },
                body: JSON.stringify({ answer: rawAnswer, question_index: submittedIdx }),
            });
            const data = await window.parseJsonSafe(res);

            removeTypingIndicator(typingId);

            if (res.ok && data.status === "success") {
                const answeredIdx = typeof data.answered_question_index === "number" ? data.answered_question_index : submittedIdx;
                // 1. Update completed answer & evaluation; expand latest rubric and collapse older ones
                appendUserBubbleToTurn(answeredIdx, rawAnswer);
                const isUnscored = Boolean(
                    data.feedback && (data.feedback.is_fallback || data.feedback.score_is_fallback || data.feedback.evaluation_status === "not_evaluable")
                );
                setTurnFeedbackCard(answeredIdx, data.feedback, {
                    isUnscored: isUnscored,
                    retryCount: 0,
                    expandRubric: true,
                });
                syncRubricDisclosures(answeredIdx);
                renderFollowupSlot(answeredIdx, null, Boolean(data.followup_eligible));

                // 2. Reset composer input & counter
                userAnswerInput.value = "";
                updateCharCounter();
                currentQuestionIndex = typeof data.question_index === "number" ? data.question_index : submittedIdx + 1;
                syncWorkflow(data.workflow);

                // 3. Render next question (or completion card) BEFORE unlocking composer
                if (data.is_complete) {
                    shouldUnlockComposer = false;
                    updateProgress(totalQuestions + 1);
                    if (chatComposer) chatComposer.classList.add("d-none");
                    appendCompletionSummary(data, true);
                } else {
                    const nextEl = appendQuestionBubble(currentQuestionIndex, data.next_question, null);
                    updateProgress(data.current_progress);
                    announceStatus(`Feedback ready for question ${answeredIdx + 1}. Question ${currentQuestionIndex + 1} of ${totalQuestions} ready.`);
                    scrollElementIntoView(nextEl);
                }
            } else {
                const msg = formatAiErrorMessage(data, "Evaluation failed. Please retry submitting your answer.");
                showInlineError(
                    composerErrorAlert,
                    composerErrorTitle,
                    composerErrorBody,
                    "Answer could not be evaluated",
                    `${msg} Your answer was preserved so you can retry.`,
                    userAnswerInput
                );
            }
        } catch (err) {
            removeTypingIndicator(typingId);
            showInlineError(
                composerErrorAlert,
                composerErrorTitle,
                composerErrorBody,
                "Network error",
                "Could not reach the server. Your answer was preserved so you can retry.",
                userAnswerInput
            );
        } finally {
            isSubmittingAnswer = false;
            isTransitioning = false;
            chatForm.removeAttribute("aria-busy");
            setSendButtonDefault();
            if (shouldUnlockComposer && currentQuestionIndex < totalQuestions) {
                userAnswerInput.disabled = false;
                sendBtn.disabled = false;
                userAnswerInput.focus();
            }
        }
    });
});
