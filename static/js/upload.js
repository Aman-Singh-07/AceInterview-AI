document.addEventListener("DOMContentLoaded", () => {
    const dropZone = document.getElementById("drop-zone");
    const fileInput = document.getElementById("file-input");
    const filePreview = document.getElementById("file-preview");
    const fileNameDisplay = document.getElementById("file-name");
    const fileSizeDisplay = document.getElementById("file-size");
    const analyzeBtn = document.getElementById("analyze-btn");
    const errorAlert = document.getElementById("error-alert");
    const uploadForm = document.getElementById("upload-form");
    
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
        errorAlert.classList.add('d-none');
        if (files.length === 0) return;
        
        currentFile = files[0];
        
        // Front-end Validation
        if (currentFile.type !== "application/pdf") {
            showError("Only PDF resumes are accepted.");
            resetUI();
            return;
        }
        if (currentFile.size > 5 * 1024 * 1024) {
            showError("File exceeds the 5 MB limit.");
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
        errorAlert.textContent = "❌ " + message;
        errorAlert.classList.remove('d-none');
    }

    function resetUI() {
        currentFile = null;
        filePreview.classList.add('d-none');
        analyzeBtn.classList.add('d-none');
        analyzeBtn.disabled = true;
    }

    // Handle AJAX Upload
    uploadForm.addEventListener('submit', (e) => {
        e.preventDefault();
        if (!currentFile) return;

        const formData = new FormData();
        formData.append('resume', currentFile);
        formData.append('role', document.getElementById('targetRole').value);

        const progressContainer = document.getElementById('progress-container');
        const progressBar = document.getElementById('progress-bar');
        const progressText = document.getElementById('progress-text');
        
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
                progressText.textContent = `Uploading... ${percentComplete}%`;
            }
        };

        xhr.onload = function() {
            progressContainer.classList.add('d-none');
            
            if (xhr.status === 200) {
                const response = JSON.parse(xhr.responseText);
                document.getElementById('upload-card').classList.add('d-none');
                document.getElementById('success-card').classList.remove('d-none');
                document.getElementById('success-filename').textContent = response.filename;
                document.getElementById('success-role').textContent = response.role;
                
                // --- NEW: Activate the Analyze button ---
                const analyzeLink = document.getElementById('analyze-resume-link');
                analyzeLink.href = `/dashboard?filename=${encodeURIComponent(response.filename)}&role=${encodeURIComponent(response.role)}`;
                analyzeLink.classList.remove('disabled');
            } else {
                let errorMsg = "An error occurred during upload.";
                try {
                    const response = JSON.parse(xhr.responseText);
                    if (response.message) errorMsg = response.message;
                } catch (e) {
                    console.error("Non-JSON error response received");
                }
                showError(errorMsg);
                analyzeBtn.disabled = false;
            }
        };

        xhr.onerror = function() {
            progressContainer.classList.add('d-none');
            showError("Network error. Please try again.");
            analyzeBtn.disabled = false;
        };

        xhr.send(formData);
    });
});