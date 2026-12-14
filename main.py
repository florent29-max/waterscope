from datetime import datetime
from fastapi import FastAPI, HTTPException
from elasticsearch import Elasticsearch
from sklearn.ensemble import IsolationForest

app = FastAPI(title="WaterScope API")
es = Elasticsearch("http://localhost:9200")
INDEX = "waterbody_stats"


@app.get("/")
def accueil():
    return {"message": "Bienvenue sur l'API WaterScope"}


@app.get("/api/waterbodies/{waterbody_id}/surface-area")
def serie_temporelle(
    waterbody_id: str,
    date_debut: str = "2000-01-01",
    date_fin: str = "2100-01-01",
    visible_min: float = 0.5,
):
    """Renvoie l'evolution de la surface d'eau d'un lac, mois par mois."""

    # La requete Elasticsearch : les 3 conditions doivent etre vraies
    requete = {
        "bool": {
            "must": [
                {"term": {"waterbody_id": waterbody_id}},
                {"range": {"timestamp": {"gte": date_debut, "lte": date_fin}}},
                {"range": {"valid_pixel_ratio": {"gte": visible_min}}},
            ]
        }
    }
    resultat = es.search(index=INDEX, query=requete, sort=[{"timestamp": "asc"}], size=1000)
    documents = resultat["hits"]["hits"]

    # Aucun resultat : on renvoie une erreur 404
    if len(documents) == 0:
        raise HTTPException(status_code=404, detail="Aucune donnee pour ce lac sur cette periode")

    # On garde seulement les informations utiles
    serie = []
    for doc in documents:
        mesure = doc["_source"]
        serie.append({
            "date": mesure["timestamp"][:10],
            "surface_area_hectares": round(mesure["surface_area_hectares"], 1),
            "valid_pixel_ratio": round(mesure["valid_pixel_ratio"], 2),
        })

    return {"waterbody_id": waterbody_id, "nombre_mesures": len(serie), "serie": serie}


@app.get("/api/waterbodies/{waterbody_id}/annual-cycle")
def cycle_annuel(waterbody_id: str, visible_min: float = 0.5):
    """Renvoie la surface moyenne du lac pour chaque mois de l'annee (1 a 12)."""

    requete = {
        "bool": {
            "must": [
                {"term": {"waterbody_id": waterbody_id}},
                {"range": {"valid_pixel_ratio": {"gte": visible_min}}},
            ]
        }
    }

    # Un paquet par mois de l'annee : aout 2025 et aout 2026 vont dans le paquet 8
    aggregations = {
        "par_mois": {
            "terms": {
                "script": "doc['timestamp'].value.getMonthValue()",
                "value_type": "long",
                "size": 12,
                "order": {"_key": "asc"},
            },
            "aggs": {"surface_moyenne": {"avg": {"field": "surface_area_hectares"}}},
        }
    }
    resultat = es.search(index=INDEX, query=requete, aggs=aggregations, size=0)
    paquets = resultat["aggregations"]["par_mois"]["buckets"]

    # Aucun resultat : on renvoie une erreur 404
    if len(paquets) == 0:
        raise HTTPException(status_code=404, detail="Aucune donnee pour ce lac")

    cycle = []
    for paquet in paquets:
        cycle.append({
            "mois": paquet["key"],
            "surface_moyenne_ha": round(paquet["surface_moyenne"]["value"], 1),
            "nombre_mesures": paquet["doc_count"],
        })

    return {"waterbody_id": waterbody_id, "cycle": cycle}


