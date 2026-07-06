import os
from flask import Blueprint, render_template, request, jsonify, current_app
from utils.file_validator import validate_file, generate_secure_filename

# Create Blueprint
upload_bp = Blueprint('upload', __name__)

@upload_bp.route('/upload', methods=['GET'])
def render_upload_page():
    """Renders the frontend upload interface."""
    return render_template('upload.html')

@upload_bp.route('/api/upload', methods=['POST'])
def handle_upload():
    """Handles the AJAX file upload securely."""
    if 'resume' not in request.files:
        return jsonify({'status': 'error', 'message': 'No file part found.'}), 400
        
    file = request.files['resume']
    target_role = request.form.get('role', 'Software Engineer')
    
    # 1. Validate File
    is_valid, error_message = validate_file(file)
    if not is_valid:
        return jsonify({'status': 'error', 'message': error_message}), 400
        
    # 2. Secure and Save
    try:
        safe_filename = generate_secure_filename(file.filename)
        resume_dir = os.path.join(current_app.config['UPLOAD_FOLDER'], 'resumes')
        os.makedirs(resume_dir, exist_ok=True)
        
        filepath = os.path.join(resume_dir, safe_filename)
        file.save(filepath)
        
        # 3. Return Success
        return jsonify({
            'status': 'success',
            'filename': safe_filename,
            'role': target_role,
            'message': 'Resume uploaded successfully. Ready for AI Analysis.'
        }), 200
        
    except Exception as e:
        return jsonify({'status': 'error', 'message': 'Internal server error during upload.'}), 500