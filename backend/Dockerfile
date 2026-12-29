# Stage 1: Build Obsidian Ledger Vite + React PWA bundle
FROM node:22-alpine AS frontend-builder

WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend ./
RUN npm run build

# Stage 2: Python 3.12 FastAPI backend + static PWA bundle
FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN pip install --no-cache-dir uv

COPY backend/pyproject.toml ./
RUN uv pip install --system --no-cache .

COPY backend/app ./app
COPY --from=frontend-builder /frontend/dist ./static

RUN groupadd --system --gid 1001 portfolio \
    && useradd --system --uid 1001 --gid portfolio --home-dir /tmp portfolio

USER portfolio

EXPOSE 8001

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/api/health', timeout=3)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]
