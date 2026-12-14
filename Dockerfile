# Image du service Python WaterScope (ingestion Sentinel Hub -> Elasticsearch)
FROM python:3.14-slim

WORKDIR /app

# D'abord les bibliotheques (mises en cache si requirements.txt ne change pas)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Puis le code du projet
COPY . .

# Commande par defaut : ingerer tous les lacs de lacs.py
CMD ["python", "ingestion.py"]
