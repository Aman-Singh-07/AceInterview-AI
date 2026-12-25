import io
import os
import re
import uuid
import pdfplumber
from werkzeug.utils import secure_filename

ALLOWED_EXTENSIONS = {'pdf'}
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB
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