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

    // 1. Start Interview
    setupForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        startBtn.innerHTML = '<span class="spinner-border spinner-border-sm"></span> Preparing AI...';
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
                startBtn.innerHTML = 'Start AI Interview';
                startBtn.disabled = false;
            }
        } catch (err) {
            window.showToast("Network error starting interview. Please try again.");
            startBtn.innerHTML = 'Start AI Interview';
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
            
            if (data.status === 'success') {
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
                appendAIMessage("Sorry, I encountered an error evaluating that. Let's move on.");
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
    function escapeHTML(str) {
        return String(str).replace(/[&<>"']/g, function(m) {
            return {
                '&': '&amp;',
                '<': '&lt;',
                '>': '&gt;',
                '"': '&quot;',
                "'": '&#039;'
            }[m];
        });
    }

    function appendAIMessage(text) {
        const div = document.createElement("div");
        div.className = "chat-bubble ai-msg shadow-sm";
        div.innerHTML = `<i class="bi bi-robot text-ibm-blue me-2"></i> ${escapeHTML(text)}`;
        chatHistory.appendChild(div);
        scrollToBottom();
    }

    function appendUserMessage(text) {
        const div = document.createElement("div");
        div.className = "chat-bubble user-msg shadow-sm";
        div.textContent = text;
        chatHistory.appendChild(div);
        scrollToBottom();
    }

    function appendFeedbackCard(feedback) {
        const safeStrengths = Array.isArray(feedback.strengths) ? feedback.strengths : [String(feedback.strengths || "Good effort.")];
        const safeWeaknesses = Array.isArray(feedback.weaknesses) ? feedback.weaknesses : [String(feedback.weaknesses || "Keep practicing.")];
        
        let strengthsHtml = safeStrengths.map(s => `<li class="text-success"><i class="bi bi-check2"></i> ${escapeHTML(s)}</li>`).join("");
        let weaknessesHtml = safeWeaknesses.map(w => `<li class="text-warning"><i class="bi bi-exclamation-triangle"></i> ${escapeHTML(w)}</li>`).join("");
        
        const div = document.createElement("div");
        div.className = "chat-bubble ai-msg w-100 shadow-sm border-secondary";
        div.innerHTML = `
            <div class="d-flex justify-content-between align-items-center mb-2 border-bottom border-secondary pb-2">
                <span class="fw-bold font-poppins"><i class="bi bi-graph-up-arrow text-ibm-blue"></i> AI Evaluation</span>
                <span class="badge bg-surface border border-secondary fs-6">Score: <span class="text-ibm-blue">${feedback.score}/10</span></span>
            </div>
            <div class="row font-inter mt-3">
                <div class="col-md-6 mb-3">
                    <strong class="text-light">Strengths:</strong>
                    <ul class="list-unstyled mb-0 mt-1">${strengthsHtml}</ul>
                </div>
                <div class="col-md-6 mb-3">
                    <strong class="text-light">Areas to Improve:</strong>
                    <ul class="list-unstyled mb-0 mt-1">${weaknessesHtml}</ul>
                </div>
                <div class="col-12 mt-2 pt-2 border-top border-secondary">
                    <strong class="text-info"><i class="bi bi-lightbulb"></i> Pro Tip:</strong> 
                    <span class="text-secondary">${escapeHTML(feedback.interview_tip)}</span>
                </div>
            </div>
        `;
        chatHistory.appendChild(div);
        scrollToBottom();
    }

    function showTypingIndicator() {
        const id = "typing-" + Date.now();
        const div = document.createElement("div");
        div.id = id;
        div.className = "chat-bubble ai-msg shadow-sm";
        div.innerHTML = `<div class="typing-dot"></div> <div class="typing-dot mx-1"></div> <div class="typing-dot"></div>`;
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