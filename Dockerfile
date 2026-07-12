# ─────────────────────────────────────────────────────────────────────────────
# Image used by the Celery worker AND the Celery beat scheduler.
# Same base image as the FastAPI app — one build, two entrypoints.
# ─────────────────────────────────────────────────────────────────────────────
FROM python:3.11-slim

# System deps:
#   - build-essential / libpq-dev → psycopg2, lxml, etc.
#   - curl                        → simple HEALTHCHECK
#   - ca-certificates             → outbound TLS (SMTP, IMAP, LLM APIs)
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        libpq-dev \
        curl \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Cache the dependency layer — only re-runs when requirements.txt changes.
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy the rest of the source tree. Docker-compose mounts the code as a
# volume in dev, so this layer only matters for production builds.
COPY . .

# Logs dir — sequence_sender2 / audit_log expect it to exist before first write.
RUN mkdir -p /app/logs

# Non-root user — least privilege.
RUN useradd --create-home --shell /bin/bash app && \
    chown -R app:app /app
USER app

# Default command is the worker; compose overrides it for the beat service.
CMD ["celery", "-A", "services.sequence_sender2", "worker", "--loglevel=info"]