@app.get("/api/waterbodies/{waterbody_id}/vs-normal")
def comparaison_normale(waterbody_id: str, visible_min: float = 0.5):
    """Compare la derniere mesure du lac a la moyenne du meme mois les annees precedentes."""

    # Conditions communes : le bon lac et une mesure fiable
    conditions = [
        {"term": {"waterbody_id": waterbody_id}},
        {"range": {"valid_pixel_ratio": {"gte": visible_min}}},
    ]

    # 1. La mesure fiable la plus recente
    resultat = es.search(index=INDEX, query={"bool": {"must": conditions}},
                         sort=[{"timestamp": "desc"}], size=1)
    documents = resultat["hits"]["hits"]
    if len(documents) == 0:
        raise HTTPException(status_code=404, detail="Aucune donnee pour ce lac")

    actuelle = documents[0]["_source"]
    mois = int(actuelle["timestamp"][5:7])   # "2026-10-01..." -> 10

    # 2. Les mesures du meme mois, strictement AVANT la mesure actuelle
    meme_mois = {
        "script": {
            "script": {
                "source": "doc['timestamp'].value.getMonthValue() == params.mois",
                "params": {"mois": mois},
            }
        }
    }
    avant = {"range": {"timestamp": {"lt": actuelle["timestamp"]}}}
    requete = {"bool": {"must": conditions + [meme_mois, avant]}}

    aggregations = {"moyenne": {"avg": {"field": "surface_area_hectares"}}}
    resultat = es.search(index=INDEX, query=requete, aggs=aggregations, size=0)

    # Une mesure par an pour ce mois : nombre de documents = nombre d'annees
    nombre_annees = resultat["hits"]["total"]["value"]
    if nombre_annees == 0:
        raise HTTPException(status_code=404, detail="Pas d'historique pour ce mois")

    surface_actuelle = actuelle["surface_area_hectares"]
    moyenne = resultat["aggregations"]["moyenne"]["value"]
    ecart_pct = (surface_actuelle - moyenne) / moyenne * 100

    return {
        "waterbody_id": waterbody_id,
        "date_actuelle": actuelle["timestamp"][:10],
        "surface_actuelle_ha": round(surface_actuelle, 1),
        "mois": mois,
        "moyenne_historique_ha": round(moyenne, 1),
        "nombre_annees": nombre_annees,
        "ecart_pct": round(ecart_pct, 1),
    }


@app.get("/api/analytics/drought-risk")
def risque_secheresse(seuil: float = 40.0, mois: int = 12, visible_min: float = 0.5):
    """Liste les lacs dont la surface a baisse de plus de `seuil` % en `mois` mois."""

    # Recent : les 3 derniers mois complets. Ancien : les memes 3 mois, `mois` mois plus tot.
    periodes = {
        "date_range": {
            "field": "timestamp",
            "keyed": True,
            "ranges": [
                {"key": "ancien", "from": f"now-{mois + 3}M/M", "to": f"now-{mois}M/M"},
                {"key": "recent", "from": "now-3M/M", "to": "now/M"},
            ],
        },
        "aggs": {"surface_moyenne": {"avg": {"field": "surface_area_hectares"}}},
    }

    # Variation en % calculee par Elasticsearch
    variation = {
        "bucket_script": {
            "buckets_path": {
                "ancien": "periodes['ancien']>surface_moyenne",
                "recent": "periodes['recent']>surface_moyenne",
            },
            "script": "(params.recent - params.ancien) / params.ancien * 100",
        }
    }

    # Un paquet par lac (100 lacs maximum)
    aggregations = {
        "par_lac": {
            "terms": {"field": "waterbody_id", "size": 100},
            "aggs": {"periodes": periodes, "variation_pct": variation},
        }
    }

    filtre = {"range": {"valid_pixel_ratio": {"gte": visible_min}}}
    resultat = es.search(index=INDEX, query=filtre, aggs=aggregations, size=0)

    lacs = []
    for paquet in resultat["aggregations"]["par_lac"]["buckets"]:
        # Pas de variation si une des deux periodes n'a aucune mesure fiable
        if "variation_pct" not in paquet:
            continue

        variation_pct = paquet["variation_pct"]["value"]
        if variation_pct <= -seuil:
            moyennes = paquet["periodes"]["buckets"]
            lacs.append({
                "waterbody_id": paquet["key"],
                "surface_ancienne_ha": round(moyennes["ancien"]["surface_moyenne"]["value"], 1),
                "surface_recente_ha": round(moyennes["recent"]["surface_moyenne"]["value"], 1),
                "variation_pct": round(variation_pct, 1),
            })

    return {"seuil": seuil, "mois": mois, "nombre_lacs": len(lacs), "lacs": lacs}


