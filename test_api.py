from datetime import datetime
from fastapi.testclient import TestClient
import base
import main
from main import app

client = TestClient(app)
URL_ARAL = "/api/waterbodies/lake_aral_001/surface-area"


def test_accueil():
    reponse = client.get("/")
    assert reponse.status_code == 200


def test_serie_aral_existe():
    reponse = client.get(URL_ARAL)
    assert reponse.status_code == 200
    assert reponse.json()["nombre_mesures"] > 0


def test_serie_triee_par_date():
    serie = client.get(URL_ARAL).json()["serie"]
    dates = [mesure["date"] for mesure in serie]
    assert dates == sorted(dates)


def test_filtre_fiabilite():
    serie = client.get(URL_ARAL).json()["serie"]
    for mesure in serie:
        assert mesure["valid_pixel_ratio"] >= 0.5


def test_sans_filtre_plus_de_mesures():
    avec_filtre = client.get(URL_ARAL).json()["nombre_mesures"]
    sans_filtre = client.get(URL_ARAL, params={"visible_min": 0}).json()["nombre_mesures"]
    assert sans_filtre >= avec_filtre


def test_lac_inconnu():
    reponse = client.get("/api/waterbodies/lac_inexistant/surface-area")
    assert reponse.status_code == 404


# --- Question 3 : risque de secheresse ---
URL_SECHERESSE = "/api/analytics/drought-risk"


def test_secheresse_repond():
    reponse = client.get(URL_SECHERESSE)
    assert reponse.status_code == 200
    donnees = reponse.json()
    assert donnees["nombre_lacs"] == len(donnees["lacs"])


def test_secheresse_respecte_seuil():
    lacs = client.get(URL_SECHERESSE, params={"seuil": 10}).json()["lacs"]
    for lac in lacs:
        assert lac["variation_pct"] <= -10


def test_seuil_plus_bas_plus_de_lacs():
    seuil_40 = client.get(URL_SECHERESSE, params={"seuil": 40}).json()["nombre_lacs"]
    seuil_10 = client.get(URL_SECHERESSE, params={"seuil": 10}).json()["nombre_lacs"]
    assert seuil_10 >= seuil_40


def test_secheresse_sans_historique():
    reponse = client.get(URL_SECHERESSE, params={"mois": 200})   # ~17 ans avant : Sentinel-2 n existait pas
    assert reponse.status_code == 200
    assert reponse.json()["nombre_lacs"] == 0


# --- Question 5 : cycle annuel ---
URL_CYCLE_DER = "/api/waterbodies/lake_der_001/annual-cycle"


def test_cycle_repond():
    reponse = client.get(URL_CYCLE_DER)
    assert reponse.status_code == 200
    assert len(reponse.json()["cycle"]) > 0


def test_cycle_mois_tries_de_1_a_12():
    cycle = client.get(URL_CYCLE_DER).json()["cycle"]
    mois = [ligne["mois"] for ligne in cycle]
    assert len(mois) <= 12
    assert mois == sorted(mois)
    for numero in mois:
        assert 1 <= numero <= 12


def test_cycle_lac_inconnu():
    reponse = client.get("/api/waterbodies/lac_inexistant/annual-cycle")
    assert reponse.status_code == 404


# --- Question 4 : alertes de changement rapide ---
URL_ALERTES = "/api/analytics/alerts"


def test_alertes_repond():
    reponse = client.get(URL_ALERTES)
    assert reponse.status_code == 200
    donnees = reponse.json()
    assert donnees["nombre_alertes"] == len(donnees["alertes"])


def test_alertes_depassent_le_seuil():
    alertes = client.get(URL_ALERTES, params={"seuil": 5}).json()["alertes"]
    for alerte in alertes:
        assert abs(alerte["variation_pct"]) > 5


def test_seuil_plus_bas_plus_d_alertes():
    seuil_25 = client.get(URL_ALERTES, params={"seuil": 25}).json()["nombre_alertes"]
    seuil_5 = client.get(URL_ALERTES, params={"seuil": 5}).json()["nombre_alertes"]
    assert seuil_5 >= seuil_25


def test_alertes_sur_30_jours():
    alertes = client.get(URL_ALERTES, params={"seuil": 0}).json()["alertes"]
    for alerte in alertes:
        date_precedente = datetime.fromisoformat(alerte["date_precedente"])
        date_recente = datetime.fromisoformat(alerte["date_recente"])
        assert (date_recente - date_precedente).days <= 31


# --- Question 2 : surface actuelle vs moyenne du meme mois ---
URL_NORMALE_DER = "/api/waterbodies/lake_der_001/vs-normal"


def test_normale_repond():
    reponse = client.get(URL_NORMALE_DER)
    assert reponse.status_code == 200
    assert reponse.json()["nombre_annees"] >= 1


