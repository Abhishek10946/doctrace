FROM python:3.12-slim

# Tesseract is only exercised by the OCR fallback path; kept in the image so
# image-only pages parse without a separate setup step.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY scripts ./scripts
COPY data ./data

RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

ENV APP_ENV=production DATA_DIR=/app/data
EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
