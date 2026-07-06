import os
import uuid
from werkzeug.utils import secure_filename

ALLOWED_EXTENSIONS = {'pdf'}
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB

def allowed_file(filename):
    """Check if the file has an allowed extension (PDF only)."""
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def validate_file(file):
    """
    Validates file presence, extension, and size.
    Returns (True, None) if valid, or (False, "Error message") if invalid.
    """
    if not file or file.filename == '':
        return False, "No file selected."
    
    if not allowed_file(file.filename):
        return False, "Only PDF files are allowed."
    
    # Move cursor to end to get file size, then reset
    file.seek(0, os.SEEK_END)
    file_size = file.tell()
    file.seek(0)
    
    if file_size > MAX_FILE_SIZE:
        return False, "File exceeds the 5 MB limit."
        
    return True, None

def generate_secure_filename(filename):
    """Creates a unique, secure filename to prevent overwriting and injection."""
    original_secure = secure_filename(filename)
    unique_id = uuid.uuid4().hex[:8]
    name, ext = os.path.splitext(original_secure)
    return f"resume_{name}_{unique_id}{ext}"