def test_normale_mesure_la_plus_recente():
    # La date actuelle doit etre la derniere date de la serie (question 1)
    actuelle = client.get(URL_NORMALE_DER).json()["date_actuelle"]
    serie = client.get("/api/waterbodies/lake_der_001/surface-area").json()["serie"]
    assert actuelle == serie[-1]["date"]


def test_normale_ecart_coherent():
    donnees = client.get(URL_NORMALE_DER).json()
    actuelle = donnees["surface_actuelle_ha"]
    moyenne = donnees["moyenne_historique_ha"]
    ecart_calcule = (actuelle - moyenne) / moyenne * 100
    # Petite tolerance a cause des arrondis
    assert abs(ecart_calcule - donnees["ecart_pct"]) < 0.2


def test_normale_lac_inconnu():
    reponse = client.get("/api/waterbodies/lac_inexistant/vs-normal")
    assert reponse.status_code == 404


# --- Question 8 : detection d'anomalies (Isolation Forest) ---
URL_ANOMALIES_DER = "/api/waterbodies/lake_der_001/anomalies"


def test_anomalies_repond():
    reponse = client.get(URL_ANOMALIES_DER)
    assert reponse.status_code == 200
    assert reponse.json()["nombre_anomalies"] > 0


def test_anomalies_trouve_aout_2025():
    # Le pic connu du Der (5 494 ha en aout 2025) doit etre detecte
    anomalies = client.get(URL_ANOMALIES_DER).json()["anomalies"]
    dates = []
    for anomalie in anomalies:
        dates.append(anomalie["date"][:7])
    assert "2025-08" in dates


def test_anomalies_sensibilite_plus_haute_plus_d_anomalies():
    peu = client.get(URL_ANOMALIES_DER, params={"sensibilite": 0.05}).json()
    beaucoup = client.get(URL_ANOMALIES_DER, params={"sensibilite": 0.15}).json()
    assert beaucoup["nombre_anomalies"] > peu["nombre_anomalies"]


def test_anomalies_lac_inconnu():
    reponse = client.get("/api/waterbodies/lac_inexistant/anomalies")
    assert reponse.status_code == 404


def test_anomalies_sensibilite_invalide():
    reponse = client.get(URL_ANOMALIES_DER, params={"sensibilite": 0.9})
    assert reponse.status_code == 400


def test_anomalies_dates_comme_la_serie():
    # Chaque date d'anomalie doit exister dans la serie (meme format AAAA-MM-JJ)
    anomalies = client.get(URL_ANOMALIES_DER).json()["anomalies"]
    serie = client.get("/api/waterbodies/lake_der_001/surface-area").json()["serie"]
    dates_serie = []
    for mesure in serie:
        dates_serie.append(mesure["date"])
    for anomalie in anomalies:
        assert anomalie["date"] in dates_serie


# --- Liste des lacs (carte) et region ---
def test_liste_des_lacs():
    lacs = client.get("/api/waterbodies").json()
    assert len(lacs) == 5
    for lac in lacs:
        assert -90 <= lac["latitude"] <= 90
        assert -180 <= lac["longitude"] <= 180


def test_secheresse_par_region():
    # seuil tres bas : tous les lacs de la region sont renvoyes
    lacs = client.get(URL_SECHERESSE, params={"seuil": -1000, "region": "Grand Est"}).json()["lacs"]
    assert len(lacs) == 1
    assert lacs[0]["waterbody_id"] == "lake_der_001"


# --- Secheresse avec des donnees simulees (sans Elasticsearch) ---
def fausse_recherche(**parametres):
    """Deux lacs inventes : l'un perd 50 %, l'autre 10 %."""
    def paquet(nom, ancien, recent, variation):
        moyennes = {"ancien": {"moyenne": {"value": ancien}}, "recent": {"moyenne": {"value": recent}}}
        return {"key": nom, "periodes": {"buckets": moyennes}, "variation": {"value": variation}}

    paquets = [paquet("lac_sec", 1000, 500, -50), paquet("lac_stable", 1000, 900, -10)]
    return {"aggregations": {"par_lac": {"buckets": paquets}}}


def test_secheresse_donnees_simulees(monkeypatch):
    monkeypatch.setattr(main.es, "search", fausse_recherche)
    donnees = client.get(URL_SECHERESSE).json()
    assert donnees["nombre_lacs"] == 1
    assert donnees["lacs"][0]["waterbody_id"] == "lac_sec"


# --- Elasticsearch : sante et operations de base (CRUD) ---
def test_sante_elasticsearch():
    assert base.verifier_sante() in ["green", "yellow"]


def test_crud_mesure():
    base.enregistrer_mesure("test_001", {"waterbody_id": "test_001", "surface_area_hectares": 1000})
    assert base.lire_mesure("test_001")["surface_area_hectares"] == 1000
    base.modifier_mesure("test_001", {"surface_area_hectares": 2000})
    assert base.lire_mesure("test_001")["surface_area_hectares"] == 2000
    base.supprimer_mesure("test_001")
    assert not base.es.exists(index=base.INDEX, id="test_001")
