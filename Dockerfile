# Stage 1: build the React screens
FROM node:20-slim AS frontend
WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: the Python app, serving the built screens
FROM python:3.12-slim
WORKDIR /app

RUN pip install --no-cache-dir --upgrade pip

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
# libatomic1: the Playwright driver's Node binary needs it on Debian slim images.
# Chromium itself is the local image-card fallback (used only when Canva is not set up or fails).
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
    && rm -rf /var/lib/apt/lists/* \
    && python -m playwright install --with-deps chromium

COPY . .
COPY --from=frontend /frontend/dist ./frontend/dist

EXPOSE 8000
# Worker runs in the background; the API stays in the foreground so Render's health
# check (and process supervisor) watch it. Both share this container's SQLite file.
CMD ["sh", "-c", "python -m app.worker & exec python -m uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
