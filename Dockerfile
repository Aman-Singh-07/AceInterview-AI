# syntax=docker/dockerfile:1
FROM python:3.13-slim

WORKDIR /app

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV FLASK_ENV=production
ENV FLASK_DEBUG=0
ENV PORT=5000

# Install pinned runtime-only dependencies using the base image's validated pip
# (avoids unpinned `pip install --upgrade pip` drift; dev/test tools live in requirements-dev.txt).
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code (filtered by .dockerignore) as root-owned read-only
COPY . .

# Create non-root runtime user and grant write access ONLY to required runtime directories
RUN mkdir -p /app/uploads/resumes /app/uploads/jobs /app/flask_session && \
    chmod -R a+rX,go-w /app && \
    adduser --disabled-password --gecos '' myuser && \
    chown -R myuser:myuser /app/uploads /app/flask_session && \
    chmod 700 /app/uploads /app/flask_session
USER myuser

EXPOSE 5000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + (os.environ.get('PORT') or '5000') + '/health', timeout=3)" || exit 1

# Single-worker gthread Gunicorn: 8 threads leave spare capacity for /health and
# async job polling alongside the 4-worker bounded Watsonx pool.
CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:${PORT:-5000} --workers 1 --worker-class gthread --threads 8 --timeout 180 --graceful-timeout 30 --keep-alive 5 'app:create_app()'"]
