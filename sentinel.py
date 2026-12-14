import os
import math
import requests
from dotenv import load_dotenv
import time
import logging

# Lire les identifiants dans le fichier .env
load_dotenv()
CLIENT_ID = os.getenv("SENTINEL_CLIENT_ID")
CLIENT_SECRET = os.getenv("SENTINEL_CLIENT_SECRET")
MAX_CLOUD = int(os.getenv("MAX_CLOUD_COVERAGE"))

AUTH_URL = "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
STATS_URL = "https://sh.dataspace.copernicus.eu/api/v1/statistics"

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
# Le token en memoire et son heure d'expiration
token_actuel = None
expiration = 0


def obtenir_token():
    """Renvoie un token valide, en le reutilisant tant qu'il n'a pas expire."""
    global token_actuel, expiration

    # Le token est encore valable (avec 60 s de marge) : on le reutilise
    if token_actuel is not None and time.time() < expiration - 60:
        return token_actuel

    # Sinon, on en demande un nouveau
    donnees = {
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "grant_type": "client_credentials",
    }
    reponse = requests.post(AUTH_URL, data=donnees)
    reponse.raise_for_status()

    token_actuel = reponse.json()["access_token"]
    expiration = time.time() + reponse.json()["expires_in"]
    logging.info("Nouveau token obtenu")
    return token_actuel


def calculer_surfaces(geometry, surface_zone_ha, date_debut, date_fin):
    """Renvoie la surface d'eau de la zone, mois par mois."""
    token = obtenir_token()

    payload = {
        "input": {
            "bounds": {"geometry": geometry},            "data": [{
                "type": "sentinel-2-l2a",
                "dataFilter": {"maxCloudCoverage": MAX_CLOUD},
            }],
        },
        "aggregation": {
            "timeRange": {"from": date_debut, "to": date_fin},
            "aggregationInterval": {"of": "P1M"},
            "evalscript": EVALSCRIPT,
            "resx": 0.001,
            "resy": 0.001,
        },
    }
    headers = {"Authorization": f"Bearer {token}"}

    reponse = requests.post(STATS_URL, headers=headers, json=payload)
    if reponse.status_code != 200:
        logging.error(f"Erreur Sentinel Hub : {reponse.text}")
    reponse.raise_for_status()

    resultats = []
    for tranche in reponse.json()["data"]:
        if "error" in tranche:
            continue
        stats = tranche["outputs"]["water"]["bands"]["B0"]["stats"]
        if stats["noDataCount"] == stats["sampleCount"]:
            continue
        fraction = stats["mean"]
        resultats.append({
            "timestamp": tranche["interval"]["from"],
            "water_fraction": fraction,
            "valid_pixel_ratio": 1 - stats["noDataCount"] / stats["sampleCount"],
            "surface_area_hectares": fraction * surface_zone_ha,
        })
    return resultats


# Test : ne s'execute que si on lance ce fichier directement
if __name__ == "__main__":
    zone = {
        "type": "Polygon",
        "coordinates": [[[58.0, 45.0], [59.0, 45.0], [59.0, 46.0], [58.0, 46.0], [58.0, 45.0]]],
    }
    # Surface de la zone 1 deg x 1 deg, en hectares (1 km2 = 100 ha)
    surface_km2 = 111.32 * 111.32 * math.cos(math.radians(45.5))
    surface_ha = surface_km2 * 100

    for r in calculer_surfaces(zone, surface_ha, "2024-01-01T00:00:00Z", "2024-03-01T00:00:00Z"):
        print(r["timestamp"][:7], ":", round(r["surface_area_hectares"]), "ha",
              "| visible :", round(r["valid_pixel_ratio"] * 100), "%")
