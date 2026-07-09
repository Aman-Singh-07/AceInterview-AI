document.addEventListener("DOMContentLoaded", () => {
    const setupForm = document.getElementById("coding-form");
    const generateBtn = document.getElementById("generate-btn");
    const submitBtn = document.getElementById("submit-code-btn");
    const codeEditor = document.getElementById("code-editor");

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
        generateBtn.innerHTML = '<span class="spinner-border spinner-border-sm"></span> Generating...';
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
            const data = await res.json();
            
            if (data.status === 'success') {
                populateWorkspace(data.data);
                document.getElementById("coding-setup").classList.add("d-none");
                document.getElementById("coding-workspace").classList.remove("d-none");
                document.getElementById("coding-workspace").classList.add("d-flex");
                
                let parsedMins = parseInt(data.data.expected_time);
                if (isNaN(parsedMins) || parsedMins <= 0) {
                    parsedMins = 20;
                }
                startTimer(parsedMins * 60);
            } else {
                window.showToast("Error: " + data.message);
                generateBtn.innerHTML = 'Generate Personal Challenge';
                generateBtn.disabled = false;
            }
        } catch (err) {
            window.showToast("Network error generating challenge. Please try again.");
            generateBtn.disabled = false;
        }
    });

    // Submit Code to BOB
    submitBtn.addEventListener("click", async () => {
        const code = codeEditor.value.trim();
        if (!code) {
            window.showToast("Please write some code before submitting!", "danger");
            return;
        }

        submitBtn.innerHTML = '<span class="spinner-border spinner-border-sm"></span> IBM BOB Reviewing...';
        submitBtn.disabled = true;

        try {
            const res = await fetch('/api/coding/submit', {
                method: 'POST',
                headers: { 
                    'Content-Type': 'application/json',
                    'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').getAttribute('content')
                },
                body: JSON.stringify({ code: code })
            });
            const data = await res.json();
            
            if (data.status === 'success') {
                window.location.href = data.redirect;
            } else {
                window.showToast("Error: " + data.message);
                submitBtn.innerHTML = 'Submit to IBM BOB';
                submitBtn.disabled = false;
            }
        } catch (err) {
            window.showToast("Network error submitting code. Please try again.");
            submitBtn.disabled = false;
        }
    });

    function escapeHTML(str) {
        return String(str).replace(/[&<>"']/g, function(m) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;' }[m];
        });
    }

    function populateWorkspace(prob) {
        document.getElementById("problem-title").textContent = prob.title;
        document.getElementById("prob-desc").textContent = prob.problem;
        document.getElementById("prob-diff").textContent = prob.difficulty;
        document.getElementById("prob-time").textContent = prob.expected_time;
        
        document.getElementById("prob-examples").textContent = prob.examples.join('\n\n');
        
        const constraintHtml = prob.constraints.map(c => `<li>${escapeHTML(c)}</li>`).join('');
        document.getElementById("prob-constraints").innerHTML = constraintHtml;
        
        const hintsHtml = prob.hints.map(h => `<p class="mb-1">- ${escapeHTML(h)}</p>`).join('');
        document.getElementById("prob-hints").innerHTML = hintsHtml;
    }

    function startTimer(duration) {
        let timer = duration, minutes, seconds;
        const display = document.getElementById("timer");
        const intervalId = setInterval(function () {
            minutes = parseInt(timer / 60, 10);
            seconds = parseInt(timer % 60, 10);
            minutes = minutes < 10 ? "0" + minutes : minutes;
            seconds = seconds < 10 ? "0" + seconds : seconds;
            display.textContent = minutes + ":" + seconds;
            
            if (--timer < 0) {
                clearInterval(intervalId);
                display.textContent = "00:00";
                window.showToast("Time is up! Auto-submitting your code...", "primary");
                submitBtn.click();
            }
        }, 1000);
    }
});