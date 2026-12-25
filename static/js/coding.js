document.addEventListener("DOMContentLoaded", () => {
    const setupForm = document.getElementById("coding-form");
    const generateBtn = document.getElementById("generate-btn");
    const submitBtn = document.getElementById("submit-code-btn");
    const codeEditor = document.getElementById("code-editor");
    const languageSelect = document.getElementById("language-select");

    let timerIntervalId = null;
    let isSubmittingCode = false;

    function setButtonLoading(btn, label) {
        const spinner = document.createElement("span");
        spinner.className = "spinner-border spinner-border-sm";
        btn.replaceChildren(spinner, document.createTextNode(" " + label));
    }

    // Enable basic Tab key support in text area
    codeEditor.addEventListener('keydown', function(e) {
        if (e.key === 'Tab') {
            e.preventDefault();
            const start = this.selectionStart;
            const end = this.selectionEnd;
            this.value = this.value.substring(0, start) + "    " + this.value.substring(end);
            this.selectionStart = this.selectionEnd = start + 4;
        }
    });

    // Generate Problem
    setupForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        setButtonLoading(generateBtn, "Generating...");
        generateBtn.disabled = true;

        const payload = {
            role: document.getElementById("code-role").value,
            difficulty: document.getElementById("code-diff").value
        };

        try {
            const res = await fetch('/api/coding/generate', {
                method: 'POST',
                headers: { 
                    'Content-Type': 'application/json',
                    'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').getAttribute('content')
                },
                body: JSON.stringify(payload)
            });
            const data = await window.parseJsonSafe(res);
            
            if (res.ok && data.status === 'success') {
                populateWorkspace(data.data);
                document.getElementById("coding-setup").classList.add("d-none");
                document.getElementById("coding-workspace").classList.remove("d-none");
                document.getElementById("coding-workspace").classList.add("d-flex");
                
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
                generateBtn.textContent = 'Generate Personal Challenge';
                generateBtn.disabled = false;
            }
        } catch (err) {
            window.showToast("Network error generating challenge. Please try again.");
            generateBtn.textContent = 'Generate Personal Challenge';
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

        isSubmittingCode = true;
        if (timerIntervalId !== null) {
            clearInterval(timerIntervalId);
            timerIntervalId = null;
        }
        setButtonLoading(submitBtn, "Reviewing solution...");
        submitBtn.disabled = true;

        try {
            const res = await fetch('/api/coding/submit', {
                method: 'POST',
                headers: { 
                    'Content-Type': 'application/json',
                    'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').getAttribute('content')
                },
                body: JSON.stringify({
                    code: code,
                    language: languageSelect ? languageSelect.value : 'python'
                })
            });
            const data = await window.parseJsonSafe(res);
            
            if (res.ok && data.status === 'success') {
                window.location.href = data.redirect;
            } else if (res.status === 403 && data.redirect) {
                window.location.href = data.redirect;
                return;
            } else {
                window.showToast("Error: " + (data.message || "Failed to review code."));
                submitBtn.textContent = 'Submit Solution';
                submitBtn.disabled = false;
                isSubmittingCode = false;
            }
        } catch (err) {
            window.showToast("Network error submitting code. Please try again.");
            submitBtn.textContent = 'Submit Solution';
            submitBtn.disabled = false;
            isSubmittingCode = false;
        }
    }

    // Submit code solution for AI-assisted static review
    submitBtn.addEventListener("click", () => submitSolution(false));

    function populateWorkspace(prob) {
        document.getElementById("problem-title").textContent = prob.title;
        document.getElementById("prob-desc").textContent = prob.problem;
        document.getElementById("prob-diff").textContent = prob.difficulty;
        document.getElementById("prob-time").textContent = prob.expected_time;
        
        document.getElementById("prob-examples").textContent = prob.examples.join('\n\n');
        
        const constraintsList = document.getElementById("prob-constraints");
        constraintsList.replaceChildren();
        prob.constraints.forEach(c => {
            const li = document.createElement("li");
            li.textContent = String(c);
            constraintsList.appendChild(li);
        });

        const hintsContainer = document.getElementById("prob-hints");
        hintsContainer.replaceChildren();
        prob.hints.forEach(h => {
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
        let timer = duration, minutes, seconds;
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
    });
});