# Deployment Architecture

User
↓
Browser (Chrome, Edge, Safari)
↓
Render / IBM Cloud Code Engine
↓
Flask Application (Gunicorn)
↓
IBM Granite API & IBM BOB
↓
Response rendered to User