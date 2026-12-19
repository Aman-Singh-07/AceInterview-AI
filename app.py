import os
from flask import Flask, jsonify, render_template
from config import Config
from routes.upload_routes import upload_bp
from routes.interview_routes import interview_bp  # <--- NEW IMPORT
from routes.coding_routes import coding_bp
from routes.roadmap_routes import roadmap_bp
from routes.report_routes import report_bp

def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    Config.validate_for_runtime(app.config)
    
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

    # Register Blueprints
    app.register_blueprint(upload_bp)
    app.register_blueprint(interview_bp)       # <--- NEW REGISTRATION
    app.register_blueprint(coding_bp)
    app.register_blueprint(roadmap_bp)
    app.register_blueprint(report_bp)
    
    # Initialize Server-Side Session
    from flask_session import Session
    os.makedirs(app.config['SESSION_FILE_DIR'], exist_ok=True)
    Session(app)

    # Initialize Extensions (CSRF, Limiter)
    from extensions import csrf, limiter
    csrf.init_app(app)
    limiter.init_app(app)

    @app.after_request
    def set_security_headers(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['X-XSS-Protection'] = '1; mode=block'
        response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
        response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self' https://cdn.jsdelivr.net; style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com https://cdn.jsdelivr.net; img-src 'self' data:"
        return response

    @app.context_processor
    def utility_processor():
        from flask import has_request_context, session
        from utils.score_calculator import get_score_color_class, get_readiness_label
        from utils.session_manager import get_assessment_summary

        pipeline_nav = None
        if has_request_context():
            summary = get_assessment_summary()
            pipeline_nav = {
                "summary": summary,
                "resume_filename": session.get("analyzed_filename") or session.get("uploaded_filename"),
                "has_coding_result": isinstance(session.get("last_review"), dict),
            }
        return dict(
            get_score_color_class=get_score_color_class,
            get_readiness_label=get_readiness_label,
            pipeline_nav=pipeline_nav,
        )

    @app.errorhandler(404)
    def page_not_found(e):
        return render_template('errors/404.html'), 404

    @app.errorhandler(500)
    def internal_server_error(e):
        return render_template('errors/500.html'), 500

    @app.route('/health', methods=['GET'])
    @limiter.exempt
    def health_check():
        """Lightweight liveness probe with no external AI calls or internal details."""
        return jsonify({"status": "ok"}), 200

    @app.route('/')
    def index():
        return render_template('index.html')

    return app


if __name__ == '__main__':
    application = create_app()
    application.run(
        host='0.0.0.0' if os.environ.get('PORT') else '127.0.0.1',
        port=int(os.environ.get('PORT') or '5000'),
        debug=application.config.get('DEBUG', False),
    )
