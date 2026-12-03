# Image commune à api, worker-cloud et worker-gpu.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DJANGO_SETTINGS_MODULE=harness.settings.prod

WORKDIR /app
RUN useradd --create-home --uid 1000 app

# Outils sans IA du domaine Documents : OCR (OCRmyPDF s'appuie sur Tesseract et Ghostscript).
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-fra tesseract-ocr-eng ghostscript \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
# Fichiers statiques de l'interface d'administration (/admin), servis par WhiteNoise.
RUN DJANGO_SETTINGS_MODULE=harness.settings.dev python manage.py collectstatic --noinput -v 0
# config/ appartient à `app` : l'interface réécrit routing.yaml (volume nommé en démo, bind mount sinon).
RUN mkdir -p /app/artifacts && chown -R app:app /app/artifacts /app/config

USER app
EXPOSE 8000
CMD ["daphne", "-b", "0.0.0.0", "-p", "8000", "harness.asgi:application"]
