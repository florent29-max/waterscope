# Essai de détection d'anomalies (étape 18a) : python anomalies_essai.py <id_du_lac>
import sys
from elasticsearch import Elasticsearch
from sklearn.ensemble import IsolationForest

es = Elasticsearch("http://localhost:9200")
waterbody_id = sys.argv[1]

# 1) Lire toutes les mesures fiables du lac, de la plus ancienne à la plus récente
conditions = [
    {"term": {"waterbody_id": waterbody_id}},
    {"range": {"valid_pixel_ratio": {"gte": 0.5}}},
]
resultat = es.search(index="waterbody_stats", query={"bool": {"must": conditions}},
                     sort=[{"timestamp": "asc"}], size=1000)
mesures = []
for document in resultat["hits"]["hits"]:
    source = document["_source"]
    mesures.append({"date": source["timestamp"][:7],
                    "surface": source["surface_area_hectares"]})

# 2) Moyenne de chaque mois (1 à 12) sur tout l'historique
surfaces_par_mois = {}
for mesure in mesures:
    mois = int(mesure["date"][5:7])
    surfaces_par_mois.setdefault(mois, []).append(mesure["surface"])
moyenne_par_mois = {}
for mois, surfaces in surfaces_par_mois.items():
    moyenne_par_mois[mois] = sum(surfaces) / len(surfaces)

# 3) Deux indicateurs par mesure (on saute la première : pas de mesure précédente)
indicateurs = []
for i in range(1, len(mesures)):
    surface = mesures[i]["surface"]
    precedente = mesures[i - 1]["surface"]
    moyenne = moyenne_par_mois[int(mesures[i]["date"][5:7])]
    ecart_mois = (surface - moyenne) / moyenne * 100
    variation = (surface - precedente) / precedente * 100
    indicateurs.append([ecart_mois, variation])

# 4) Le modèle : on lui demande de signaler les 5 % de mesures les plus isolées
modele = IsolationForest(contamination=0.05, random_state=0)
resultats = modele.fit_predict(indicateurs)  # -1 = anomalie, 1 = normal

# 5) Afficher les anomalies trouvées
print(f"{len(indicateurs)} mesures analysées pour {waterbody_id}")
for i in range(len(indicateurs)):
    if resultats[i] == -1:
        mesure = mesures[i + 1]
        ecart_mois, variation = indicateurs[i]
        print(f"ANOMALIE {mesure['date']} : {round(mesure['surface'])} ha "
              f"(écart au mois {round(ecart_mois)} %, variation {round(variation)} %)")
