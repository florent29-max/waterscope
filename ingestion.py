import os
import sys
import math
import logging
from elasticsearch import Elasticsearch
from sentinel import calculer_surfaces
from lacs import LACS

# Configuration des logs : a l'ecran ET dans logs/waterscope.log
logging.basicConfig(
    level=os.getenv("LOG_LEVEL"),
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("logs/waterscope.log"),
        logging.StreamHandler(),
    ],
)
logging.getLogger("elastic_transport").setLevel(logging.WARNING)

# Periode par defaut : d'octobre 2024 a octobre 2026 inclus (DATE_FIN est exclue)
DATE_DEBUT = "2024-10-01T00:00:00Z"
DATE_FIN = "2026-11-01T00:00:00Z"

# Periode choisie a la main : python ingestion.py <id> 2017-01-01 2024-10-01
if len(sys.argv) > 3:
    DATE_DEBUT = sys.argv[2] + "T00:00:00Z"
    DATE_FIN = sys.argv[3] + "T00:00:00Z"

# "localhost" sur ton PC, "elasticsearch" dans le conteneur Docker
ES_HOST = os.getenv("ES_HOST", "localhost")
es = Elasticsearch(f"http://{ES_HOST}:9200")


def bbox_vers_polygone(bbox):
    """Transforme [lon_min, lat_min, lon_max, lat_max] en polygone GeoJSON."""
    lon_min, lat_min, lon_max, lat_max = bbox
    return {
        "type": "Polygon",
        "coordinates": [[
            [lon_min, lat_min],
            [lon_max, lat_min],
            [lon_max, lat_max],
            [lon_min, lat_max],
            [lon_min, lat_min],
        ]],
    }


def surface_bbox_ha(bbox):
    """Calcule la surface approximative du rectangle, en hectares."""
    lon_min, lat_min, lon_max, lat_max = bbox
    lat_moyenne = (lat_min + lat_max) / 2
    largeur_km = (lon_max - lon_min) * 111.32 * math.cos(math.radians(lat_moyenne))
    hauteur_km = (lat_max - lat_min) * 111.32
    return largeur_km * hauteur_km * 100   # 1 km2 = 100 ha


# Sans argument : tous les lacs. Avec un id (ex. lake_der_001) : seulement ce lac.
lacs_a_traiter = LACS
if len(sys.argv) > 1:
    lacs_a_traiter = []
    for lac in LACS:
        if lac["id"] == sys.argv[1]:
            lacs_a_traiter.append(lac)
    if len(lacs_a_traiter) == 0:
        logging.error(f"Lac {sys.argv[1]} introuvable dans lacs.py")

for lac in lacs_a_traiter:
    geometry = bbox_vers_polygone(lac["bbox"])
    surface_zone = surface_bbox_ha(lac["bbox"])
    logging.info(f"Debut de l'ingestion pour {lac['id']} (zone de {round(surface_zone)} ha)")

    try:
        mesures = calculer_surfaces(geometry, surface_zone, DATE_DEBUT, DATE_FIN)
    except Exception as erreur:
        logging.error(f"Echec pour {lac['id']} : {erreur}")
        continue

    for mesure in mesures:
        document = {
            "waterbody_id": lac["id"],
            "name": lac["nom"],
            "geometry": geometry,
            "timestamp": mesure["timestamp"],
            "surface_area_hectares": mesure["surface_area_hectares"],
            "water_fraction": mesure["water_fraction"],
            "valid_pixel_ratio": mesure["valid_pixel_ratio"],
        }
        mois = mesure["timestamp"][:7]
        es.index(index="waterbody_stats", id=f"{lac['id']}_{mois}", document=document)

    logging.info(f"{lac['id']} : {len(mesures)} mois enregistres")

logging.info("Ingestion terminee")
