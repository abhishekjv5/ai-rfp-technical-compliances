FROM python:3.12-slim AS base
WORKDIR /app
COPY requirements-parser.txt .
RUN pip install --no-cache-dir -r requirements-parser.txt
COPY backend backend
ENV POSTGRES_DB=unused POSTGRES_USER=unused POSTGRES_PASSWORD=unused PYTHONDONTWRITEBYTECODE=1
USER 65534:65534
ENTRYPOINT ["python", "-m", "backend.parser_entry"]

FROM base AS ocr
USER root
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng && rm -rf /var/lib/apt/lists/*
ENV OMP_THREAD_LIMIT=1
USER 65534:65534
ENTRYPOINT ["python", "-m", "backend.parser_entry", "--ocr"]

FROM base AS native
