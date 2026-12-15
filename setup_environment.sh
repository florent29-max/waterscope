#!/bin/bash
# WaterScope - Script d'installation de l'environnement

set -e
trap 'echo "Erreur a la ligne $LINENO : installation interrompue."' ERR

ES_URL="http://localhost:9200"

info() {
    echo "==> $1"
}

# 1. Installer Docker et Docker Compose s'ils manquent
info "Verification de Docker..."
if ! command -v docker &> /dev/null; then
    echo "Docker est introuvable. Sous Windows, lancez Docker Desktop puis relancez ce script."
    read -r -p "Sous Linux, installer Docker maintenant ? (o/n) " reponse
    if [ "$reponse" != "o" ]; then
        exit 1
    fi
    curl -fsSL https://get.docker.com -o /tmp/get-docker.sh
    sudo sh /tmp/get-docker.sh
fi

# 2. Creer les dossiers du projet
info "Creation des dossiers..."
mkdir -p ./logs

# 3. Creer le fichier .env s'il n'existe pas
if [ ! -f .env ]; then
    info "Creation du fichier .env..."
    cat > .env << EOF
# Identifiants Sentinel Hub
SENTINEL_CLIENT_ID=your_client_id_here
SENTINEL_CLIENT_SECRET=your_client_secret_here

# Elasticsearch
ES_HOST=localhost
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

# 6. Creer l'environnement Python et installer les bibliotheques
info "Installation de l'environnement Python..."
python3 -m venv venv
./venv/bin/pip install -q -r requirements.txt

# 7. Creer l'index Elasticsearch s'il n'existe pas
info "Creation de l'index..."
./venv/bin/python base.py

info "Installation terminee."
echo "Activez l'environnement Python avec : source venv/bin/activate"
