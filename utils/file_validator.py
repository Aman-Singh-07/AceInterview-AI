import io
import os
import re
import secrets
import threading
import pdfplumber

ALLOWED_EXTENSIONS = {'pdf'}
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB
MAX_UPLOAD_PAGES = 20            # Hard upload cap before full extraction (parser processes first 10)
RESUME_RETENTION_SECONDS = 900   # 15 minutes max retention for recoverable retry
CLEANUP_INTERVAL_SECONDS = 60    # Periodic idle sweep cadence (max ~16 min on disk while running)
MAX_CONCURRENT_PDF_VALIDATIONS = 2
PDF_VALIDATION_WAIT_SECONDS = 2.0
PDF_VALIDATION_BUSY_MESSAGE = "Resume validation is temporarily busy. Please try again shortly."
MAX_CLEANUP_SCAN_ENTRIES = 500
_pdf_validation_slots = threading.BoundedSemaphore(MAX_CONCURRENT_PDF_VALIDATIONS)
SAFE_RESUME_FILENAME_RE = re.compile(r'^resume_[0-9a-f]{32}\.pdf$')
# Cleanup-only pattern matching the pre-Phase-2 server-generated filename format.
# Never accepted for uploads, dashboard routes, or ordinary file access.
LEGACY_RESUME_FILENAME_RE = re.compile(r'^resume_[A-Za-z0-9_.-]+_[0-9a-f]{8}\.pdf$')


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


def validate_file(file, max_file_size=MAX_FILE_SIZE, max_pages=MAX_UPLOAD_PAGES):
    """
    Validates file presence, extension, bounded size, PDF header signature,
    page count, and PDF structure before expensive parsing or persistence.

    Limitation: application-level size and page bounds reduce exposure but do
    not fully eliminate all PDF parser DoS risks without OS/process-level
    memory and CPU isolation.

    Returns (True, None) if valid, or (False, "Error message") if invalid.
    """
    if not file or not getattr(file, 'filename', ''):
        return False, "No file selected."

    if not allowed_file(file.filename):
        return False, "Only PDF files are allowed."

    limit_bytes = max(1024, int(max_file_size))
    limit_pages = max(1, int(max_pages))
    limit_mb = limit_bytes / (1024 * 1024)
    limit_label = f"{int(limit_mb)} MB" if limit_mb.is_integer() else f"{limit_mb:.1f} MB"

    # Check size before reading the full payload into memory
    file.seek(0, os.SEEK_END)
    file_size = file.tell()
    file.seek(0)

    if file_size == 0:
        return False, "Uploaded file is empty."

    if file_size > limit_bytes:
        return False, f"File exceeds the {limit_label} limit."

    # Read at most limit_bytes + 1 so misreporting streams cannot bypass the cap
    raw_bytes = file.read(limit_bytes + 1)
    file.seek(0)

    if not raw_bytes:
        return False, "Uploaded file is empty."

    if len(raw_bytes) > limit_bytes:
        return False, f"File exceeds the {limit_label} limit."

    if not raw_bytes.lstrip(b'\xef\xbb\xbf\r\n\t ').startswith(b'%PDF-'):
        return False, "Invalid PDF file signature."

    # Verify basic PDF structure and hard page limit under a bounded process-local
    # concurrency slot so overlapping uploads cannot exhaust memory/threads.
    if not _pdf_validation_slots.acquire(timeout=PDF_VALIDATION_WAIT_SECONDS):
        file.seek(0)
        return False, PDF_VALIDATION_BUSY_MESSAGE
    try:
        with pdfplumber.open(io.BytesIO(raw_bytes)) as pdf:
            page_count = len(pdf.pages)
            if page_count == 0:
                return False, "Invalid PDF: no pages found."
            if page_count > limit_pages:
                return False, f"PDF exceeds the maximum supported limit of {limit_pages} pages."
    except Exception as exc:
        from utils.pdf_parser import is_password_error
        if is_password_error(exc):
            return False, "This PDF is password-protected. Please unlock it and upload again."
        return False, "Invalid or corrupted PDF file."
    finally:
        _pdf_validation_slots.release()
        file.seek(0)

    return True, None


def generate_secure_filename(filename=None):
    """Creates an opaque, collision-resistant PDF identifier with no original filename."""
    return f"resume_{secrets.token_hex(16)}.pdf"


