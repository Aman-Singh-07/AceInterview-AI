document.addEventListener("DOMContentLoaded", () => {
    const setupSection = document.getElementById("setup-section");
    const chatSection = document.getElementById("chat-section");
    const setupForm = document.getElementById("setup-form");
    const chatForm = document.getElementById("chat-form");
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
        setButtonLoading(startBtn, "Preparing AI...");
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
                
                setupSection.classList.add("d-none");
                chatSection.classList.remove("d-none");
                if (data.is_fallback) {
                    appendAIMessage("Note: Using fallback interview questions because AI output could not be parsed cleanly.");
                }
                appendAIMessage(data.first_question);
                updateProgress(1);
            } else {
                window.showToast("Error: " + (data.message || "Unable to start interview."));
                startBtn.textContent = 'Start AI Interview';
                startBtn.disabled = false;
            }
        } catch (err) {
            window.showToast("Network error starting interview. Please try again.");
            startBtn.textContent = 'Start AI Interview';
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
                    appendCompletionSummary(data.overall_interview_score, data.interview_status);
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
        headerTitle.appendChild(document.createTextNode(" AI Evaluation"));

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
        weaknessesLabel.textContent = "Areas to Improve:";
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
        improvedLabel.appendChild(document.createTextNode(" Sample Stronger Answer:"));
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
        tipLabel.appendChild(document.createTextNode(" Pro Tip:"));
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

    function appendCompletionSummary(overallScore, interviewStatus) {
        const div = document.createElement("div");
        div.id = "interview-completion-card";
        div.className = "chat-bubble ai-msg w-100 shadow-sm border-ibm-blue";

        const title = document.createElement("h5");
        title.className = "font-poppins fw-bold mb-2";
        const icon = document.createElement("i");
        icon.className = "bi bi-check-circle-fill text-success me-2";
        title.appendChild(icon);
        title.appendChild(document.createTextNode("Interview Complete"));

        const summary = document.createElement("p");
        summary.className = "text-secondary mb-3";
        if (interviewStatus === "fallback" || overallScore === null || overallScore === undefined) {
            summary.textContent = "Your session finished, but fallback evaluations were excluded from an official score. Review your feedback above before proceeding.";
        } else {
            summary.textContent = `Overall Mock Interview Score: ${overallScore}%. Take your time reviewing the feedback and sample answers above before continuing.`;
        }

        const actions = document.createElement("div");
        actions.className = "d-flex flex-wrap gap-2";

        const proceedLink = document.createElement("a");
        proceedLink.id = "proceed-to-coding-btn";
        proceedLink.href = "/coding";
        proceedLink.className = "btn btn-ibm-blue rounded-pill px-4";
        proceedLink.textContent = "Proceed to Coding Challenge";

        const roadmapLink = document.createElement("a");
        roadmapLink.href = "/roadmap";
        roadmapLink.className = "btn btn-outline-light rounded-pill px-4";
        roadmapLink.textContent = "View Career Roadmap";

        const restartBtn = document.createElement("button");
        restartBtn.type = "button";
        restartBtn.className = "btn btn-outline-secondary rounded-pill px-4";
        restartBtn.textContent = "Start New Interview";
        restartBtn.addEventListener("click", () => window.location.reload());

        actions.appendChild(proceedLink);
        actions.appendChild(roadmapLink);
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