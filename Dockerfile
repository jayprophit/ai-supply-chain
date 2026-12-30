# AI Supply Chain — live API + web app (no third-party packages)
FROM python:3.12-slim

WORKDIR /app

COPY backend ./backend
COPY frontend ./frontend

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

EXPOSE 8787

# SQLite database lives in the container; mount a volume at /app/backend/data to persist it.
VOLUME ["/app/backend/data"]

CMD ["python3", "backend/run.py", "--host", "0.0.0.0", "--port", "8787", "--db", "/app/backend/data/ascm.db"]
