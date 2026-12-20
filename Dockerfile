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

COPY . .
COPY --from=frontend /frontend/dist ./frontend/dist

EXPOSE 8000
# Worker runs in the background; the API stays in the foreground so Render's health
# check (and process supervisor) watch it. Both share this container's SQLite file.
CMD ["sh", "-c", "python -m app.worker & exec python -m uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
