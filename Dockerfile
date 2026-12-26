FROM node:22-bookworm-slim AS ui
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/index.html frontend/vite.config.ts frontend/tsconfig.json frontend/walkthrough.mjs ./
COPY frontend/src/ ./src/
COPY design/*.css design/*.js design/index.html design/preview.png design/*.woff2 design/*-LICENSE.txt /app/design/
ARG PULSEBRIDGE_PUBLIC_URL
RUN npm run build:sandbox

FROM python:3.13-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY backend/requirements.txt backend/
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend/*.py backend/
COPY --from=ui /app/frontend/dist frontend/dist
USER 10001
CMD ["sh", "-c", "exec uvicorn backend.hosted:app --host 0.0.0.0 --port ${PORT:-8000} --no-access-log"]
