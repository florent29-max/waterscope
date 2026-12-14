#!/bin/bash
# WaterScope - Script d'installation de l'environnement

set -e
trap 'echo "Erreur a la ligne $LINENO : installation interrompue."' ERR

ES_URL="http://localhost:9200"
INDEX="waterbody_stats"

info() {
    echo "==> $1"
}

# 1. Verifier que Docker est installe
info "Verification de Docker..."
if ! command -v docker &> /dev/null; then
    echo "Docker n'est pas installe. Installez Docker Desktop d'abord."
    exit 1
fi

# 2. Creer les dossiers du projet
info "Creation des dossiers..."
mkdir -p ./logs ./config

# 3. Creer le fichier .env s'il n'existe pas
if [ ! -f .env ]; then
    info "Creation du fichier .env..."
    cat > .env << EOF
# Identifiants Sentinel Hub
SENTINEL_CLIENT_ID=your_client_id_here
SENTINEL_CLIENT_SECRET=your_client_secret_here

# Elasticsearch
ES_HOST=localhost
ES_PORT=9200

# Application
LOG_LEVEL=INFO
MAX_CLOUD_COVERAGE=20
EOF
    chmod 600 .env
    echo "    Pensez a remplir .env avec vos identifiants."
fi

# 4. Lancer Elasticsearch et Kibana
info "Demarrage des conteneurs..."
docker compose up -d

# 5. Attendre qu'Elasticsearch soit pret
info "Attente d'Elasticsearch..."
until curl -s "$ES_URL" > /dev/null; do
    sleep 5
done
info "Elasticsearch est pret."

# 6. Creer l'index s'il n'existe pas
code=$(curl -s -o /dev/null -w "%{http_code}" "$ES_URL/$INDEX")
if [ "$code" = "200" ]; then
    info "L'index $INDEX existe deja."
else
    info "Creation de l'index $INDEX..."
    curl -s -X PUT "$ES_URL/$INDEX" -H "Content-Type: application/json" -d '{
      "settings": { "number_of_replicas": 0 },
      "mappings": {
        "properties": {
          "waterbody_id":          { "type": "keyword" },
          "name":                  { "type": "text" },
          "timestamp":             { "type": "date" },
          "surface_area_hectares": { "type": "float" },
          "water_fraction":        { "type": "float" },
          "valid_pixel_ratio":     { "type": "float" },
          "geometry":              { "type": "geo_shape" }
        }
      }
    }' > /dev/null
fi

# 7. Creer l'environnement Python et installer les bibliotheques
info "Installation de l'environnement Python..."
python3 -m venv venv
./venv/bin/pip install -q -r requirements.txt

info "Installation terminee."
echo "Activez l'environnement Python avec : source venv/bin/activate"
