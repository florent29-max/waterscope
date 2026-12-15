import os
import sys
import math
import logging
import requests
from dotenv import load_dotenv
from elasticsearch import Elasticsearch
from lacs import LACS

# Utilisation : python ingestion.py                                       (tous les lacs)
#               python ingestion.py lake_der_001                          (un seul lac)
#               python ingestion.py lake_der_001 2017-01-01 2024-10-01    (une periode, fin exclue)

load_dotenv()   # lit les identifiants Sentinel Hub dans .env
logging.basicConfig(
    level="INFO",
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.FileHandler("logs/waterscope.log"), logging.StreamHandler()],
)
logging.getLogger("elastic_transport").setLevel("WARNING")

AUTH_URL = "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
STATS_URL = "https://sh.dataspace.copernicus.eu/api/v1/statistics"

# "localhost" sur le PC, "elasticsearch" dans le conteneur Docker
es = Elasticsearch(f"http://{os.getenv('ES_HOST', 'localhost')}:9200")

# Programme execute par Sentinel Hub sur chaque pixel : 1 = eau, 0 = pas d'eau
EVALSCRIPT = """
//VERSION=3
function setup() {
  return {
    input: [{ bands: ["B03", "B08", "SCL", "dataMask"] }],
    output: [
      { id: "water", bands: 1, sampleType: "UINT8" },
      { id: "dataMask", bands: 1 }
    ]
  };
}
function evaluatePixel(s) {
  let ndwi = (s.B03 - s.B08) / (s.B03 + s.B08 + 1e-6);
  let clear = [4, 5, 6, 7].includes(s.SCL);
  return {
    water: [ndwi > 0.2 ? 1 : 0],
    dataMask: [s.dataMask === 1 && clear ? 1 : 0]
  };
}
"""


def obtenir_token():
    reponse = requests.post(AUTH_URL, data={
        "client_id": os.getenv("SENTINEL_CLIENT_ID"),
        "client_secret": os.getenv("SENTINEL_CLIENT_SECRET"),
        "grant_type": "client_credentials",
    })
    reponse.raise_for_status()
    return reponse.json()["access_token"]


def demander_statistiques(geometry, date_debut, date_fin):
    """Demande a Sentinel Hub la fraction d'eau de la zone, mois par mois."""
    demande = {
        "input": {
            "bounds": {"geometry": geometry},
            "data": [{"type": "sentinel-2-l2a", "dataFilter": {"maxCloudCoverage": 20}}],
        },
        "aggregation": {
            "timeRange": {"from": f"{date_debut}T00:00:00Z", "to": f"{date_fin}T00:00:00Z"},
            "aggregationInterval": {"of": "P1M"},
            "evalscript": EVALSCRIPT,
            "resx": 0.001,
            "resy": 0.001,
        },
    }
    entetes = {"Authorization": f"Bearer {obtenir_token()}"}
    reponse = requests.post(STATS_URL, headers=entetes, json=demande)
    reponse.raise_for_status()
    return reponse.json()["data"]


def ingerer(lac, date_debut, date_fin):
    """Calcule la surface d'eau du lac et l'enregistre dans Elasticsearch."""
    lon_min, lat_min, lon_max, lat_max = lac["bbox"]
    geometry = {"type": "Polygon", "coordinates": [[
        [lon_min, lat_min], [lon_max, lat_min], [lon_max, lat_max], [lon_min, lat_max], [lon_min, lat_min],
    ]]}

    # Surface du rectangle : 1 degre = 111.32 km, et 1 km2 = 100 ha
    largeur_km = (lon_max - lon_min) * 111.32 * math.cos(math.radians((lat_min + lat_max) / 2))
    hauteur_km = (lat_max - lat_min) * 111.32
    surface_zone_ha = largeur_km * hauteur_km * 100

    nombre = 0
    for mois in demander_statistiques(geometry, date_debut, date_fin):
        if "error" in mois:
            continue
        stats = mois["outputs"]["water"]["bands"]["B0"]["stats"]
        if stats["noDataCount"] == stats["sampleCount"]:
            continue   # aucun pixel visible ce mois-ci
        date = mois["interval"]["from"]
        document = {
            "waterbody_id": lac["id"],
            "name": lac["nom"],
            "geometry": geometry,
            "timestamp": date,
            "surface_area_hectares": stats["mean"] * surface_zone_ha,
            "water_fraction": stats["mean"],
            "valid_pixel_ratio": 1 - stats["noDataCount"] / stats["sampleCount"],
        }
        # Meme identifiant = la mesure est remplacee, pas dupliquee
        es.index(index="waterbody_stats", id=f"{lac['id']}_{date[:7]}", document=document)
        nombre += 1
    logging.info(f"{lac['id']} : {nombre} mois enregistres")


date_debut = "2024-10-01"
date_fin = "2026-11-01"
if len(sys.argv) > 3:
    date_debut = sys.argv[2]
    date_fin = sys.argv[3]

lacs = LACS
if len(sys.argv) > 1:
    lacs = [lac for lac in LACS if lac["id"] == sys.argv[1]]
if len(lacs) == 0:
    logging.error(f"Lac {sys.argv[1]} introuvable dans lacs.py")

for lac in lacs:
    try:
        ingerer(lac, date_debut, date_fin)
    except Exception as erreur:
        logging.error(f"Echec pour {lac['id']} : {erreur}")