@app.get("/api/analytics/alerts")
def alertes_changement(seuil: float = 25.0, visible_min: float = 0.5):
    """Alerte si la surface d'un lac a change de plus de `seuil` % en 30 jours."""

    filtre = {"range": {"valid_pixel_ratio": {"gte": visible_min}}}

    # Un paquet par lac, avec ses 2 mesures fiables les plus recentes
    aggregations = {
        "par_lac": {
            "terms": {"field": "waterbody_id", "size": 100},
            "aggs": {
                "deux_dernieres": {
                    "top_hits": {
                        "size": 2,
                        "sort": [{"timestamp": "desc"}],
                        "_source": ["timestamp", "surface_area_hectares"],
                    }
                }
            },
        }
    }
    resultat = es.search(index=INDEX, query=filtre, aggs=aggregations, size=0)

    alertes = []
    for paquet in resultat["aggregations"]["par_lac"]["buckets"]:
        mesures = paquet["deux_dernieres"]["hits"]["hits"]
        # Il faut deux mesures pour comparer
        if len(mesures) < 2:
            continue

        recente = mesures[0]["_source"]
        precedente = mesures[1]["_source"]

        # Les deux mesures doivent etre espacees de 31 jours au plus (deux mois qui se suivent)
        date_recente = datetime.fromisoformat(recente["timestamp"])
        date_precedente = datetime.fromisoformat(precedente["timestamp"])
        if (date_recente - date_precedente).days > 31:
            continue

        # Pas de calcul possible si la surface precedente vaut 0
        ancienne = precedente["surface_area_hectares"]
        nouvelle = recente["surface_area_hectares"]
        if ancienne == 0:
            continue
        variation_pct = (nouvelle - ancienne) / ancienne * 100

        # Alerte dans les deux sens : forte baisse OU forte hausse
        if abs(variation_pct) > seuil:
            alertes.append({
                "waterbody_id": paquet["key"],
                "date_precedente": precedente["timestamp"][:10],
                "surface_precedente_ha": round(ancienne, 1),
                "date_recente": recente["timestamp"][:10],
                "surface_recente_ha": round(nouvelle, 1),
                "variation_pct": round(variation_pct, 1),
            })

    return {"seuil": seuil, "nombre_alertes": len(alertes), "alertes": alertes}


# Question 8 : mesures anormales d'un lac par rapport à son propre historique
@app.get("/api/waterbodies/{waterbody_id}/anomalies")
def anomalies(waterbody_id: str, sensibilite: float = 0.05, visible_min: float = 0.5):
    if sensibilite <= 0 or sensibilite > 0.5:
        raise HTTPException(status_code=400, detail="sensibilite doit etre entre 0 et 0.5")

    # 1) Toutes les mesures fiables du lac, de la plus ancienne à la plus récente
    conditions = [
        {"term": {"waterbody_id": waterbody_id}},
        {"range": {"valid_pixel_ratio": {"gte": visible_min}}},
    ]
    resultat = es.search(index=INDEX, query={"bool": {"must": conditions}},
                         sort=[{"timestamp": "asc"}], size=1000)
    mesures = []
    for document in resultat["hits"]["hits"]:
        mesures.append(document["_source"])
    if len(mesures) < 10:
        raise HTTPException(status_code=404, detail="Pas assez de mesures pour ce lac")

    # 2) Moyenne de chaque mois (1 à 12) sur tout l'historique
    surfaces_par_mois = {}
    for mesure in mesures:
        mois = int(mesure["timestamp"][5:7])
        surfaces_par_mois.setdefault(mois, []).append(mesure["surface_area_hectares"])
    moyenne_par_mois = {}
    for mois, surfaces in surfaces_par_mois.items():
        moyenne_par_mois[mois] = sum(surfaces) / len(surfaces)

    # 3) Deux indicateurs par mesure (la première n'a pas de mesure précédente)
    indicateurs = []
    mesures_analysees = []
    for i in range(1, len(mesures)):
        surface = mesures[i]["surface_area_hectares"]
        precedente = mesures[i - 1]["surface_area_hectares"]
        moyenne = moyenne_par_mois[int(mesures[i]["timestamp"][5:7])]
        if precedente == 0 or moyenne == 0:
            continue  # on ne peut pas diviser par 0
        ecart_mois = (surface - moyenne) / moyenne * 100
        variation = (surface - precedente) / precedente * 100
        indicateurs.append([ecart_mois, variation])
        mesures_analysees.append(mesures[i])

    # 4) Le modèle signale la part "sensibilite" des mesures les plus isolées
    modele = IsolationForest(contamination=sensibilite, random_state=0)
    resultats = modele.fit_predict(indicateurs)  # -1 = anomalie, 1 = normal

    # 5) On garde seulement les anomalies
    liste_anomalies = []
    for i in range(len(indicateurs)):
        if resultats[i] == -1:
            liste_anomalies.append({
                "date": mesures_analysees[i]["timestamp"][:10],
                "surface_area_hectares": mesures_analysees[i]["surface_area_hectares"],
                "ecart_mois_pct": round(indicateurs[i][0], 1),
                "variation_pct": round(indicateurs[i][1], 1),
            })

    return {
        "waterbody_id": waterbody_id,
        "sensibilite": sensibilite,
        "nombre_mesures": len(indicateurs),
        "nombre_anomalies": len(liste_anomalies),
        "anomalies": liste_anomalies,
    }
