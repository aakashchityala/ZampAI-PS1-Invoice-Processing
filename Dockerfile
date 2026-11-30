# One container: builds the React UI, then serves it and the API from FastAPI on $PORT.

FROM node:22-slim AS ui
WORKDIR /ui
COPY frontend/package*.json ./
RUN npm ci || npm install
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY . .
COPY --from=ui /ui/dist frontend/dist
# Fresh database on every deploy, seeded from DATA_DIR at startup.
RUN rm -rf .data && mkdir -p .data/uploads
EXPOSE 8000
CMD ["sh", "-c", "python -m uvicorn app.api:app --app-dir backend --host 0.0.0.0 --port ${PORT:-8000}"]
