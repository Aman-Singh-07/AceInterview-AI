document.addEventListener("DOMContentLoaded", () => {
    const MAX_ANSWER_CHARS = 10000;
    const WARN_ANSWER_CHARS = 9000;

    const setupSection = document.getElementById("setup-section");
    const chatSection = document.getElementById("chat-section");
    const setupForm = document.getElementById("setup-form");
    const chatForm = document.getElementById("chat-form");
    const chatComposer = document.getElementById("chat-composer");
    const chatHistory = document.getElementById("chat-history");
    const userAnswerInput = document.getElementById("user-answer");
    const charCounter = document.getElementById("answer-char-counter");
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
    const activeRetries = new Set();
    const activeFollowups = new Set();

    function getSelectedPresetRadio() {
        return presetRadios.find(r => r.checked) || null;
    }

    function updatePresetBadge(meta) {
        if (!presetBadge) return;
        const m = meta && typeof meta === "object" ? meta : {};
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

    function setButtonLoading(btn, label) {
        const spinner = document.createElement("span");
        spinner.className = "spinner-border spinner-border-sm";
        spinner.setAttribute("aria-hidden", "true");
        btn.replaceChildren(spinner, document.createTextNode(" " + label));
    }

    function updateCharCounter() {
        if (!userAnswerInput || !charCounter) return;
        const rawLen = userAnswerInput.value.length;
        const count = Math.min(rawLen, MAX_ANSWER_CHARS);
        const formatted = `${count.toLocaleString("en-US")} / 10,000 characters`;
        if (count >= MAX_ANSWER_CHARS) {
            charCounter.className = "char-counter small text-danger fw-semibold";
            charCounter.textContent = `${formatted} (limit reached)`;
            if (lastCounterMilestone !== "max") {
                lastCounterMilestone = "max";
                charCounter.setAttribute("aria-live", "assertive");
            }
        } else if (count >= WARN_ANSWER_CHARS) {
            charCounter.className = "char-counter small text-warning";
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
            if ((isSubmittingAnswer || isTransitioning) && (e.ctrlKey || e.metaKey) && e.key === "Enter") {
                e.preventDefault();
            }
        });
        updateCharCounter();
    }

    // --- State-driven turn helpers (zero duplicate question rendering) ---
    function getOrCreateTurn(qIdx) {
        let turn = chatHistory.querySelector(`[data-question-index="${qIdx}"]`);
        if (!turn) {
            turn = document.createElement("div");
            turn.className = "interview-turn";
            turn.setAttribute("data-question-index", String(qIdx));
            chatHistory.appendChild(turn);
        }
        return turn;
    }

    function appendQuestionBubble(qIdx, questionText) {
        const turn = getOrCreateTurn(qIdx);
        let qBubble = turn.querySelector(`[data-q-bubble="${qIdx}"]`);
        if (!qBubble) {
            qBubble = document.createElement("div");
            qBubble.className = "chat-bubble ai-msg shadow-sm";
            qBubble.setAttribute("data-q-bubble", String(qIdx));
            const icon = document.createElement("i");
            icon.className = "bi bi-robot text-ibm-blue me-2";
            icon.setAttribute("aria-hidden", "true");
            qBubble.appendChild(icon);
            qBubble.appendChild(document.createTextNode(" " + String(questionText)));
            turn.appendChild(qBubble);
        }
        return qBubble;
    }

    function appendUserBubbleToTurn(qIdx, answerText) {
        const turn = getOrCreateTurn(qIdx);
        let uBubble = turn.querySelector(`[data-user-bubble="${qIdx}"]`);
        if (!uBubble) {
            uBubble = document.createElement("div");
            uBubble.className = "chat-bubble user-msg shadow-sm";
            uBubble.setAttribute("data-user-bubble", String(qIdx));
            uBubble.textContent = String(answerText);
            turn.appendChild(uBubble);
        }
        return uBubble;
    }

    function buildFeedbackCardElement(feedback, qIdx, options = {}) {
        const isUnscored = Boolean(options.isUnscored);
        const retryCount = Number(options.retryCount || 0);
        const safeStrengths = Array.isArray(feedback.strengths) ? feedback.strengths : [String(feedback.strengths || "Feedback unavailable.")];
        const safeWeaknesses = Array.isArray(feedback.weaknesses) ? feedback.weaknesses : [String(feedback.weaknesses || "Feedback unavailable.")];

        const div = document.createElement("div");
        div.className = "chat-bubble ai-msg w-100 shadow-sm border-secondary";
        div.setAttribute("data-feedback-for", String(qIdx));

        const header = document.createElement("div");
        header.className = "d-flex flex-wrap justify-content-between align-items-center gap-2 mb-2 border-bottom border-secondary pb-2";

        const headerTitleWrap = document.createElement("div");
        headerTitleWrap.className = "d-flex flex-wrap align-items-center gap-2";

        const headerTitle = document.createElement("span");
        headerTitle.className = "fw-bold font-poppins";
        const headerIcon = document.createElement("i");
        headerIcon.className = "bi bi-graph-up-arrow text-ibm-blue";
        headerIcon.setAttribute("aria-hidden", "true");
        headerTitle.appendChild(headerIcon);
        headerTitle.appendChild(document.createTextNode(options.isSupplementary ? " Follow-up Feedback" : " AI Feedback"));
        headerTitleWrap.appendChild(headerTitle);

        if (feedback.rubric_type === "Technical" || feedback.rubric_type === "HR") {
            const rubricPill = document.createElement("span");
            rubricPill.className = "badge bg-dark-slate border border-secondary text-secondary";
            rubricPill.textContent = feedback.rubric_type === "HR" ? "HR Rubric" : "Technical Rubric";
            headerTitleWrap.appendChild(rubricPill);
        }

        if (retryCount > 0) {
            const retryBadge = document.createElement("span");
            retryBadge.className = "badge bg-info text-dark retry-badge";
            retryBadge.textContent = `Re-evaluated (Retry #${retryCount})`;
            headerTitleWrap.appendChild(retryBadge);
        }

        if (options.isSupplementary) {
            const suppBadge = document.createElement("span");
            suppBadge.className = "badge bg-dark-slate border border-info text-info retry-badge";
            suppBadge.textContent = "Supplementary Practice";
            headerTitleWrap.appendChild(suppBadge);
        }

        const evalStatus = feedback.evaluation_status || (feedback.is_fallback ? "fallback" : (feedback.is_partial ? "partial" : "valid"));
        const scoreBadge = document.createElement("span");
        scoreBadge.className = "badge bg-surface border border-secondary fs-6";
        if (evalStatus === "not_evaluable") {
            scoreBadge.className = "badge bg-warning text-dark fs-6";
            scoreBadge.textContent = "Not Evaluable (Not Scored)";
        } else if (feedback.is_fallback || feedback.score_is_fallback) {
            scoreBadge.className = "badge bg-warning text-dark fs-6";
            scoreBadge.textContent = "Fallback (Not Scored)";
        } else {
            scoreBadge.appendChild(document.createTextNode(feedback.is_partial ? "Partial Score: " : "Score: "));
            const scoreVal = document.createElement("span");
            scoreVal.className = "text-ibm-blue";
            scoreVal.textContent = `${feedback.score}/10`;
            scoreBadge.appendChild(scoreVal);
        }

        header.appendChild(headerTitleWrap);
        header.appendChild(scoreBadge);

        const row = document.createElement("div");
        row.className = "row font-inter mt-3";

        if (Array.isArray(feedback.dimensions) && feedback.dimensions.length > 0) {
            const rubricCol = document.createElement("div");
            rubricCol.className = "col-12 mb-3";
            const rubricBox = document.createElement("div");
            rubricBox.className = "rubric-breakdown";
            rubricBox.setAttribute("role", "region");
            rubricBox.setAttribute("aria-label", `${feedback.rubric_type || "Interview"} rubric breakdown`);

            const rubricHeader = document.createElement("div");
            rubricHeader.className = "d-flex flex-wrap justify-content-between align-items-center gap-2 mb-2";
            const rubricLabel = document.createElement("strong");
            rubricLabel.className = "text-light small text-uppercase";
            rubricLabel.textContent = "Rubric Breakdown";
            rubricHeader.appendChild(rubricLabel);

            if (typeof feedback.applicable_weight_total === "number" && typeof feedback.total_weight === "number" && feedback.applicable_weight_total < feedback.total_weight) {
                const covBadge = document.createElement("span");
                covBadge.className = "small text-secondary";
                covBadge.textContent = `Applicable coverage: ${feedback.applicable_weight_total}/${feedback.total_weight}`;
                rubricHeader.appendChild(covBadge);
            }
            rubricBox.appendChild(rubricHeader);

            feedback.dimensions.forEach(dim => {
                const dimRow = document.createElement("div");
                dimRow.className = "rubric-dim-row";

                const topLine = document.createElement("div");
                topLine.className = "d-flex flex-wrap justify-content-between align-items-center gap-2";

                const dimName = document.createElement("span");
                dimName.className = "fw-semibold text-light small";
                dimName.textContent = `${String(dim.label || dim.key || "")} (${dim.weight}%)`;

                const dimScore = document.createElement("span");
                if (dim.applicable === false) {
                    dimScore.className = "badge bg-dark-slate border border-secondary text-secondary";
                    dimScore.textContent = "Not Applicable";
                } else {
                    dimScore.className = "badge bg-dark-slate border border-ibm-blue text-ibm-blue";
                    dimScore.textContent = `${dim.rating} / 4`;
                }
                topLine.appendChild(dimName);
                topLine.appendChild(dimScore);

                const rationale = document.createElement("p");
                rationale.className = "small text-secondary mb-0 mt-1";
                rationale.textContent = String(dim.applicable === false ? (dim.non_applicable_reason || dim.rationale || "") : (dim.rationale || ""));

                dimRow.appendChild(topLine);
                dimRow.appendChild(rationale);
                rubricBox.appendChild(dimRow);
            });

            rubricCol.appendChild(rubricBox);
            row.appendChild(rubricCol);
        }

        const colStrengths = document.createElement("div");
        colStrengths.className = "col-md-6 mb-3";
        const strengthsLabel = document.createElement("strong");
        strengthsLabel.className = "text-light";
        strengthsLabel.textContent = "Strengths:";
        const strengthsList = document.createElement("ul");
        strengthsList.className = "list-unstyled mb-0 mt-1";
        safeStrengths.forEach(s => {
            const li = document.createElement("li");
            li.className = "text-success";
            const check = document.createElement("i");
            check.className = "bi bi-check2";
            check.setAttribute("aria-hidden", "true");
            li.appendChild(check);
            li.appendChild(document.createTextNode(" " + String(s)));
            strengthsList.appendChild(li);
        });
        colStrengths.appendChild(strengthsLabel);
        colStrengths.appendChild(strengthsList);

        const colWeaknesses = document.createElement("div");
        colWeaknesses.className = "col-md-6 mb-3";
        const weaknessesLabel = document.createElement("strong");
        weaknessesLabel.className = "text-light";
        weaknessesLabel.textContent = "Areas for Improvement:";
        const weaknessesList = document.createElement("ul");
        weaknessesList.className = "list-unstyled mb-0 mt-1";
        safeWeaknesses.forEach(w => {
            const li = document.createElement("li");
            li.className = "text-warning";
            const warn = document.createElement("i");
            warn.className = "bi bi-exclamation-triangle";
            warn.setAttribute("aria-hidden", "true");
            li.appendChild(warn);
            li.appendChild(document.createTextNode(" " + String(w)));
            weaknessesList.appendChild(li);
        });
        colWeaknesses.appendChild(weaknessesLabel);
        colWeaknesses.appendChild(weaknessesList);

        const colImproved = document.createElement("div");
        colImproved.className = "col-12 mt-2 pt-2 border-top border-secondary";
        const improvedLabel = document.createElement("strong");
        improvedLabel.className = "text-ibm-blue";
        const improvedIcon = document.createElement("i");
        improvedIcon.className = "bi bi-stars";
        improvedIcon.setAttribute("aria-hidden", "true");
        improvedLabel.appendChild(improvedIcon);
        improvedLabel.appendChild(document.createTextNode(" How to Improve Your Answer:"));
        const improvedSpan = document.createElement("span");
        improvedSpan.className = "text-light d-block mt-1";
        improvedSpan.textContent = String(feedback.improved_answer || "");
        colImproved.appendChild(improvedLabel);
        colImproved.appendChild(improvedSpan);

        const colTip = document.createElement("div");
        colTip.className = "col-12 mt-2 pt-2 border-top border-secondary";
        const tipLabel = document.createElement("strong");
        tipLabel.className = "text-info";
        const tipIcon = document.createElement("i");
        tipIcon.className = "bi bi-lightbulb";
        tipIcon.setAttribute("aria-hidden", "true");
        tipLabel.appendChild(tipIcon);
        tipLabel.appendChild(document.createTextNode(" Interview Tip:"));
        const tipSpan = document.createElement("span");
        tipSpan.className = "text-secondary";
        tipSpan.textContent = " " + String(feedback.interview_tip || "");
        colTip.appendChild(tipLabel);
        colTip.appendChild(tipSpan);

        row.appendChild(colStrengths);
        row.appendChild(colWeaknesses);
        row.appendChild(colImproved);
        row.appendChild(colTip);

        const studyCol = document.createElement("div");
        studyCol.className = "col-12 mt-2 pt-2 border-top border-secondary";
        studyCol.setAttribute("data-study-next-for", String(qIdx));
        const studyHeading = document.createElement("strong");
        studyHeading.className = "text-light d-block mb-1";
        const studyIcon = document.createElement("i");
        studyIcon.className = "bi bi-journal-bookmark text-ibm-blue me-1";
        studyIcon.setAttribute("aria-hidden", "true");
        studyHeading.appendChild(studyIcon);
        studyHeading.appendChild(document.createTextNode("Study next:"));
        studyCol.appendChild(studyHeading);

        const studyItems = Array.isArray(feedback.study_next) ? feedback.study_next : [];
        const studyStatus = feedback.study_next_status || (studyItems.length ? "available" : "unavailable");
        if (studyItems.length > 0) {
            const kindLabels = {
                demonstrated_gap: ["Demonstrated gap", "bg-danger-subtle text-danger border border-danger"],
                not_demonstrated: ["Not demonstrated in this answer", "bg-warning-subtle text-warning border border-warning"],
                additional_practice: ["Additional practice", "bg-info-subtle text-info border border-info"],
            };
            const list = document.createElement("ul");
            list.className = "list-unstyled mb-0 d-flex flex-column gap-2";
            studyItems.slice(0, 3).forEach(item => {
                if (!item || typeof item !== "object" || !item.topic) return;
                const li = document.createElement("li");
                li.className = "study-next-item p-2 rounded border border-secondary bg-dark-slate";
                const top = document.createElement("div");
                top.className = "d-flex flex-wrap align-items-center gap-2";
                const topicEl = document.createElement("span");
                topicEl.className = "fw-semibold text-light small";
                topicEl.textContent = String(item.topic);
                top.appendChild(topicEl);

                const kSpec = kindLabels[item.kind] || kindLabels.additional_practice;
                const kindBadge = document.createElement("span");
                kindBadge.className = `badge ${kSpec[1]}`;
                kindBadge.textContent = kSpec[0];
                top.appendChild(kindBadge);

                if (item.source === "deterministic_fallback") {
                    const srcBadge = document.createElement("span");
                    srcBadge.className = "badge bg-dark-slate border border-secondary text-secondary";
                    srcBadge.textContent = "Local fallback mapping";
                    top.appendChild(srcBadge);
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
                msg.textContent = "Study recommendations are unavailable because AI is not configured (ai_not_configured).";
            } else {
                msg.textContent = "Study recommendations are unavailable for this response.";
            }
            studyCol.appendChild(msg);
        }
        row.appendChild(studyCol);

        div.appendChild(header);
        div.appendChild(row);

        if (options.isSupplementary) {
            const note = document.createElement("p");
            note.className = "small text-secondary mt-2 mb-0 pt-2 border-top border-secondary";
            note.textContent = "Supplementary practice feedback — not included in your official interview score.";
            div.appendChild(note);
        }

        if (isUnscored && !options.isSupplementary) {
            const retryWrap = document.createElement("div");
            retryWrap.className = "mt-3 pt-2 border-top border-secondary";
            const retryBtn = document.createElement("button");
            retryBtn.type = "button";
            retryBtn.className = "btn btn-warning text-dark btn-sm rounded-pill px-3";
            retryBtn.id = `retry-unscored-btn-${qIdx}`;
            retryBtn.textContent = `Retry Evaluation (Q${qIdx + 1})`;
            retryBtn.addEventListener("click", () => retryUnscoredQuestion(qIdx, retryBtn));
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
            const btnWrap = document.createElement("div");
            btnWrap.className = "mb-3";
            const genBtn = document.createElement("button");
            genBtn.type = "button";
            genBtn.className = "btn btn-outline-light btn-sm rounded-pill px-3";
            genBtn.id = `followup-gen-btn-${qIdx}`;
            genBtn.textContent = `Practice Follow-up (Q${qIdx + 1})`;
            genBtn.addEventListener("click", () => requestFollowup(qIdx, genBtn));
            btnWrap.appendChild(genBtn);
            slot.appendChild(btnWrap);
            return;
        }

        const card = document.createElement("div");
        card.className = "followup-card";

        const title = document.createElement("div");
        title.className = "d-flex flex-wrap justify-content-between align-items-center gap-2 mb-2";
        const label = document.createElement("strong");
        label.className = "text-info small text-uppercase";
        label.textContent = `Adaptive Follow-up (Q${qIdx + 1} Practice)`;
        const statusBadge = document.createElement("span");
        statusBadge.className = "badge bg-dark-slate border border-secondary text-secondary";
        statusBadge.textContent = followupRecord.status === "answered"
            ? "Answered (Supplementary)"
            : (followupRecord.status === "skipped" ? "Skipped" : "Optional Practice");
        title.appendChild(label);
        title.appendChild(statusBadge);
        card.appendChild(title);

        const qPara = document.createElement("p");
        qPara.className = "text-light mb-2";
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
            const ansBubble = document.createElement("div");
            ansBubble.className = "chat-bubble user-msg shadow-sm mb-2";
            ansBubble.textContent = String(followupRecord.answer || "");
            card.appendChild(ansBubble);
            if (followupRecord.feedback) {
                card.appendChild(buildFeedbackCardElement(followupRecord.feedback, `fu-${qIdx}`, { isSupplementary: true }));
            }
            slot.appendChild(card);
            return;
        }

        // Offered follow-up: allow answering or skipping
        const note = document.createElement("p");
        note.className = "small text-secondary mb-2";
        note.textContent = "Optional supplementary question — feedback is separate and does not alter your official score.";
        card.appendChild(note);

        const form = document.createElement("form");
        const labelEl = document.createElement("label");
        labelEl.className = "visually-hidden";
        labelEl.setAttribute("for", `followup-input-${qIdx}`);
        labelEl.textContent = `Answer follow-up for question ${qIdx + 1}`;
        const textarea = document.createElement("textarea");
        textarea.id = `followup-input-${qIdx}`;
        textarea.className = "form-control border-secondary form-dark mb-2";
        textarea.rows = 2;
        textarea.maxLength = MAX_ANSWER_CHARS;
        textarea.placeholder = "Write your follow-up answer...";
        textarea.required = true;

        const actions = document.createElement("div");
        actions.className = "d-flex flex-wrap gap-2";
        const submitBtn = document.createElement("button");
        submitBtn.type = "submit";
        submitBtn.className = "btn btn-ibm-blue btn-sm rounded-pill px-3";
        submitBtn.textContent = "Submit Follow-up";
        const skipBtn = document.createElement("button");
        skipBtn.type = "button";
        skipBtn.className = "btn btn-outline-secondary btn-sm rounded-pill px-3";
        skipBtn.textContent = "Skip Follow-up";
        skipBtn.addEventListener("click", () => skipFollowup(qIdx, skipBtn, submitBtn, textarea));

        actions.appendChild(submitBtn);
        actions.appendChild(skipBtn);
        form.appendChild(labelEl);
        form.appendChild(textarea);
        form.appendChild(actions);
        form.addEventListener("submit", (e) => {
            e.preventDefault();
            submitFollowupAnswer(qIdx, textarea, submitBtn, skipBtn);
        });
        card.appendChild(form);
        slot.appendChild(card);
    }

    async function requestFollowup(qIdx, btn) {
        if (activeFollowups.has(qIdx)) return;
        activeFollowups.add(qIdx);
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
                const inputEl = document.getElementById(`followup-input-${qIdx}`);
                if (inputEl) inputEl.focus();
            } else {
                window.showToast(data.message || "Could not generate a follow-up question.");
                btn.disabled = false;
                btn.textContent = `Practice Follow-up (Q${qIdx + 1})`;
            }
        } catch (err) {
            window.showToast("Network error generating follow-up. Please try again.");
            btn.disabled = false;
            btn.textContent = `Practice Follow-up (Q${qIdx + 1})`;
        } finally {
            activeFollowups.delete(qIdx);
        }
    }

    async function submitFollowupAnswer(qIdx, textarea, submitBtn, skipBtn) {
        if (activeFollowups.has(qIdx)) return;
        const ans = textarea.value;
        if (!ans || !ans.trim()) return;
        activeFollowups.add(qIdx);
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
            } else {
                window.showToast(data.message || "Could not evaluate follow-up answer.");
                textarea.disabled = false;
                submitBtn.disabled = false;
                skipBtn.disabled = false;
                submitBtn.textContent = "Submit Follow-up";
            }
        } catch (err) {
            window.showToast("Network error submitting follow-up. Please try again.");
            textarea.disabled = false;
            submitBtn.disabled = false;
            skipBtn.disabled = false;
            submitBtn.textContent = "Submit Follow-up";
        } finally {
            activeFollowups.delete(qIdx);
        }
    }

    async function skipFollowup(qIdx, skipBtn, submitBtn, textarea) {
        if (activeFollowups.has(qIdx)) return;
        activeFollowups.add(qIdx);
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
            } else {
                window.showToast(data.message || "Could not skip follow-up.");
                skipBtn.disabled = false;
                submitBtn.disabled = false;
                textarea.disabled = false;
            }
        } catch (err) {
            window.showToast("Network error skipping follow-up.");
            skipBtn.disabled = false;
            submitBtn.disabled = false;
            textarea.disabled = false;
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

        let variant = "alert-info";
        let iconClass = "bi-info-circle-fill";
        let message = "";

        if (genStatus === "fallback" || data.is_fallback || meta.questions_is_fallback) {
            variant = "alert-warning";
            iconClass = "bi-exclamation-triangle-fill";
            message = "Fallback practice mode: AI question generation could not return valid questions, so generic practice prompts are shown. Completing this session will be marked provisional and will not unlock the 90-day roadmap.";
        } else if (genStatus === "partial" || data.is_partial || meta.questions_is_partial) {
            variant = "alert-warning";
            iconClass = "bi-exclamation-triangle-fill";
            message = `Partial question generation: ${validCount} of ${total} questions were generated by AI and ${fallbackCount} used fallback prompts. This session is provisional for practice and will not unlock the 90-day roadmap.`;
        } else if (personalized) {
            variant = "alert-success";
            iconClass = "bi-check-circle-fill";
            message = "Personalized interview questions generated from your verified resume profile.";
        } else {
            variant = "alert-info";
            iconClass = "bi-info-circle-fill";
            const roleLabel = meta.interview_role ? ` for ${meta.interview_role}` : "";
            message = `Role-only interview${roleLabel} — questions are not personalized from a resume.`;
        }

        banner.className = `alert ${variant} d-flex align-items-start gap-2 mb-3`;
        banner.replaceChildren();
        const icon = document.createElement("i");
        icon.className = `bi ${iconClass} mt-1`;
        icon.setAttribute("aria-hidden", "true");
        const span = document.createElement("span");
        span.textContent = message;
        banner.appendChild(icon);
        banner.appendChild(span);
    }

    function clearResolvedPrereqFlashes(stages) {
        stages.forEach(stage => {
            document.querySelectorAll(`[data-flash-prereq="${stage}"]`).forEach(el => el.remove());
        });
        const container = document.getElementById("flash-container");
        if (container && container.children.length === 0) container.remove();
    }

    async function retryUnscoredQuestion(idx, btn) {
        if (activeRetries.has(idx)) return;
        activeRetries.add(idx);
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
                });
                if (data.followup_eligible) {
                    renderFollowupSlot(idx, null, true);
                }
                const oldCard = document.getElementById("interview-completion-card");
                if (data.is_complete || oldCard) {
                    if (oldCard) oldCard.remove();
                    if (data.is_complete) {
                        appendCompletionSummary(data);
                    }
                }
                syncWorkflow(data.workflow);
                const newCard = chatHistory.querySelector(`[data-feedback-for="${idx}"]`);
                if (newCard) {
                    newCard.setAttribute("tabindex", "-1");
                    newCard.focus();
                }
            } else {
                window.showToast(data.message || "Retry failed. Your previous feedback was preserved.");
                btn.disabled = false;
                btn.textContent = origLabel || `Retry Evaluation (Q${idx + 1})`;
            }
        } catch (err) {
            window.showToast("Network error retrying question. Your previous feedback was preserved.");
            btn.disabled = false;
            btn.textContent = origLabel || `Retry Evaluation (Q${idx + 1})`;
        } finally {
            activeRetries.delete(idx);
        }
    }

    function appendCompletionSummary(completionData) {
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
        syncWorkflow(workflow);
        if (workflow && workflow.roadmap_unlocked) {
            clearResolvedPrereqFlashes(["interview", "roadmap"]);
        } else if (isCompleted) {
            clearResolvedPrereqFlashes(["interview"]);
        }

        const div = document.createElement("div");
        div.id = "interview-completion-card";
        div.className = "chat-bubble ai-msg w-100 shadow-sm border-ibm-blue";

        const title = document.createElement("h5");
        title.className = "font-poppins fw-bold mb-2";
        const icon = document.createElement("i");
        icon.className = isCompleted ? "bi bi-check-circle-fill text-success me-2" : "bi bi-exclamation-triangle-fill text-warning me-2";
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

        const summary = document.createElement("p");
        summary.className = "text-secondary mb-3";
        if (isProvisional) {
            const pText = (practiceScore !== null && practiceScore !== undefined) ? ` Practice average: ${practiceScore}%.` : "";
            summary.textContent = `Your answers and feedback are preserved above.${pText} Because this session used fallback or partial questions, it does not record an official score or unlock the 90-day roadmap. Start a new interview to complete an official assessment.`;
        } else if (!isCompleted && scoredCount > 0 && unscoredCount > 0) {
            const avgText = (partialAvg !== null && partialAvg !== undefined) ? ` Scored answers average: ${partialAvg}%.` : "";
            summary.textContent = `Your valid feedback and scores are preserved above.${avgText} Use the Retry Evaluation button on the unscored question card(s) above or restart the interview to record an official score.`;
        } else if (!isCompleted) {
            summary.textContent = "Your session finished, but fallback or not-evaluable results were excluded from an official score. Use Retry Evaluation above or restart the interview.";
        } else if (workflow && workflow.roadmap_unlocked) {
            summary.textContent = `Overall Interview Score: ${overallScore}%. Both assessments are complete — your 90-day roadmap is now unlocked.`;
        } else {
            summary.textContent = `Overall Interview Score: ${overallScore}%. Complete the Coding Challenge next to unlock your 90-day roadmap.`;
        }

        const actions = document.createElement("div");
        actions.className = "d-flex flex-wrap gap-2";

        if (isCompleted && workflow && workflow.roadmap_unlocked) {
            const roadmapLink = document.createElement("a");
            roadmapLink.id = "proceed-to-roadmap-btn";
            roadmapLink.href = "/roadmap";
            roadmapLink.className = "btn btn-ibm-blue rounded-pill px-4";
            roadmapLink.textContent = "Generate My Roadmap";
            actions.appendChild(roadmapLink);

            const codingLink = document.createElement("a");
            codingLink.id = "proceed-to-coding-btn";
            codingLink.href = "/coding";
            codingLink.className = "btn btn-outline-light rounded-pill px-4";
            codingLink.textContent = "Retry Coding Challenge";
            actions.appendChild(codingLink);

            if (workflow.report_unlocked) {
                const reportLink = document.createElement("a");
                reportLink.href = "/report";
                reportLink.className = "btn btn-outline-light rounded-pill px-4";
                reportLink.textContent = "View Final Report";
                actions.appendChild(reportLink);
            }
        } else if (isCompleted) {
            const proceedLink = document.createElement("a");
            proceedLink.id = "proceed-to-coding-btn";
            proceedLink.href = "/coding";
            proceedLink.className = "btn btn-ibm-blue rounded-pill px-4";
            proceedLink.textContent = "Continue to Coding Challenge";
            actions.appendChild(proceedLink);
        } else {
            const proceedLink = document.createElement("a");
            proceedLink.id = "proceed-to-coding-btn";
            proceedLink.href = "/coding";
            proceedLink.className = "btn btn-outline-light rounded-pill px-4";
            proceedLink.textContent = "Continue to Coding Challenge";
            actions.appendChild(proceedLink);
        }

        const restartBtn = document.createElement("button");
        restartBtn.type = "button";
        restartBtn.className = isCompleted ? "btn btn-outline-secondary rounded-pill px-4" : "btn btn-outline-light rounded-pill px-4";
        restartBtn.textContent = isCompleted ? "Start New Interview" : "Restart Interview";
        restartBtn.addEventListener("click", () => {
            setupSection.classList.remove("d-none");
            chatSection.classList.add("d-none");
            chatComposer.classList.remove("d-none");
            startBtn.textContent = "Start Interview";
            startBtn.disabled = false;
            const roleHeading = setupForm.querySelector("#int-type");
            if (roleHeading) roleHeading.focus();
        });

        actions.appendChild(restartBtn);
        div.appendChild(title);
        div.appendChild(summary);
        div.appendChild(actions);
        chatHistory.appendChild(div);
        scrollToBottom();
    }

    function showTypingIndicator() {
        const id = "typing-" + Date.now();
        const div = document.createElement("div");
        div.id = id;
        div.className = "chat-bubble ai-msg shadow-sm";
        ["typing-dot", "typing-dot mx-1", "typing-dot"].forEach(cls => {
            const dot = document.createElement("div");
            dot.className = cls;
            div.appendChild(dot);
        });
        chatHistory.appendChild(div);
        scrollToBottom();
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

    function scrollToBottom() {
        chatHistory.scrollTop = chatHistory.scrollHeight;
    }

    function restoreInterviewState(stateData) {
        if (!stateData || !stateData.has_active_interview || !Array.isArray(stateData.questions) || stateData.questions.length === 0) {
            return;
        }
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
        const answeredSet = new Set();

        (stateData.results || []).forEach(item => {
            const qIdx = item.question_index;
            answeredSet.add(qIdx);
            appendQuestionBubble(qIdx, item.question);
            appendUserBubbleToTurn(qIdx, item.answer);
            setTurnFeedbackCard(qIdx, item.feedback || {}, {
                isUnscored: unscoredSet.has(qIdx),
                retryCount: item.retry_count || 0,
            });
            renderFollowupSlot(qIdx, followups[String(qIdx)] || null, Boolean(item.followup_eligible));
        });

        const isFinalized = stateData.interview_status !== "in_progress";
        if (!isFinalized && stateData.next_question) {
            const missingList = Array.isArray(stateData.missing_indices) ? stateData.missing_indices : [];
            const nextIdx = missingList.length > 0 ? missingList[0] : currentQuestionIndex;
            currentQuestionIndex = nextIdx;
            if (!answeredSet.has(nextIdx)) {
                appendQuestionBubble(nextIdx, stateData.next_question);
            }
            updateProgress(nextIdx + 1);
            chatComposer.classList.remove("d-none");
            userAnswerInput.disabled = false;
            sendBtn.disabled = false;
        } else {
            updateProgress(totalQuestions + 1);
            chatComposer.classList.add("d-none");
            appendCompletionSummary(stateData);
        }
        scrollToBottom();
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
                window.showToast("Please select a target role before starting a role-only interview.");
                intRoleSelect.focus();
                return;
            }
            payload.role = selectedRole;
            const opt = intRoleSelect.options[intRoleSelect.selectedIndex];
            const isCustom = selectedRole === "Other / Custom" || (opt && opt.getAttribute("data-role-id") === "custom");
            if (isCustom) {
                const customVal = intCustomRoleInput ? intCustomRoleInput.value.trim() : "";
                if (!customVal) {
                    window.showToast("Please enter a custom target role.");
                    if (intCustomRoleInput) intCustomRoleInput.focus();
                    return;
                }
                payload.custom_role = customVal;
            }
            if (intSenioritySelect) {
                payload.seniority = intSenioritySelect.value || "unspecified";
            }
        }

        setButtonLoading(startBtn, "Preparing your interview...");
        startBtn.disabled = true;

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
                totalQuestions = data.total_questions;
                currentQuestionIndex = 0;
                document.getElementById("total-q-num").textContent = totalQuestions;

                syncWorkflow(data.workflow);
                chatHistory.replaceChildren();
                chatComposer.classList.remove("d-none");
                userAnswerInput.value = "";
                updateCharCounter();

                setupSection.classList.add("d-none");
                chatSection.classList.remove("d-none");
                updatePresetBadge(data.interview_metadata);
                renderGenerationBanner(data);
                appendQuestionBubble(0, data.first_question);
                updateProgress(1);
                userAnswerInput.disabled = false;
                sendBtn.disabled = false;
                userAnswerInput.focus();
            } else if (res.status === 403 && data.redirect) {
                window.location.href = data.redirect;
                return;
            } else {
                window.showToast(formatAiErrorMessage(data, "Unable to start interview."));
                startBtn.textContent = "Start Interview";
                startBtn.disabled = false;
            }
        } catch (err) {
            window.showToast("Network error starting interview. Please try again.");
            startBtn.textContent = "Start Interview";
            startBtn.disabled = false;
        }
    });

    // 3. Submit Answer — explicit state-driven sequencing (zero 600ms race, INT-11)
    chatForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        if (isSubmittingAnswer || isTransitioning) return;
        const rawAnswer = userAnswerInput.value;
        if (!rawAnswer || !rawAnswer.trim()) return;

        const submittedIdx = currentQuestionIndex;
        isSubmittingAnswer = true;
        isTransitioning = true;
        userAnswerInput.disabled = true;
        sendBtn.disabled = true;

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
                // 1. Update completed answer & evaluation
                appendUserBubbleToTurn(answeredIdx, rawAnswer);
                const isUnscored = Boolean(
                    data.feedback && (data.feedback.is_fallback || data.feedback.score_is_fallback || data.feedback.evaluation_status === "not_evaluable")
                );
                setTurnFeedbackCard(answeredIdx, data.feedback, {
                    isUnscored: isUnscored,
                    retryCount: 0,
                });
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
                    appendCompletionSummary(data);
                } else {
                    appendQuestionBubble(currentQuestionIndex, data.next_question);
                    updateProgress(data.current_progress);
                    scrollToBottom();
                }
            } else {
                window.showToast(formatAiErrorMessage(data, "Evaluation failed. Please retry submitting your answer."));
            }
        } catch (err) {
            removeTypingIndicator(typingId);
            window.showToast("Network error. Your answer was preserved so you can retry.");
        } finally {
            isSubmittingAnswer = false;
            isTransitioning = false;
            if (shouldUnlockComposer && currentQuestionIndex < totalQuestions) {
                userAnswerInput.disabled = false;
                sendBtn.disabled = false;
                userAnswerInput.focus();
            }
        }
    });
});
