FROM node:22-bookworm-slim AS dashboard
WORKDIR /app/frontend
ENV NEXT_TELEMETRY_DISABLED=1
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/app ./app
COPY frontend/*.mjs ./
RUN npm run build && chown -R node:node .next
USER node
EXPOSE 3000
CMD ["npm", "run", "start", "--", "--hostname", "0.0.0.0"]

FROM python:3.11-slim-bookworm AS api
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HF_HOME=/app/storage/huggingface
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 libtesseract-dev libleptonica-dev pkg-config g++ \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt ./
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch \
    && pip install --no-cache-dir -r requirements.txt httpx2==2.18.1 && pip check
COPY backend ./backend
COPY data/demo ./data/demo
COPY eval ./eval
RUN useradd --create-home folio && mkdir -p storage eval/reports \
    && chown -R folio:folio storage eval/reports
USER folio
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
