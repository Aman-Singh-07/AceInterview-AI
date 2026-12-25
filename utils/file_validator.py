import io
import os
import re
import uuid
import pdfplumber
from werkzeug.utils import secure_filename

ALLOWED_EXTENSIONS = {'pdf'}
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB
RESUME_RETENTION_SECONDS = 900  # 15 minutes max retention for recoverable retry
CLEANUP_INTERVAL_SECONDS = 60   # Periodic idle sweep cadence (max ~16 min on disk while running)
SAFE_RESUME_FILENAME_RE = re.compile(r'^resume_[A-Za-z0-9_.-]+_[0-9a-f]{8}\.pdf$')


def allowed_file(filename):
    """Check if the file has an allowed extension (PDF only)."""
    return isinstance(filename, str) and '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def is_valid_resume_filename(filename):
    """Checks that filename matches the server-generated resume pattern with no path components."""
    if not isinstance(filename, str) or not filename:
        return False
    if '/' in filename or '\\' in filename or '..' in filename or '\x00' in filename:
        return False
    if os.path.basename(filename) != filename:
        return False
    return bool(SAFE_RESUME_FILENAME_RE.match(filename))


def resolve_safe_resume_path(upload_folder, filename):
    """
    Validates resume filename and enforces canonical path containment inside
    `<upload_folder>/resumes`, rejecting path traversal and symlink escapes.
    Returns the canonical path string or None if invalid/unsafe.
    """
    if not upload_folder or not is_valid_resume_filename(filename):
        return None

    resumes_dir = os.path.join(upload_folder, 'resumes')
    resumes_real = os.path.realpath(resumes_dir)
    candidate_path = os.path.join(resumes_dir, filename)

    if os.path.islink(candidate_path):
        return None

    candidate_real = os.path.realpath(candidate_path)
    try:
        if os.path.commonpath([resumes_real, candidate_real]) != resumes_real:
            return None
    except ValueError:
        return None

    if os.path.dirname(candidate_real) != resumes_real:
        return None

    return candidate_real


def validate_file(file):
    """
    Validates file presence, extension, size, PDF header signature, and PDF structure.
    Returns (True, None) if valid, or (False, "Error message") if invalid.
    """
    if not file or not getattr(file, 'filename', ''):
        return False, "No file selected."

    if not allowed_file(file.filename):
        return False, "Only PDF files are allowed."

    # Check size without consuming the stream permanently
    file.seek(0, os.SEEK_END)
    file_size = file.tell()
    file.seek(0)

    if file_size == 0:
        return False, "Uploaded file is empty."

    if file_size > MAX_FILE_SIZE:
        return False, "File exceeds the 5 MB limit."

    # Verify PDF magic header signature within the leading bytes
    raw_bytes = file.read()
    file.seek(0)

    if not raw_bytes.lstrip(b'\xef\xbb\xbf\r\n\t ').startswith(b'%PDF-'):
        return False, "Invalid PDF file signature."

    # Verify basic PDF structure using pdfplumber on an isolated BytesIO copy
    try:
        with pdfplumber.open(io.BytesIO(raw_bytes)) as pdf:
            if not pdf.pages:
                return False, "Invalid PDF: no pages found."
    except Exception:
        return False, "Invalid or corrupted PDF file."
    finally:
        file.seek(0)

    return True, None


def generate_secure_filename(filename):
    """Creates a unique, secure filename to prevent overwriting and injection."""
    original_secure = secure_filename(filename)
    unique_id = uuid.uuid4().hex[:8]
    name, ext = os.path.splitext(original_secure)
    if not name:
        name = "document"
    if not ext or ext.lower() != ".pdf":
        ext = ".pdf"
    return f"resume_{name}_{unique_id}{ext}"


def is_resume_within_retention(filepath, max_age_seconds=RESUME_RETENTION_SECONDS):
    """True when filepath exists as a regular non-symlink file within retention age."""
    import time
    if not filepath or os.path.islink(filepath) or not os.path.isfile(filepath):
        return False
    try:
        return (time.time() - os.path.getmtime(filepath)) <= max_age_seconds
    except OSError:
        return False


def _get_active_job_filenames(upload_folder, job_timeout_seconds=300):
    """Returns server-validated filenames currently owned by non-expired queued/running jobs."""
    import glob
    import json
    import time
    active = set()
    jobs_dir = os.path.join(upload_folder, 'jobs')
    if not os.path.isdir(jobs_dir):
        return active
    now = time.time()
    for path in glob.glob(os.path.join(jobs_dir, '*.json')):
        if os.path.islink(path) or not os.path.isfile(path):
            continue
        try:
            with open(path, 'r', encoding='utf-8') as fh:
                data = json.load(fh)
            if not isinstance(data, dict):
                continue
            if data.get('status') in ('queued', 'running'):
                created_at = data.get('created_at', 0)
                if isinstance(created_at, (int, float)) and (now - created_at) <= job_timeout_seconds:
                    fn = data.get('filename')
                    if is_valid_resume_filename(fn):
                        active.add(fn)
        except Exception:
            continue
    return active


def delete_resume_if_inactive(upload_folder, filename):
    """Safely removes a single validated resume PDF if no active job references it."""
    if not upload_folder or not is_valid_resume_filename(filename):
        return False
    if filename in _get_active_job_filenames(upload_folder):
        return False
    safe_path = resolve_safe_resume_path(upload_folder, filename)
    if safe_path and os.path.isfile(safe_path) and not os.path.islink(safe_path):
        try:
            os.remove(safe_path)
            return True
        except OSError:
            return False
    return False


def cleanup_abandoned_resumes(upload_folder, max_age_seconds=RESUME_RETENTION_SECONDS):
    """
    Removes abandoned validated PDF files older than max_age_seconds that are
    not referenced by any active queued/running job. Never touches symlinks,
    unrelated files, or files outside <upload_folder>/resumes.
    """
    import time
    if not upload_folder:
        return 0
    resumes_dir = os.path.join(upload_folder, 'resumes')
    if not os.path.isdir(resumes_dir):
        return 0
    active_filenames = _get_active_job_filenames(upload_folder)
    now = time.time()
    removed = 0
    for name in os.listdir(resumes_dir):
        if not is_valid_resume_filename(name) or name in active_filenames:
            continue
        safe_path = resolve_safe_resume_path(upload_folder, name)
        if not safe_path or os.path.islink(safe_path) or not os.path.isfile(safe_path):
            continue
        try:
            if (now - os.path.getmtime(safe_path)) > max_age_seconds:
                os.remove(safe_path)
                removed += 1
        except OSError:
            continue
    return removed