# Stage 1: Build React + Vite frontend
FROM node:20-alpine AS ui-build
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm install
COPY frontend/ ./
RUN npm run build

# Stage 2: FastAPI backend serving API + built UI
FROM python:3.11-slim
WORKDIR /app
COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend/ ./backend/
COPY pilot_pack/extracted/ ./pilot_pack/extracted/
COPY --from=ui-build /app/frontend/dist ./frontend/dist

WORKDIR /app/backend
RUN python eval_harness.py || true

ENV PORT=8000
ENV ENABLE_EVAL_HOOKS=true
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
