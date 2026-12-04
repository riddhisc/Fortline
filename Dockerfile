FROM python:3.12-slim

WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr libglib2.0-0 libsm6 libxext6 libxrender1 \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir uv
COPY pyproject.toml README.md ./
COPY app ./app
COPY contracts ./contracts
COPY data ./data
COPY scripts ./scripts
COPY alembic ./alembic
COPY alembic.ini ./
RUN uv pip install --system .
EXPOSE 8000
CMD ["python", "scripts/start_api.py"]
