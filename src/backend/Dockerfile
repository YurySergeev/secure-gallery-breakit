# Web container: Flask app served by Gunicorn. Built from src/ so the templates in src/frontend/ are included.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    FLASK_APP=app

# Non-root user that runs the app (SR-14)
RUN useradd --create-home --uid 10001 appuser

WORKDIR /srv/backend
COPY backend/requirements.txt .
RUN pip install -r requirements.txt

COPY backend/ /srv/backend/
COPY frontend/ /srv/frontend/

USER appuser
EXPOSE 8000
# One worker: the login rate limit is kept in memory per process, so one process keeps it exact.
# Threads keep requests concurrent.
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "1", "--threads", "8", "app:create_app()"]
