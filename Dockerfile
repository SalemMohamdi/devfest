# One container for the whole demo: FastAPI serves the API (/api, /docs) and the built React app (/).
# Build and run: docker compose up --build   ->   http://localhost:8080

# ---------- 1. Build the website ----------
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund --fetch-retries=5 --fetch-timeout=120000
COPY frontend/ ./
RUN npm run build

# ---------- 2. API + models + website ----------
FROM python:3.11-slim
# libgomp1 = OpenMP runtime, needed by LightGBM
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONIOENCODING=utf-8 FORECAST_MODEL=catboost

COPY requirements.txt ./
# Slow connection: wait longer, retry, and keep finished downloads so a second build resumes instead of restarting
RUN --mount=type=cache,target=/root/.cache/pip pip install --timeout 120 --retries 10 -r requirements.txt

COPY data/raw/ data/raw/
COPY ml/ ml/
COPY ml_catboost/ ml_catboost/
COPY ai-assistant/ ai-assistant/
COPY backend/ backend/
COPY --from=web /web/dist/ frontend/dist/

# Not root; only backend/ must be writable (SQLite file)
RUN useradd --create-home app && chown -R app backend
USER app

EXPOSE 8000
# First start of a container: random JWT secret unless one is given, and a fresh demo database
# (seeded here, not at build time, so the accounts use the DEMO_PASSWORD given at run time).
CMD ["sh", "-c", "set -e; export JWT_SECRET=\"${JWT_SECRET:-$(python -c 'import secrets; print(secrets.token_hex(32))')}\"; [ -f backend/app.db ] || python -m backend.scripts.seed; exec uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
