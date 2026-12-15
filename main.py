from datetime import date
from fastapi import FastAPI, HTTPException
from sklearn.ensemble import IsolationForest
from base import es, INDEX
from lacs import LACS

app = FastAPI(title="WaterScope API")


def lire_mesures(waterbody_id, visible_min, date_debut="2000-01-01", date_fin="2100-01-01"):
    """Lit dans Elasticsearch les mesures fiables d'un lac, de la plus ancienne a la plus recente."""
    conditions = [
        {"term": {"waterbody_id": waterbody_id}},
        {"range": {"valid_pixel_ratio": {"gte": visible_min}}},
        {"range": {"timestamp": {"gte": date_debut, "lte": date_fin}}},
    ]
    resultat = es.search(index=INDEX, query={"bool": {"must": conditions}},
                         sort=[{"timestamp": "asc"}], size=1000)
    mesures = []
    for document in resultat["hits"]["hits"]:
        source = document["_source"]
        mesures.append({
            "date": source["timestamp"][:10],
            "mois": int(source["timestamp"][5:7]),
            "surface": source["surface_area_hectares"],
            "fiabilite": source["valid_pixel_ratio"],
        })
    return mesures


def moyenne(surfaces):
    return sum(surfaces) / len(surfaces)


def variation(ancienne, nouvelle):
    """Variation en %."""
    return (nouvelle - ancienne) / ancienne * 100


def surfaces_du_mois(mesures, mois):
    """Les surfaces d'un mois de l'annee (ex. tous les mois d'octobre)."""
    return [mesure["surface"] for mesure in mesures if mesure["mois"] == mois]


@app.get("/")
def accueil():
    return {"message": "Bienvenue sur l'API WaterScope"}


# Liste des lacs, avec leur region et leur position (pour la carte)
@app.get("/api/waterbodies")
def liste_lacs():
    lacs = []
    for lac in LACS:
        lon_min, lat_min, lon_max, lat_max = lac["bbox"]
        lacs.append({
            "waterbody_id": lac["id"],
            "nom": lac["nom"],
            "region": lac["region"],
            "latitude": (lat_min + lat_max) / 2,
            "longitude": (lon_min + lon_max) / 2,
        })
    return lacs


# Question 1 : evolution de la surface d'un lac
@app.get("/api/waterbodies/{waterbody_id}/surface-area")
def evolution(waterbody_id: str, date_debut: str = "2000-01-01", date_fin: str = "2100-01-01",
              visible_min: float = 0.5):
    mesures = lire_mesures(waterbody_id, visible_min, date_debut, date_fin)
    if len(mesures) == 0:
        raise HTTPException(status_code=404, detail="Aucune donnee pour ce lac sur cette periode")

    serie = []
    for mesure in mesures:
        serie.append({
            "date": mesure["date"],
            "surface_area_hectares": round(mesure["surface"], 1),
            "valid_pixel_ratio": round(mesure["fiabilite"], 2),
        })
    return {"waterbody_id": waterbody_id, "nombre_mesures": len(serie), "serie": serie}


# Question 2 : derniere mesure comparee au meme mois des annees precedentes
@app.get("/api/waterbodies/{waterbody_id}/vs-normal")
def comparaison_normale(waterbody_id: str, visible_min: float = 0.5):
    mesures = lire_mesures(waterbody_id, visible_min)
    if len(mesures) == 0:
        raise HTTPException(status_code=404, detail="Aucune donnee pour ce lac")

    actuelle = mesures[-1]
    historique = surfaces_du_mois(mesures[:-1], actuelle["mois"])
    if len(historique) == 0:
        raise HTTPException(status_code=404, detail="Pas d'historique pour ce mois")

    return {
        "waterbody_id": waterbody_id,
        "date_actuelle": actuelle["date"],
        "surface_actuelle_ha": round(actuelle["surface"], 1),
        "mois": actuelle["mois"],
        "moyenne_historique_ha": round(moyenne(historique), 1),
        "nombre_annees": len(historique),
        "ecart_pct": round(variation(moyenne(historique), actuelle["surface"]), 1),
    }


