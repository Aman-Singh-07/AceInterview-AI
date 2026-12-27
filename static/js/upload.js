document.addEventListener("DOMContentLoaded", () => {
    const dropZone = document.getElementById("drop-zone");
    const fileInput = document.getElementById("file-input");
    const filePreview = document.getElementById("file-preview");
    const fileNameDisplay = document.getElementById("file-name");
    const fileSizeDisplay = document.getElementById("file-size");
    const analyzeBtn = document.getElementById("analyze-btn");
    const errorAlert = document.getElementById("error-alert");
    const uploadForm = document.getElementById("upload-form");
    const clearFileBtn = document.getElementById("clear-file-btn");
    const browseLabel = document.getElementById("browse-label");
    const uploadAnotherBtn = document.getElementById("upload-another-btn");
    const targetRoleSelect = document.getElementById("targetRole");
    const customRoleGroup = document.getElementById("custom-role-group");
    const customRoleInput = document.getElementById("customRole");
    const targetSenioritySelect = document.getElementById("targetSeniority");
    const jobDescriptionInput = document.getElementById("jobDescription");
    const jdCharCount = document.getElementById("jd-char-count");
    const MAX_JD_CHARS = 6000;

    function syncCustomRoleVisibility() {
        if (!targetRoleSelect || !customRoleGroup) return;
        const selectedOption = targetRoleSelect.options[targetRoleSelect.selectedIndex];
        const isCustom =
            targetRoleSelect.value === "Other / Custom" ||
            (selectedOption && selectedOption.getAttribute("data-role-id") === "custom");
        customRoleGroup.classList.toggle("d-none", !isCustom);
    }

    function updateJdCharCount() {
        if (!jobDescriptionInput || !jdCharCount) return;
        const len = jobDescriptionInput.value.length;
        jdCharCount.textContent = `${len} / ${MAX_JD_CHARS}`;
        jdCharCount.classList.toggle("text-danger", len > MAX_JD_CHARS);
        jdCharCount.classList.toggle("text-secondary", len <= MAX_JD_CHARS);
    }

    if (targetRoleSelect) {
        targetRoleSelect.addEventListener("change", syncCustomRoleVisibility);
        syncCustomRoleVisibility();
    }
    if (jobDescriptionInput) {
        jobDescriptionInput.addEventListener("input", updateJdCharCount);
        updateJdCharCount();
    }

    // Keyboard activation for the styled Browse label
    if (browseLabel) {
        browseLabel.addEventListener("keydown", (e) => {
            if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                fileInput.click();
            }
        });
    }

    // Drag and Drop Events
    ['dragenter', 'dragover', 'dragleave', 'drop'].forEach(eventName => {
        dropZone.addEventListener(eventName, preventDefaults, false);
    });

    function preventDefaults(e) {
        e.preventDefault();
        e.stopPropagation();
    }

    ['dragenter', 'dragover'].forEach(eventName => {
        dropZone.addEventListener(eventName, () => dropZone.classList.add('dragover'), false);
    });

    ['dragleave', 'drop'].forEach(eventName => {
        dropZone.addEventListener(eventName, () => dropZone.classList.remove('dragover'), false);
    });

    dropZone.addEventListener('drop', (e) => {
        const dt = e.dataTransfer;
        const files = dt.files;
        handleFiles(files);
    });

    fileInput.addEventListener('change', function() {
        handleFiles(this.files);
    });

    let currentFile = null;

    function handleFiles(files) {
        if (!files || files.length === 0) return;
        errorAlert.classList.add('d-none');

        currentFile = files[0];
        const isPdfType = currentFile.type === "application/pdf";
        const isPdfExt = currentFile.name.toLowerCase().endsWith(".pdf");

        // Front-end Validation (server also verifies PDF signature and structure)
        if (!isPdfExt || (currentFile.type && !isPdfType)) {
            showError("Only PDF resumes (.pdf) are accepted.");
            resetUI();
            return;
        }
        if (currentFile.size === 0) {
            showError("The selected PDF file is empty.");
            resetUI();
            return;
        }
        if (currentFile.size > 5 * 1024 * 1024) {
            showError("File exceeds the 5 MB limit. Please compress or choose a smaller PDF.");
            resetUI();
            return;
        }

        // Show File Preview
        fileNameDisplay.textContent = currentFile.name;
        fileSizeDisplay.textContent = (currentFile.size / 1024).toFixed(1) + " KB";
        filePreview.classList.remove('d-none');

        // Enable Button
        analyzeBtn.classList.remove('d-none');
        analyzeBtn.disabled = false;
    }

    function showError(message) {
        errorAlert.textContent = message;
        errorAlert.classList.remove('d-none');
    }

    function resetUI() {
        currentFile = null;
        fileInput.value = "";
        filePreview.classList.add('d-none');
        analyzeBtn.classList.add('d-none');
        analyzeBtn.disabled = true;
    }

    if (clearFileBtn) {
        clearFileBtn.addEventListener("click", () => {
            errorAlert.classList.add('d-none');
            resetUI();
        });
    }

    if (uploadAnotherBtn) {
        uploadAnotherBtn.addEventListener("click", () => {
            document.getElementById('success-card').classList.add('d-none');
            document.getElementById('upload-card').classList.remove('d-none');
            errorAlert.classList.add('d-none');
            resetUI();
        });
    }

    // Handle AJAX Upload
    uploadForm.addEventListener('submit', (e) => {
        e.preventDefault();
        if (!currentFile) return;

        const roleValue = targetRoleSelect ? targetRoleSelect.value : document.getElementById('targetRole').value;
        const selectedOption = targetRoleSelect ? targetRoleSelect.options[targetRoleSelect.selectedIndex] : null;
        const isCustomRole = roleValue === "Other / Custom" || (selectedOption && selectedOption.getAttribute("data-role-id") === "custom");
        const customRoleValue = customRoleInput ? customRoleInput.value.trim() : "";
        if (isCustomRole && !customRoleValue) {
            showError("Please enter a custom target role.");
            return;
        }
        const jdValue = jobDescriptionInput ? jobDescriptionInput.value : "";
        if (jdValue.length > MAX_JD_CHARS) {
            showError(`Job description exceeds the ${MAX_JD_CHARS} character limit.`);
            return;
        }

        const formData = new FormData();
        formData.append('resume', currentFile);
        formData.append('role', roleValue);
        if (isCustomRole) {
            formData.append('custom_role', customRoleValue);
        }
        if (targetSenioritySelect) {
            formData.append('seniority', targetSenioritySelect.value || 'unspecified');
        }
        if (jdValue.trim()) {
            formData.append('job_description', jdValue);
        }

        const progressContainer = document.getElementById('progress-container');
        const progressBar = document.getElementById('progress-bar');
        const progressText = document.getElementById('progress-text');

        errorAlert.classList.add('d-none');
        progressContainer.classList.remove('d-none');
        analyzeBtn.disabled = true;

        const xhr = new XMLHttpRequest();
        xhr.open('POST', '/api/upload', true);
        const csrfToken = document.querySelector('meta[name="csrf-token"]').getAttribute('content');
        xhr.setRequestHeader('X-CSRFToken', csrfToken);

        // Progress event
        xhr.upload.onprogress = function(e) {
            if (e.lengthComputable) {
                const percentComplete = Math.round((e.loaded / e.total) * 100);
                progressBar.style.width = percentComplete + '%';
                progressBar.setAttribute('aria-valuenow', String(percentComplete));
                progressText.textContent = `Uploading... ${percentComplete}%`;
            }
        };

        xhr.onload = function() {
            progressContainer.classList.add('d-none');

            if (xhr.status === 200) {
                const response = JSON.parse(xhr.responseText);
                if (window.AceSessionLifecycle && typeof window.AceSessionLifecycle.clearOpportunityBrowserStorage === 'function') {
                    window.AceSessionLifecycle.clearOpportunityBrowserStorage(response.cleared_browser_storage_keys);
                }
                document.getElementById('upload-card').classList.add('d-none');
                document.getElementById('success-card').classList.remove('d-none');
                document.getElementById('success-filename').textContent = response.filename;
                document.getElementById('success-role').textContent = response.role;
                const modeNote = document.getElementById('success-mode-note');
                if (modeNote) {
                    modeNote.textContent = response.jd_provided
                        ? 'Evaluation mode: Job Description Match'
                        : 'Evaluation mode: Estimated Role Match';
                }

                const analyzeLink = document.getElementById('analyze-resume-link');
                analyzeLink.href = '/dashboard';
                analyzeLink.classList.remove('disabled');
                if (window.syncNavbarWorkflow && response.workflow) {
                    window.syncNavbarWorkflow(response.workflow);
                }
                document.querySelectorAll('[data-flash-prereq="dashboard"]').forEach(el => el.remove());
                const flashContainer = document.getElementById('flash-container');
                if (flashContainer && flashContainer.children.length === 0) flashContainer.remove();
            } else {
                let errorMsg = "An error occurred during upload. Please verify your PDF and try again.";
                try {
                    const response = JSON.parse(xhr.responseText);
                    if (response.message) errorMsg = response.message;
                } catch (err) {
                    console.error("Non-JSON error response received");
                }
                showError(errorMsg);
                analyzeBtn.disabled = false;
            }
        };

        xhr.onerror = function() {
            progressContainer.classList.add('d-none');
            showError("Network error. Please check your connection and try again.");
            analyzeBtn.disabled = false;
        };

        xhr.send(formData);
    });
});