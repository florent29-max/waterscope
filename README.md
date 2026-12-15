# WaterScope

Surveillance de la surface d'eau de lacs et de réservoirs par satellite (Sentinel-2).
Projet IA de Bachelor 3 – IPSA.

Un service Python interroge la **Statistical API de Sentinel Hub** (Copernicus Data Space Ecosystem),
calcule la surface d'eau de chaque lac mois par mois (indice NDWI), stocke les résultats dans
**Elasticsearch**, puis les expose dans une **API FastAPI** et un **tableau de bord Streamlit**.
Une détection d'anomalies par **machine learning** (Isolation Forest) repère les mesures inhabituelles.

```
Sentinel Hub ──> ingestion.py ──> Elasticsearch ──> API FastAPI ──> Tableau de bord Streamlit
  (satellite)     (conteneur)      (+ Kibana)        (main.py)        (dashboard.py)
```

## Lacs suivis (2017 – 2026, 562 mesures mensuelles)

Mer d'Aral, Lake Mead, lac du Der-Chantecoq, lac de Serre-Ponçon, lac d'Annecy (voir `lacs.py`).

## Installation

Prérequis : Docker Desktop, Python 3.14, un compte Copernicus Data Space (identifiants Sentinel Hub).

```bash
git clone https://github.com/florent29-max/waterscope.git
cd waterscope
./setup_environment.sh          # crée .env, lance les conteneurs, crée l'index et le venv
```

Remplir ensuite `SENTINEL_CLIENT_ID` et `SENTINEL_CLIENT_SECRET` dans le fichier `.env`
(ce fichier n'est jamais envoyé sur GitHub).

## Lancement

```bash
docker compose up -d                       # Elasticsearch (9200) + Kibana (5601)
docker compose run --rm ingestion          # ingestion de tous les lacs
source venv/bin/activate
uvicorn main:app --reload                  # API : http://localhost:8000/docs
streamlit run dashboard.py                 # tableau de bord : http://localhost:8501 (2e terminal)
```

Ingérer un seul lac sur une période : `python ingestion.py lake_der_001 2017-01-01 2024-10-01`.

## API

| Question | Endpoint |
|---|---|
| Liste des lacs (carte) | `GET /api/waterbodies` |
| 1. Évolution de la surface | `GET /api/waterbodies/{id}/surface-area` |
| 2. Surface actuelle vs moyenne du même mois | `GET /api/waterbodies/{id}/vs-normal` |
| 3. Lacs ayant perdu plus de X % en N mois | `GET /api/analytics/drought-risk` |
| 4. Alertes : changement de plus de 25 % en 30 jours | `GET /api/analytics/alerts` |
| 5. Cycle annuel moyen | `GET /api/waterbodies/{id}/annual-cycle` |
| 8. Détection d'anomalies (Isolation Forest) | `GET /api/waterbodies/{id}/anomalies` |

L'API lit uniquement Elasticsearch, jamais Sentinel Hub directement.

## Tests

```bash
pytest test_api.py -v      # 32 tests (Elasticsearch doit être lancé)
```

## Fichiers

| Fichier | Rôle |
|---|---|
| `docker-compose.yml`, `Dockerfile` | conteneurs Elasticsearch, Kibana et ingestion |
| `setup_environment.sh` | installation automatique de l'environnement |
| `lacs.py` | liste des lacs (région et rectangle de coordonnées) |
| `base.py` | connexion à Elasticsearch, création de l'index, opérations de base (CRUD) |
| `ingestion.py` | interroge Sentinel Hub, calcule la surface d'eau et l'enregistre dans Elasticsearch |
| `main.py` | API FastAPI |
| `test_api.py` | tests Pytest |
| `dashboard.py` | tableau de bord Streamlit |

Plus de détails dans le [wiki](https://github.com/florent29-max/waterscope/wiki).
