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
            const data = await res.json();
            
            if (data.status === 'success') {
                totalQuestions = data.total_questions;
                document.getElementById("total-q-num").textContent = totalQuestions;
                
                setupSection.classList.add("d-none");
                chatSection.classList.remove("d-none");
                appendAIMessage(data.first_question);
                updateProgress(1);
            } else {
                window.showToast("Error: " + data.message);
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
        const answerText = userAnswerInput.value.trim();
        if (!answerText) return;

        appendUserMessage(answerText);
        userAnswerInput.value = "";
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
                body: JSON.stringify({ answer: answerText })
            });
            const data = await res.json();
            
            removeTypingIndicator(typingId);
            
            if (res.ok && data.status === 'success') {
                appendFeedbackCard(data.feedback);
                
                if (data.is_complete) {
                    appendAIMessage("Interview Complete! Great job. Redirecting to Coding Challenge...");
                    
                    // THIS IS THE CORRECT SPOT! 
                    window.interviewRedirectTimer = setTimeout(() => window.location.href = "/coding", 4000); 
                    
                } else {
                    setTimeout(() => {
                        appendAIMessage(data.next_question);
                        updateProgress(data.current_progress);
                    }, 1000);
                }
            } else {
                appendAIMessage(data.message || "Sorry, I encountered an error evaluating that answer. Please try submitting again.");
            }
        } catch (err) {
            removeTypingIndicator(typingId);
            appendAIMessage("Network error. Please try answering again.");
        } finally {
            userAnswerInput.disabled = false;
            sendBtn.disabled = false;
            userAnswerInput.focus();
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
        if (feedback.is_fallback) {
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
        row.appendChild(colTip);

        div.appendChild(header);
        div.appendChild(row);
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
        document.getElementById("current-q-num").textContent = currentQ;
        const percent = ((currentQ - 1) / totalQuestions) * 100;
        document.getElementById("interview-progress").style.width = percent + "%";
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