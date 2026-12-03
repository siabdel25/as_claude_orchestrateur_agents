# Générateur des données fictives de la démo (PDF natifs et scannés, images, notes).
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
# Polices DejaVu : nécessaires aux scans et aux tickets (accents).
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

WORKDIR /gen
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY generate_fake_data.py .

# L'UID est fourni par docker-compose.demo.yml pour que ./demo/data appartienne à l'utilisateur de l'hôte.
CMD ["python", "generate_fake_data.py", "--out", "/data"]
