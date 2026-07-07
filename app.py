import os
from flask import Flask, render_template
from config import Config
from routes.upload_routes import upload_bp
from routes.interview_routes import interview_bp  # <--- NEW IMPORT

def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    os.makedirs(os.path.join(os.path.dirname(__file__), 'reports'), exist_ok=True)

    # Register Blueprints
    app.register_blueprint(upload_bp)
    app.register_blueprint(interview_bp)       # <--- NEW REGISTRATION

    @app.route('/')
    def index():
        return render_template('index.html')

    return app

if __name__ == '__main__':
    app = create_app()
    app.run(host='127.0.0.1', port=5000)