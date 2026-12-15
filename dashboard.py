import requests
import pandas as pd
import streamlit as st
from lacs import LACS

# Le tableau de bord appelle notre API FastAPI (qui lit Elasticsearch)
API = "http://localhost:8000"

st.title("WaterScope")
st.write("Surface d'eau des lacs, mesurée chaque mois par le satellite Sentinel-2.")

# Liste des noms (pour la liste deroulante) et nom de chaque identifiant (pour les tableaux)
noms = []
noms_par_id = {}
for lac in LACS:
    noms.append(lac["nom"])
    noms_par_id[lac["id"]] = lac["nom"]
nom_choisi = st.selectbox("Choisis un lac", noms)

# On retrouve l'identifiant du lac choisi
for lac in LACS:
    if lac["nom"] == nom_choisi:
        waterbody_id = lac["id"]

# Question 1 : evolution de la surface
try:
    reponse = requests.get(f"{API}/api/waterbodies/{waterbody_id}/surface-area")
except requests.exceptions.ConnectionError:
    st.error("L'API ne répond pas. Lance-la d'abord avec : uvicorn main:app --reload")
    st.stop()

if reponse.status_code == 404:
    st.warning("Aucune donnée pour ce lac.")
    st.stop()

serie = reponse.json()["serie"]

# Tableau pandas : une ligne par mois, la date au format date
tableau = pd.DataFrame(serie)
tableau["date"] = pd.to_datetime(tableau["date"])

st.subheader("Évolution de la surface d'eau")
annees = st.slider("Nombre d'années à afficher", min_value=1, max_value=10, value=10)
debut = pd.Timestamp.today() - pd.DateOffset(years=annees)
st.line_chart(tableau[tableau["date"] >= debut], x="date", y="surface_area_hectares", y_label="Surface (ha)")
st.caption(f"{len(serie)} mesures fiables (au moins 50 % de pixels visibles).")

# Question 2 : surface actuelle vs moyenne du meme mois les annees precedentes
st.subheader("Comparaison avec les années précédentes")
reponse = requests.get(f"{API}/api/waterbodies/{waterbody_id}/vs-normal")
if reponse.status_code == 200:
    normale = reponse.json()
    st.metric(
        label=f"Surface mesurée le {normale['date_actuelle']}",
        value=f"{round(normale['surface_actuelle_ha'])} ha",
        delta=f"{normale['ecart_pct']} % par rapport à la moyenne",
    )
    st.caption(
        f"Moyenne du même mois sur {normale['nombre_annees']} années : "
        f"{round(normale['moyenne_historique_ha'])} ha."
    )
else:
    st.info("Pas assez d'historique pour comparer ce mois.")

# Question 5 : cycle annuel moyen (un baton par mois)
st.subheader("Cycle annuel moyen")
reponse = requests.get(f"{API}/api/waterbodies/{waterbody_id}/annual-cycle")
if reponse.status_code == 200:
    cycle = pd.DataFrame(reponse.json()["cycle"])
    st.bar_chart(cycle, x="mois", y="surface_moyenne_ha",
                 x_label="Mois (1 = janvier)", y_label="Surface moyenne (ha)")
    st.caption("Moyenne de chaque mois sur toutes les années disponibles depuis 2017.")

# Question 8 : mesures anormales (Isolation Forest, entraîné sur l'historique du lac)
st.subheader("Détection d'anomalies (machine learning)")
pourcentage = st.slider("Part des mesures à signaler (%)", min_value=1, max_value=20, value=5)
reponse = requests.get(f"{API}/api/waterbodies/{waterbody_id}/anomalies",
                       params={"sensibilite": pourcentage / 100})
if reponse.status_code == 200:
    anomalies = reponse.json()["anomalies"]
    dates_anomalies = []
    for anomalie in anomalies:
        dates_anomalies.append(anomalie["date"])

    # Deux colonnes : les mesures normales (bleu) et les anomalies (rouge)
    normales = []
    anormales = []
    for mesure in serie:
        if mesure["date"] in dates_anomalies:
            normales.append(None)
            anormales.append(mesure["surface_area_hectares"])
        else:
            normales.append(mesure["surface_area_hectares"])
            anormales.append(None)
    tableau["Mesure normale"] = normales
    tableau["Anomalie"] = anormales
    st.scatter_chart(tableau, x="date", y=["Mesure normale", "Anomalie"],
                     color=["#4c78a8", "#e45756"], y_label="Surface (ha)")

    st.dataframe(pd.DataFrame(anomalies), hide_index=True)
    st.caption("Le modèle repère les mesures inhabituelles, mais pas leur cause : "
               "erreur de mesure (reflets, brume) ou vrai événement.")
else:
    st.info("Pas assez de mesures pour détecter des anomalies.")

# ----- Partie « tous les lacs » -----
st.header("Tous les lacs")

# Carte des lacs surveilles
lacs = requests.get(f"{API}/api/waterbodies").json()
st.map(pd.DataFrame(lacs), size=20000)
regions = ["Toutes"]
for lac in lacs:
    regions.append(lac["region"])

# Question 3 : lacs en forte baisse
st.subheader("Lacs en forte baisse (sécheresse)")
region = st.selectbox("Région", regions)
seuil_baisse = st.slider("Baisse minimale (%)", min_value=5, max_value=80, value=40)
mois = st.slider("Comparer avec combien de mois plus tôt ?", min_value=12, max_value=108, value=12, step=12)
parametres = {"seuil": seuil_baisse, "mois": mois}
if region != "Toutes":
    parametres["region"] = region
reponse = requests.get(f"{API}/api/analytics/drought-risk", params=parametres)
lacs_en_baisse = reponse.json()["lacs"]

if len(lacs_en_baisse) == 0:
    st.success(f"Aucun lac n'a perdu plus de {seuil_baisse} % en {mois} mois.")
else:
    # On remplace l'identifiant par le vrai nom du lac
    for ligne in lacs_en_baisse:
        ligne["waterbody_id"] = noms_par_id[ligne["waterbody_id"]]
    st.dataframe(pd.DataFrame(lacs_en_baisse), hide_index=True)
st.caption("Moyenne des 3 derniers mois comparée aux mêmes 3 mois, plus tôt.")

# Question 4 : alertes de changement rapide
st.subheader("Alertes : changement rapide en 30 jours")
seuil_alerte = st.slider("Changement minimal (%)", min_value=5, max_value=50, value=25)
reponse = requests.get(f"{API}/api/analytics/alerts", params={"seuil": seuil_alerte})
alertes = reponse.json()["alertes"]

if len(alertes) == 0:
    st.success(f"Aucune alerte : aucun lac n'a changé de plus de {seuil_alerte} % en un mois.")
else:
    for ligne in alertes:
        ligne["waterbody_id"] = noms_par_id[ligne["waterbody_id"]]
    st.warning(f"{len(alertes)} alerte(s)")
    st.dataframe(pd.DataFrame(alertes), hide_index=True)
st.caption("Compare les deux dernières mesures fiables de chaque lac, si elles se suivent.")
