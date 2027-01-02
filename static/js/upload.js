document.addEventListener("DOMContentLoaded", () => {
    const dropZone = document.getElementById("drop-zone");
    const fileInput = document.getElementById("file-input");
    const browseBtn = document.getElementById("browse-btn");
    const filePreview = document.getElementById("file-preview");
    const fileNameDisplay = document.getElementById("file-name");
    const fileSizeDisplay = document.getElementById("file-size");
    const analyzeBtn = document.getElementById("analyze-btn");
    const submitHint = document.getElementById("submit-hint");
    const errorAlert = document.getElementById("error-alert");
    const uploadForm = document.getElementById("upload-form");
    const clearFileBtn = document.getElementById("clear-file-btn");
    const uploadAnotherBtn = document.getElementById("upload-another-btn");
    const targetRoleSelect = document.getElementById("targetRole");
    const customRoleGroup = document.getElementById("custom-role-group");
    const customRoleInput = document.getElementById("customRole");
    const optionalDetails = document.getElementById("optional-details");
    const targetSenioritySelect = document.getElementById("targetSeniority");
    const jobDescriptionInput = document.getElementById("jobDescription");
    const jdCharCount = document.getElementById("jd-char-count");
    const successCard = document.getElementById("success-card");
    const successHeading = document.getElementById("success-heading");
    const uploadCard = document.getElementById("upload-card");

    const rawMaxJd = uploadForm ? parseInt(uploadForm.dataset.maxJdChars || "", 10) : NaN;
    const attrMaxJd = jobDescriptionInput && jobDescriptionInput.maxLength > 0 ? jobDescriptionInput.maxLength : NaN;
    const MAX_JD_CHARS = Number.isFinite(rawMaxJd) && rawMaxJd > 0
        ? rawMaxJd
        : (Number.isFinite(attrMaxJd) ? attrMaxJd : 6000);
    const MAX_FILE_BYTES = 5 * 1024 * 1024;

    function isCustomRoleSelected() {
        if (!targetRoleSelect) return false;
        const selectedOption = targetRoleSelect.options[targetRoleSelect.selectedIndex];
        return (
            targetRoleSelect.value === "Other / Custom" ||
            Boolean(selectedOption && selectedOption.getAttribute("data-role-id") === "custom")
        );
    }

    function syncCustomRoleVisibility() {
        if (!targetRoleSelect || !customRoleGroup) return;
        const isCustom = isCustomRoleSelected();
        customRoleGroup.classList.toggle("d-none", !isCustom);
        if (isCustom && optionalDetails) {
            optionalDetails.open = true;
        }
    }

    function updateJdCharCount() {
        if (!jobDescriptionInput || !jdCharCount) return;
        const len = jobDescriptionInput.value.length;
        jdCharCount.textContent = `${len} / ${MAX_JD_CHARS}`;
        jdCharCount.classList.toggle("text-danger", len > MAX_JD_CHARS);
        jdCharCount.classList.toggle("text-muted", len <= MAX_JD_CHARS);
    }

    function setSubmitEnabled(enabled) {
        if (!analyzeBtn) return;
        analyzeBtn.disabled = !enabled;
        if (submitHint) {
            submitHint.classList.toggle("d-none", enabled);
        }
    }

    function showError(message, shouldFocus = true) {
        if (!errorAlert) return;
        errorAlert.textContent = message;
        errorAlert.classList.remove("d-none");
        if (shouldFocus) {
            errorAlert.focus();
        }
    }

    function hideError() {
        if (!errorAlert) return;
        errorAlert.classList.add("d-none");
        errorAlert.textContent = "";
    }

    function resetSelectedFile() {
        currentFile = null;
        if (fileInput) fileInput.value = "";
        if (filePreview) filePreview.classList.add("d-none");
        setSubmitEnabled(false);
    }

    if (targetRoleSelect) {
        targetRoleSelect.addEventListener("change", syncCustomRoleVisibility);
        syncCustomRoleVisibility();
    }
    if (jobDescriptionInput) {
        jobDescriptionInput.addEventListener("input", updateJdCharCount);
        updateJdCharCount();
    }

    // Native button triggers file picker (Enter/Space handled natively)
    if (browseBtn && fileInput) {
        browseBtn.addEventListener("click", () => {
            fileInput.click();
        });
    }

    // Drag and Drop Events
    if (dropZone) {
        ["dragenter", "dragover", "dragleave", "drop"].forEach((eventName) => {
            dropZone.addEventListener(eventName, (e) => {
                e.preventDefault();
                e.stopPropagation();
            }, false);
        });
        ["dragenter", "dragover"].forEach((eventName) => {
            dropZone.addEventListener(eventName, () => dropZone.classList.add("dragover"), false);
        });
        ["dragleave", "drop"].forEach((eventName) => {
            dropZone.addEventListener(eventName, () => dropZone.classList.remove("dragover"), false);
        });
        dropZone.addEventListener("drop", (e) => {
            const dt = e.dataTransfer;
            handleFiles(dt ? dt.files : null);
        });
    }

    if (fileInput) {
        fileInput.addEventListener("change", function() {
            handleFiles(this.files);
        });
    }

    let currentFile = null;

    function handleFiles(files) {
        if (!files || files.length === 0) return;
        hideError();

        const candidate = files[0];
        const isPdfType = candidate.type === "application/pdf";
        const isPdfExt = candidate.name.toLowerCase().endsWith(".pdf");

        // Convenience client-side checks (server validation remains authoritative)
        if (!isPdfExt || (candidate.type && !isPdfType)) {
            resetSelectedFile();
            showError("Only PDF resumes (.pdf) are accepted. Choose a PDF file and try again.");
            return;
        }
        if (candidate.size === 0) {
            resetSelectedFile();
            showError("The selected PDF file is empty. Choose a readable PDF resume.");
            return;
        }
        if (candidate.size > MAX_FILE_BYTES) {
            resetSelectedFile();
            showError("File exceeds the 5 MB limit. Compress or choose a smaller PDF and try again.");
            return;
        }

        currentFile = candidate;
        if (fileNameDisplay) fileNameDisplay.textContent = candidate.name;
        if (fileSizeDisplay) fileSizeDisplay.textContent = `${(candidate.size / 1024).toFixed(1)} KB`;
        if (filePreview) filePreview.classList.remove("d-none");
        setSubmitEnabled(true);
    }

    if (clearFileBtn) {
        clearFileBtn.addEventListener("click", () => {
            hideError();
            resetSelectedFile();
            if (browseBtn) browseBtn.focus();
        });
    }

    if (uploadAnotherBtn) {
        uploadAnotherBtn.addEventListener("click", () => {
            if (successCard) successCard.classList.add("d-none");
            if (uploadCard) uploadCard.classList.remove("d-none");
            hideError();
            resetSelectedFile();
            if (browseBtn) browseBtn.focus();
        });
    }

    if (uploadForm) {
        uploadForm.addEventListener("submit", (e) => {
            e.preventDefault();
            if (!currentFile) {
                showError("Select a valid PDF resume before uploading.");
                return;
            }

            const roleValue = targetRoleSelect ? targetRoleSelect.value : "";
            const isCustomRole = isCustomRoleSelected();
            const customRoleValue = customRoleInput ? customRoleInput.value.trim() : "";
            if (isCustomRole && !customRoleValue) {
                showError("Please enter a custom target role before uploading.");
                if (customRoleInput) customRoleInput.focus();
                return;
            }
            const jdValue = jobDescriptionInput ? jobDescriptionInput.value : "";
            if (jdValue.length > MAX_JD_CHARS) {
                if (optionalDetails) optionalDetails.open = true;
                showError(`Job description exceeds the ${MAX_JD_CHARS} character limit.`);
                return;
            }

            const formData = new FormData();
            formData.append("resume", currentFile);
            formData.append("role", roleValue);
            if (isCustomRole) {
                formData.append("custom_role", customRoleValue);
            }
            if (targetSenioritySelect) {
                formData.append("seniority", targetSenioritySelect.value || "unspecified");
            }
            if (jdValue.trim()) {
                formData.append("job_description", jdValue);
            }

            const progressContainer = document.getElementById("progress-container");
            const progressBar = document.getElementById("progress-bar");
            const progressText = document.getElementById("progress-text");

            hideError();
            if (progressContainer) progressContainer.classList.remove("d-none");
            if (progressBar) {
                progressBar.style.width = "0%";
                progressBar.setAttribute("aria-valuenow", "0");
            }
            if (progressText) progressText.textContent = "Uploading... 0%";
            setSubmitEnabled(false);

            const xhr = new XMLHttpRequest();
            xhr.open("POST", "/api/upload", true);
            const csrfMeta = document.querySelector('meta[name="csrf-token"]');
            if (csrfMeta) {
                xhr.setRequestHeader("X-CSRFToken", csrfMeta.getAttribute("content") || "");
            }

            xhr.upload.onprogress = function(ev) {
                if (!ev.lengthComputable) return;
                const percentComplete = Math.round((ev.loaded / ev.total) * 100);
                if (progressBar) {
                    progressBar.style.width = `${percentComplete}%`;
                    progressBar.setAttribute("aria-valuenow", String(percentComplete));
                }
                if (progressText) {
                    progressText.textContent = percentComplete >= 100
                        ? "Upload complete. Validating PDF on server..."
                        : `Uploading... ${percentComplete}%`;
                }
            };

            xhr.upload.onload = function() {
                if (progressBar) {
                    progressBar.style.width = "100%";
                    progressBar.setAttribute("aria-valuenow", "100");
                }
                if (progressText) {
                    progressText.textContent = "Upload complete. Validating PDF on server...";
                }
            };

            xhr.onload = function() {
                if (progressContainer) progressContainer.classList.add("d-none");

                if (xhr.status === 200) {
                    let response;
                    try {
                        response = JSON.parse(xhr.responseText);
                    } catch (_) {
                        showError("Unexpected response from server after upload. Please retry.");
                        setSubmitEnabled(Boolean(currentFile));
                        return;
                    }
                    if (window.AceSessionLifecycle && typeof window.AceSessionLifecycle.clearOpportunityBrowserStorage === "function") {
                        window.AceSessionLifecycle.clearOpportunityBrowserStorage(response.cleared_browser_storage_keys);
                    }
                    if (uploadCard) uploadCard.classList.add("d-none");
                    if (successCard) successCard.classList.remove("d-none");
                    const fnEl = document.getElementById("success-filename");
                    if (fnEl) fnEl.textContent = response.filename || "";
                    const roleEl = document.getElementById("success-role");
                    if (roleEl) roleEl.textContent = response.role || "";
                    const modeNote = document.getElementById("success-mode-note");
                    if (modeNote) {
                        modeNote.textContent = response.jd_provided
                            ? "Job Description Match"
                            : "Estimated Role Match";
                    }
                    const analyzeLink = document.getElementById("analyze-resume-link");
                    if (analyzeLink) {
                        analyzeLink.href = '/dashboard';
                    }
                    if (window.syncNavbarWorkflow && response.workflow) {
                        window.syncNavbarWorkflow(response.workflow);
                    }
                    document.querySelectorAll('[data-flash-prereq="dashboard"]').forEach((el) => el.remove());
                    const flashContainer = document.getElementById("flash-container");
                    if (flashContainer && flashContainer.children.length === 0) flashContainer.remove();
                    if (successHeading) successHeading.focus();
                    return;
                }

                let errorMsg = `Upload failed (HTTP ${xhr.status}). Please verify your PDF and try again.`;
                if (xhr.status === 429) {
                    errorMsg = "Too many upload attempts right now. Please wait a minute and retry.";
                } else if (xhr.status === 503) {
                    errorMsg = "Resume validation is temporarily busy. Please wait a moment and retry.";
                } else if (xhr.status >= 500) {
                    errorMsg = "Server error during upload. Your previous session was preserved; please retry.";
                }
                try {
                    const parsedErr = JSON.parse(xhr.responseText);
                    if (parsedErr && typeof parsedErr.message === "string" && parsedErr.message.trim()) {
                        errorMsg = parsedErr.message;
                    }
                } catch (_) {
                    // Keep actionable HTTP-specific fallback message
                }
                showError(errorMsg);
                setSubmitEnabled(Boolean(currentFile));
            };

            xhr.onerror = function() {
                if (progressContainer) progressContainer.classList.add("d-none");
                showError("Network error while uploading. Check your connection and try again.");
                setSubmitEnabled(Boolean(currentFile));
            };

            xhr.send(formData);
        });
    }
});