def is_resume_within_retention(filepath, max_age_seconds=RESUME_RETENTION_SECONDS):
    """True when filepath exists as a regular non-symlink file within retention age."""
    import time
    if not filepath or os.path.islink(filepath) or not os.path.isfile(filepath):
        return False
    try:
        return (time.time() - os.path.getmtime(filepath)) <= max_age_seconds
    except OSError:
        return False


def _is_cleanup_eligible_resume_filename(filename):
    """True for current opaque IDs or pre-Phase-2 legacy generated PDF names."""
    if not isinstance(filename, str) or not filename:
        return False
    if '/' in filename or '\\' in filename or '..' in filename or '\x00' in filename:
        return False
    if os.path.basename(filename) != filename:
        return False
    return bool(SAFE_RESUME_FILENAME_RE.match(filename) or LEGACY_RESUME_FILENAME_RE.match(filename))


def _resolve_cleanup_resume_path(upload_folder, filename):
    """
    Cleanup-only canonical path resolver allowing opaque or legacy server-generated
    PDF names strictly inside `<upload_folder>/resumes` with no symlink escape.
    Never used for uploads or request-time file access.
    """
    if not upload_folder or not _is_cleanup_eligible_resume_filename(filename):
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


def _get_active_job_filenames(upload_folder, job_timeout_seconds=300, max_entries=MAX_CLEANUP_SCAN_ENTRIES):
    """Returns server-generated (opaque or legacy) filenames owned by active jobs (bounded scan)."""
    import json
    import time
    active = set()
    jobs_dir = os.path.join(upload_folder, 'jobs')
    if os.path.islink(jobs_dir) or not os.path.isdir(jobs_dir):
        return active
    jobs_real = os.path.realpath(jobs_dir)
    now = time.time()
    scanned = 0
    try:
        with os.scandir(jobs_real) as entries:
            for entry in entries:
                if scanned >= max_entries:
                    break
                scanned += 1
                if not entry.name.endswith('.json'):
                    continue
                candidate = os.path.join(jobs_real, entry.name)
                if os.path.islink(candidate):
                    continue
                cand_real = os.path.realpath(candidate)
                try:
                    if os.path.commonpath([jobs_real, cand_real]) != jobs_real or os.path.dirname(cand_real) != jobs_real:
                        continue
                except ValueError:
                    continue
                if not os.path.isfile(cand_real):
                    continue
                try:
                    with open(cand_real, 'r', encoding='utf-8') as fh:
                        data = json.load(fh)
                    if not isinstance(data, dict):
                        continue
                    if data.get('status') in ('queued', 'running'):
                        created_at = data.get('created_at', 0)
                        if isinstance(created_at, (int, float)) and (now - created_at) <= job_timeout_seconds:
                            fn = data.get('filename')
                            if _is_cleanup_eligible_resume_filename(fn):
                                active.add(fn)
                except Exception:
                    continue
    except OSError:
        return active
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


def cleanup_abandoned_resumes(upload_folder, max_age_seconds=RESUME_RETENTION_SECONDS, max_entries=MAX_CLEANUP_SCAN_ENTRIES):
    """
    Removes expired abandoned PDF files (both current opaque IDs and pre-Phase-2
    legacy server-generated names) older than max_age_seconds that are not
    referenced by any active queued/running job. Bounded scan; never touches
    symlinks, unrelated files, or files outside <upload_folder>/resumes, and
    never logs legacy filenames.
    """
    import time
    if not upload_folder:
        return 0
    resumes_dir = os.path.join(upload_folder, 'resumes')
    if os.path.islink(resumes_dir) or not os.path.isdir(resumes_dir):
        return 0
    active_filenames = _get_active_job_filenames(upload_folder, max_entries=max_entries)
    now = time.time()
    removed = 0
    scanned = 0
    try:
        with os.scandir(resumes_dir) as entries:
            for entry in entries:
                if scanned >= max_entries:
                    break
                scanned += 1
                name = entry.name
                if not _is_cleanup_eligible_resume_filename(name) or name in active_filenames:
                    continue
                safe_path = _resolve_cleanup_resume_path(upload_folder, name)
                if not safe_path or os.path.islink(safe_path) or not os.path.isfile(safe_path):
                    continue
                try:
                    if (now - os.path.getmtime(safe_path)) > max_age_seconds:
                        os.remove(safe_path)
                        removed += 1
                except OSError:
                    continue
    except OSError:
        return removed
    return removed