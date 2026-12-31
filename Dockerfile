# syntax=docker/dockerfile:1
# One file, two images:  docker compose build

# ---- backend -------------------------------------------------------------------------
# Microsoft's Playwright image already contains Chromium and its system libraries. Its
# version must equal the playwright version in backend/requirements.txt.
FROM mcr.microsoft.com/playwright/python:v1.66.1-noble AS backend
WORKDIR /srv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/data
COPY backend/requirements.txt .
RUN pip install --no-cache-dir --break-system-packages -r requirements.txt
COPY backend/migrations ./migrations
COPY backend/app ./app
RUN install -d -m 700 -o pwuser -g pwuser /data
USER pwuser
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"]
# Exactly one worker: background jobs and live progress are kept in this process.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", \
     "--proxy-headers", "--forwarded-allow-ips", "*", "--no-access-log"]

# ---- frontend ------------------------------------------------------------------------
FROM node:22-alpine AS frontend-build
WORKDIR /srv
ENV NEXT_TELEMETRY_DISABLED=1 NEXT_OUTPUT=standalone BACKEND_URL=http://backend:8000
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend ./
RUN npm run build

FROM node:22-alpine AS frontend
WORKDIR /srv
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
COPY --from=frontend-build /srv/.next/standalone ./
COPY --from=frontend-build /srv/.next/static ./.next/static
USER node
EXPOSE 3000
CMD ["node", "server.js"]