# Question 3 : lacs qui ont perdu plus de `seuil` % en `mois` mois (dans une region si on la precise)
# On compare les 3 derniers mois complets aux memes 3 mois, `mois` mois plus tot
@app.get("/api/analytics/drought-risk")
def risque_secheresse(seuil: float = 40.0, mois: int = 12, region: str = "", visible_min: float = 0.5):
    identifiants = [lac["id"] for lac in LACS if region == "" or lac["region"] == region]
    conditions = [
        {"terms": {"waterbody_id": identifiants}},
        {"range": {"valid_pixel_ratio": {"gte": visible_min}}},
    ]

    # Elasticsearch calcule la surface moyenne de chaque periode...
    periodes = {
        "date_range": {
            "field": "timestamp",
            "keyed": True,
            "ranges": [
                {"key": "ancien", "from": f"now-{mois + 3}M/M", "to": f"now-{mois}M/M"},
                {"key": "recent", "from": "now-3M/M", "to": "now/M"},
            ],
        },
        "aggs": {"moyenne": {"avg": {"field": "surface_area_hectares"}}},
    }
    # ... puis la variation en % entre les deux
    variation_pct = {
        "bucket_script": {
            "buckets_path": {"ancien": "periodes['ancien']>moyenne", "recent": "periodes['recent']>moyenne"},
            "script": "(params.recent - params.ancien) / params.ancien * 100",
        }
    }
    par_lac = {
        "terms": {"field": "waterbody_id", "size": 100},
        "aggs": {"periodes": periodes, "variation": variation_pct},
    }
    resultat = es.search(index=INDEX, query={"bool": {"must": conditions}}, aggs={"par_lac": par_lac}, size=0)

    lacs = []
    for paquet in resultat["aggregations"]["par_lac"]["buckets"]:
        # Pas de variation si une des deux periodes n'a aucune mesure
        if "variation" in paquet and paquet["variation"]["value"] <= -seuil:
            moyennes = paquet["periodes"]["buckets"]
            lacs.append({
                "waterbody_id": paquet["key"],
                "surface_ancienne_ha": round(moyennes["ancien"]["moyenne"]["value"], 1),
                "surface_recente_ha": round(moyennes["recent"]["moyenne"]["value"], 1),
                "variation_pct": round(paquet["variation"]["value"], 1),
            })
    return {"seuil": seuil, "mois": mois, "nombre_lacs": len(lacs), "lacs": lacs}


# Question 4 : alerte si la surface change de plus de `seuil` % en 30 jours
@app.get("/api/analytics/alerts")
def alertes_changement(seuil: float = 25.0, visible_min: float = 0.5):
    alertes = []
    for lac in LACS:
        mesures = lire_mesures(lac["id"], visible_min)
        if len(mesures) < 2:
            continue
        precedente = mesures[-2]
        recente = mesures[-1]

        # Les deux mesures doivent se suivre (31 jours au plus)
        jours = (date.fromisoformat(recente["date"]) - date.fromisoformat(precedente["date"])).days
        if jours > 31 or precedente["surface"] == 0:
            continue

        # abs : on alerte pour une baisse ou une hausse
        variation_pct = variation(precedente["surface"], recente["surface"])
        if abs(variation_pct) > seuil:
            alertes.append({
                "waterbody_id": lac["id"],
                "date_precedente": precedente["date"],
                "surface_precedente_ha": round(precedente["surface"], 1),
                "date_recente": recente["date"],
                "surface_recente_ha": round(recente["surface"], 1),
                "variation_pct": round(variation_pct, 1),
            })
    return {"seuil": seuil, "nombre_alertes": len(alertes), "alertes": alertes}


# Question 5 : surface moyenne de chaque mois de l'annee
@app.get("/api/waterbodies/{waterbody_id}/annual-cycle")
def cycle_annuel(waterbody_id: str, visible_min: float = 0.5):
    mesures = lire_mesures(waterbody_id, visible_min)
    if len(mesures) == 0:
        raise HTTPException(status_code=404, detail="Aucune donnee pour ce lac")

    cycle = []
    for mois in range(1, 13):
        surfaces = surfaces_du_mois(mesures, mois)
        if len(surfaces) > 0:
            cycle.append({
                "mois": mois,
                "surface_moyenne_ha": round(moyenne(surfaces), 1),
                "nombre_mesures": len(surfaces),
            })
    return {"waterbody_id": waterbody_id, "cycle": cycle}


# Question 8 : mesures anormales d'un lac par rapport a son propre historique
@app.get("/api/waterbodies/{waterbody_id}/anomalies")
def detecter_anomalies(waterbody_id: str, sensibilite: float = 0.05, visible_min: float = 0.5):
    if sensibilite <= 0 or sensibilite > 0.5:
        raise HTTPException(status_code=400, detail="sensibilite doit etre entre 0 et 0.5")
    mesures = lire_mesures(waterbody_id, visible_min)
    if len(mesures) < 10:
        raise HTTPException(status_code=404, detail="Pas assez de mesures pour ce lac")

    # Deux indicateurs par mesure : ecart au meme mois, et variation depuis la mesure precedente
    analysees = []
    indicateurs = []
    for i in range(1, len(mesures)):
        surface = mesures[i]["surface"]
        precedente = mesures[i - 1]["surface"]
        normale = moyenne(surfaces_du_mois(mesures, mesures[i]["mois"]))
        if precedente == 0 or normale == 0:
            continue
        analysees.append(mesures[i])
        indicateurs.append([variation(normale, surface), variation(precedente, surface)])

    # Le modele repere les mesures les plus isolees : -1 = anomalie, 1 = normal
    modele = IsolationForest(contamination=sensibilite, random_state=0)
    resultats = modele.fit_predict(indicateurs)

    anomalies = []
    for i in range(len(resultats)):
        if resultats[i] == -1:
            anomalies.append({
                "date": analysees[i]["date"],
                "surface_area_hectares": round(analysees[i]["surface"], 1),
                "ecart_mois_pct": round(indicateurs[i][0], 1),
                "variation_pct": round(indicateurs[i][1], 1),
            })
    return {
        "waterbody_id": waterbody_id,
        "sensibilite": sensibilite,
        "nombre_mesures": len(resultats),
        "nombre_anomalies": len(anomalies),
        "anomalies": anomalies,
    }
