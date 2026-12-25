document.addEventListener("DOMContentLoaded", () => {
    const setupSection = document.getElementById("setup-section");
    const chatSection = document.getElementById("chat-section");
    const setupForm = document.getElementById("setup-form");
    const chatForm = document.getElementById("chat-form");
    const chatComposer = document.getElementById("chat-composer");
    const chatHistory = document.getElementById("chat-history");
    const userAnswerInput = document.getElementById("user-answer");
    const startBtn = document.getElementById("start-btn");
    const sendBtn = document.getElementById("send-btn");
    
    let totalQuestions = 0;
    let currentQuestionIndex = 0;
    let isSubmittingAnswer = false;

    function setButtonLoading(btn, label) {
        const spinner = document.createElement("span");
        spinner.className = "spinner-border spinner-border-sm";
        btn.replaceChildren(spinner, document.createTextNode(" " + label));
    }

    // 1. Start Interview
    setupForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        setButtonLoading(startBtn, "Preparing your interview...");
        startBtn.disabled = true;

        const payload = {
            type: document.getElementById("int-type").value,
            difficulty: document.getElementById("int-diff").value,
            num_questions: document.getElementById("int-count").value
        };

        try {
            const res = await fetch('/api/interview/start', {
                method: 'POST',
                headers: { 
                    'Content-Type': 'application/json',
                    'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').getAttribute('content')
                },
                body: JSON.stringify(payload)
            });
            const data = await window.parseJsonSafe(res);
            
            if (res.ok && data.status === 'success') {
                totalQuestions = data.total_questions;
                currentQuestionIndex = 0;
                document.getElementById("total-q-num").textContent = totalQuestions;

                syncNavStage("roadmap", false, "/roadmap", "Roadmap", false);
                syncNavStage("report", false, "/report", "Report", false);

                setupSection.classList.add("d-none");
                chatSection.classList.remove("d-none");
                if (data.is_fallback) {
                    appendAIMessage("Note: Using fallback interview questions because AI output could not be parsed cleanly.");
                }
                appendAIMessage(data.first_question);
                updateProgress(1);
            } else if (res.status === 403 && data.redirect) {
                window.location.href = data.redirect;
                return;
            } else {
                window.showToast("Error: " + (data.message || "Unable to start interview."));
                startBtn.textContent = 'Start Interview';
                startBtn.disabled = false;
            }
        } catch (err) {
            window.showToast("Network error starting interview. Please try again.");
            startBtn.textContent = 'Start Interview';
            startBtn.disabled = false;
        }
    });

    // 2. Submit Answer
    chatForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        if (isSubmittingAnswer) return;
        const answerText = userAnswerInput.value.trim();
        if (!answerText) return;

        isSubmittingAnswer = true;
        userAnswerInput.disabled = true;
        sendBtn.disabled = true;

        const typingId = showTypingIndicator();

        try {
            const res = await fetch('/api/interview/answer', {
                method: 'POST',
                headers: { 
                    'Content-Type': 'application/json',
                    'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').getAttribute('content')
                },
                body: JSON.stringify({ answer: answerText, question_index: currentQuestionIndex })
            });
            const data = await window.parseJsonSafe(res);
            
            removeTypingIndicator(typingId);
            
            if (res.ok && data.status === 'success') {
                appendUserMessage(answerText);
                userAnswerInput.value = "";
                appendFeedbackCard(data.feedback);
                currentQuestionIndex = typeof data.question_index === 'number'
                    ? data.question_index
                    : currentQuestionIndex + 1;
                
                if (data.is_complete) {
                    updateProgress(totalQuestions + 1);
                    if (chatComposer) chatComposer.classList.add("d-none");
                    appendCompletionSummary(data);
                } else {
                    setTimeout(() => {
                        appendAIMessage(data.next_question);
                        updateProgress(data.current_progress);
                    }, 600);
                }
            } else {
                window.showToast(data.message || "Evaluation failed. Please retry submitting your answer.");
            }
        } catch (err) {
            removeTypingIndicator(typingId);
            window.showToast("Network error. Your answer was preserved so you can retry.");
        } finally {
            isSubmittingAnswer = false;
            if (currentQuestionIndex < totalQuestions) {
                userAnswerInput.disabled = false;
                sendBtn.disabled = false;
                userAnswerInput.focus();
            }
        }
    });

    // --- UI Helper Functions ---
    function appendAIMessage(text) {
        const div = document.createElement("div");
        div.className = "chat-bubble ai-msg shadow-sm";
        const icon = document.createElement("i");
        icon.className = "bi bi-robot text-ibm-blue me-2";
        div.appendChild(icon);
        div.appendChild(document.createTextNode(" " + String(text)));
        chatHistory.appendChild(div);
        scrollToBottom();
    }

    function appendUserMessage(text) {
        const div = document.createElement("div");
        div.className = "chat-bubble user-msg shadow-sm";
        div.textContent = String(text);
        chatHistory.appendChild(div);
        scrollToBottom();
    }

    function appendFeedbackCard(feedback) {
        const safeStrengths = Array.isArray(feedback.strengths) ? feedback.strengths : [String(feedback.strengths || "Good effort.")];
        const safeWeaknesses = Array.isArray(feedback.weaknesses) ? feedback.weaknesses : [String(feedback.weaknesses || "Keep practicing.")];

        const div = document.createElement("div");
        div.className = "chat-bubble ai-msg w-100 shadow-sm border-secondary";

        const header = document.createElement("div");
        header.className = "d-flex justify-content-between align-items-center mb-2 border-bottom border-secondary pb-2";

        const headerTitle = document.createElement("span");
        headerTitle.className = "fw-bold font-poppins";
        const headerIcon = document.createElement("i");
        headerIcon.className = "bi bi-graph-up-arrow text-ibm-blue";
        headerTitle.appendChild(headerIcon);
        headerTitle.appendChild(document.createTextNode(" AI Feedback"));

        const scoreBadge = document.createElement("span");
        scoreBadge.className = "badge bg-surface border border-secondary fs-6";
        if (feedback.is_fallback || feedback.score_is_fallback) {
            scoreBadge.className = "badge bg-warning text-dark fs-6";
            scoreBadge.textContent = "Fallback (Not Scored)";
        } else {
            scoreBadge.appendChild(document.createTextNode(feedback.is_partial ? "Partial Score: " : "Score: "));
            const scoreVal = document.createElement("span");
            scoreVal.className = "text-ibm-blue";
            scoreVal.textContent = `${feedback.score}/10`;
            scoreBadge.appendChild(scoreVal);
        }

        header.appendChild(headerTitle);
        header.appendChild(scoreBadge);

        const row = document.createElement("div");
        row.className = "row font-inter mt-3";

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

        div.appendChild(header);
        div.appendChild(row);
        chatHistory.appendChild(div);
        scrollToBottom();
    }

    function syncNavStage(stage, unlocked, href, label, completed) {
        const item = document.querySelector(`[data-nav-stage="${stage}"]`);
        if (!item) return;
        item.replaceChildren();
        if (unlocked) {
            const a = document.createElement("a");
            a.className = "nav-link" + (window.location.pathname === href ? " active" : "");
            if (window.location.pathname === href) a.setAttribute("aria-current", "page");
            a.href = href;
            a.appendChild(document.createTextNode(label));
            if (completed) {
                const icon = document.createElement("i");
                icon.className = "bi bi-check-circle-fill text-success small ms-1";
                icon.setAttribute("aria-hidden", "true");
                const sr = document.createElement("span");
                sr.className = "visually-hidden";
                sr.textContent = " (Completed)";
                a.appendChild(document.createTextNode(" "));
                a.appendChild(icon);
                a.appendChild(sr);
            }
            item.appendChild(a);
        } else {
            const span = document.createElement("span");
            span.className = "nav-link disabled";
            span.setAttribute("aria-disabled", "true");
            const lock = document.createElement("i");
            lock.className = "bi bi-lock small me-1";
            lock.setAttribute("aria-hidden", "true");
            span.appendChild(lock);
            span.appendChild(document.createTextNode(label));
            item.appendChild(span);
        }
    }

    function clearResolvedPrereqFlashes(stages) {
        stages.forEach(stage => {
            document.querySelectorAll(`[data-flash-prereq="${stage}"]`).forEach(el => el.remove());
        });
        const container = document.getElementById("flash-container");
        if (container && container.children.length === 0) container.remove();
    }

    async function retryUnscoredQuestion(idx, btn) {
        btn.disabled = true;
        setButtonLoading(btn, "Retrying...");
        try {
            const res = await fetch('/api/interview/retry-question', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').getAttribute('content')
                },
                body: JSON.stringify({ question_index: idx })
            });
            const data = await window.parseJsonSafe(res);
            if (res.ok && data.status === 'success') {
                appendFeedbackCard(data.feedback);
                const oldCard = document.getElementById("interview-completion-card");
                if (oldCard) oldCard.remove();
                appendCompletionSummary(data);
            } else {
                window.showToast(data.message || "Retry failed. Your valid scores were preserved.");
                btn.disabled = false;
                btn.textContent = `Retry Unscored Q${idx + 1}`;
            }
        } catch (err) {
            window.showToast("Network error retrying question. Please try again.");
            btn.disabled = false;
            btn.textContent = `Retry Unscored Q${idx + 1}`;
        }
    }

    function appendCompletionSummary(completionData) {
        const overallScore = completionData.overall_interview_score;
        const interviewStatus = completionData.interview_status;
        const workflow = completionData.workflow || null;
        const scoredCount = completionData.interview_scored_count;
        const unscoredCount = completionData.interview_unscored_count || 0;
        const partialAvg = completionData.interview_partial_average;
        const unscoredIndices = Array.isArray(completionData.unscored_indices) ? completionData.unscored_indices : [];

        const isCompleted = interviewStatus === "completed" && overallScore !== null && overallScore !== undefined && unscoredCount === 0;
        syncNavStage("interview", true, "/interview", "Interview", isCompleted);
        if (workflow && workflow.roadmap_unlocked) {
            syncNavStage("roadmap", true, "/roadmap", "Roadmap", false);
            clearResolvedPrereqFlashes(["interview", "roadmap"]);
        } else {
            syncNavStage("roadmap", false, "/roadmap", "Roadmap", false);
            if (isCompleted) clearResolvedPrereqFlashes(["interview"]);
        }
        if (workflow && !workflow.report_unlocked) {
            syncNavStage("report", false, "/report", "Report", false);
        }

        const div = document.createElement("div");
        div.id = "interview-completion-card";
        div.className = "chat-bubble ai-msg w-100 shadow-sm border-ibm-blue";

        const title = document.createElement("h5");
        title.className = "font-poppins fw-bold mb-2";
        const icon = document.createElement("i");
        icon.className = isCompleted ? "bi bi-check-circle-fill text-success me-2" : "bi bi-exclamation-triangle-fill text-warning me-2";
        title.appendChild(icon);
        const totalEvaluated = (typeof scoredCount === "number" ? scoredCount : 0) + unscoredCount;
        title.appendChild(document.createTextNode(
            isCompleted
                ? "Interview Completed"
                : (scoredCount > 0 && unscoredCount > 0
                    ? `Interview Incomplete (${scoredCount} of ${totalEvaluated} Scored)`
                    : "Interview Finished (Not Scored)")
        ));

        const summary = document.createElement("p");
        summary.className = "text-secondary mb-3";
        if (!isCompleted && scoredCount > 0 && unscoredCount > 0) {
            const avgText = (partialAvg !== null && partialAvg !== undefined) ? ` Scored answers average: ${partialAvg}%.` : "";
            summary.textContent = `Your valid feedback and scores are preserved above.${avgText} Retry the unscored question(s) below or restart the interview to record an official score and unlock downstream stages.`;
        } else if (!isCompleted) {
            summary.textContent = "Your session finished, but fallback evaluations were excluded from an official score. Please retry the unscored question(s) or restart the interview to count this stage as completed.";
        } else if (workflow && workflow.roadmap_unlocked) {
            summary.textContent = `Overall Interview Score: ${overallScore}%. Both assessments are complete — your 90-day roadmap is now unlocked.`;
        } else {
            summary.textContent = `Overall Interview Score: ${overallScore}%. Complete the Coding Challenge next to unlock your 90-day roadmap.`;
        }

        const actions = document.createElement("div");
        actions.className = "d-flex flex-wrap gap-2";

        if (!isCompleted && unscoredIndices.length > 0) {
            unscoredIndices.forEach(idx => {
                const retryQBtn = document.createElement("button");
                retryQBtn.type = "button";
                retryQBtn.id = `retry-unscored-btn-${idx}`;
                retryQBtn.className = "btn btn-warning text-dark rounded-pill px-4";
                retryQBtn.textContent = `Retry Unscored Q${idx + 1}`;
                retryQBtn.addEventListener("click", () => retryUnscoredQuestion(idx, retryQBtn));
                actions.appendChild(retryQBtn);
            });
        }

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
        restartBtn.addEventListener("click", () => window.location.reload());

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

    window.addEventListener('beforeunload', () => {
        if (window.interviewRedirectTimer) {
            clearTimeout(window.interviewRedirectTimer);
        }
    });
});