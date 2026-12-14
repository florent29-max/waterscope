# WaterScope – Contexte du projet

## Le projet en bref

Projet IA de Bachelor 3 à l'IPSA (enseignant : Othmane Ansari).
**WaterScope** surveille la surface d'eau de lacs et réservoirs :
un service Python interroge la **Statistical API de Sentinel Hub** (Copernicus Data Space Ecosystem),
calcule la surface d'eau par mois, stocke uniquement les résultats dans **Elasticsearch**,
et les expose via une **API FastAPI** (puis un tableau de bord Streamlit au mois 4).

Plan imposé (4 mois) :
- Mois 1 : environnement automatisé + ingestion d'un lac + visualisation Kibana
- Mois 2-3 : API FastAPI répondant aux questions 1 à 5 du sujet, chaque endpoint testé avec Pytest.
  L'API interroge **Elasticsearch uniquement**, jamais Sentinel Hub directement.
- Mois 4 : tableau de bord Streamlit + une question avancée (6, 8 ou 9)

Questions 1 à 5 du sujet :
1. Évolution de la surface d'un lac sur une période (graphique)
2. Surface actuelle vs moyenne sur 10 ans du même mois
3. Lister les lacs ayant perdu plus de X % (défaut 40 %) en N mois (défaut 12)
4. Alerter sur un changement de plus de 25 % en 30 jours
5. Cycle annuel moyen d'un réservoir (moyennes mensuelles)

## Règles de travail (IMPORTANT)

- **Répondre en français.**
- L'étudiant **apprend** : avancer **une étape à la fois**, expliquer simplement **avant** de modifier,
  et attendre qu'il ait testé et compris avant de passer à l'étape suivante.
  Après chaque étape, poser une petite question de compréhension.
- Écrire du **Python le plus simple possible** : peu de lignes, pas d'astuces, noms clairs en français,
  commentaires courts. Pas de classes ni d'abstractions inutiles.
- Ne pas écrire tout le projet d'un coup ; ne pas modifier des fichiers sans rapport avec l'étape en cours.
- **Ne jamais afficher, lire ni modifier le fichier `.env`** (il contient le secret Sentinel Hub).
- Tenir `requirements.txt` à jour quand une bibliothèque est ajoutée.
- Chaque nouvel endpoint doit avoir ses tests dans `test_api.py` (lancer avec `pytest -v`).
- Après chaque étape terminée, mettre à jour la section « État d'avancement » de ce fichier.

## Environnement

- Windows + **WSL2 Ubuntu** ; le projet est dans `~/waterscope`. L'étudiant débute avec le terminal.
- Docker Desktop (intégration WSL activée). Syntaxe : `docker compose` (avec espace), pas `docker-compose`.
- Elasticsearch et Kibana **8.11.0** via `docker-compose.yml` (single-node, sécurité désactivée, 1 Go de RAM pour ES).
  - Elasticsearch : http://localhost:9200
  - Kibana : http://localhost:5601 (attention : pas le site Elastic Cloud)
- Python 3.14 dans un environnement virtuel `venv` (activer avec `source venv/bin/activate`).
- Routine de redémarrage : lancer Docker Desktop, puis
  `cd ~/waterscope && docker compose up -d && source venv/bin/activate`.
- API : `uvicorn main:app --reload` → documentation interactive sur http://localhost:8000/docs

## Fichiers

| Fichier | Rôle |
|---|---|
| `docker-compose.yml` | conteneurs Elasticsearch (healthcheck) + Kibana + `ingestion` (profil, lancé à la demande), volume `es_data` |
| `Dockerfile` / `.dockerignore` | image Python 3.14 du service d'ingestion (`.env` et `venv` exclus de l'image) |
| `setup_environment.sh` | installation idempotente : Docker, dossiers, `.env`, conteneurs, index, venv |
| `requirements.txt` | requests, elasticsearch>=8,<9, python-dotenv, pytest, fastapi, uvicorn, httpx (le 2026-11-15, `httpx2` a été remplacé par `httpx` par erreur, pris pour une coquille ; or Starlette recommande `httpx2` dans un avertissement de dépréciation : choix à refaire) |
| `.env` | identifiants Sentinel Hub + réglages (SECRET, ne pas toucher) |
| `sentinel.py` | `obtenir_token()` (token gardé en mémoire) et `calculer_surfaces(geometry, surface_zone_ha, date_debut, date_fin)` |
| `lacs.py` | liste `LACS` : id, nom, bbox `[lon_min, lat_min, lon_max, lat_max]` |
| `ingestion.py` | pour chaque lac (ou un seul : `python ingestion.py <id>`) : Sentinel Hub → Elasticsearch, logs dans `logs/waterscope.log` ; adresse ES via `ES_HOST` (défaut localhost) |
| `main.py` | API FastAPI |
| `test_api.py` | tests Pytest de l'API (TestClient) |
| `dashboard.py` | tableau de bord Streamlit ; appelle l'API FastAPI avec `requests` (jamais ES directement) |
| `anomalies_essai.py` | essai Isolation Forest (étape 18a) : `python anomalies_essai.py <id>` |
| `es_test.py` | ancien exercice CRUD Elasticsearch |

## Choix techniques déjà faits

- **Evalscript** : NDWI = (B03 − B08) / (B03 + B08), seuil **0.2** ; masque nuages via SCL,
  classes conservées **[4, 5, 6, 7]** ; sortie `dataMask` obligatoire pour la Statistical API.
  Résolution `resx = resy = 0.001` (degrés), `maxCloudCoverage` = 20.
- **Surface** : `mean` de la sortie water (0/1) = fraction d'eau ; surface (ha) = fraction × surface de la bbox.
  Surface de la bbox : 1° lat ≈ 111,32 km, 1° lon ≈ 111,32 km × cos(latitude moyenne) ; 1 km² = 100 ha.
- Les lacs sont décrits par un **rectangle (bbox)** vérifié à la main sur geojson.io
  (inclut un peu de terre et quelques petits étangs).
- **Index `waterbody_stats`** (0 réplique) : `waterbody_id` keyword, `name` text, `timestamp` date,
  `surface_area_hectares` float, `water_fraction` float, `valid_pixel_ratio` float, `geometry` geo_shape.
- Identifiant de document : `{waterbody_id}_{AAAA-MM}` → relancer l'ingestion **remplace** sans dupliquer.
- **On enregistre toutes les mesures** avec leur `valid_pixel_ratio` et on **filtre à la requête**
  (défaut `valid_pixel_ratio >= 0.5`, paramètre `visible_min` réglable). Les mois d'hiver (nuages, glace)
  sont souvent peu fiables.
- Données ingérées : de **2017-01/02 à 2026-10** pour 5 lacs (historique ajouté à l'étape 16b) :
  `lake_aral_001`, `lake_mead_001`, `lake_der_001`, `lake_serre_ponson_001`, `lake_annecy_001`
  (**562 documents**, 106 à 117 par lac ; les mois sans aucune image exploitable sont absents).
  Annecy (ajouté le 2026-11-15 via le conteneur) : mois fiables ≈ 2 600–2 950 ha (surface réelle ≈ 2 760 ha),
  mais quelques mois aberrants même avec une bonne fiabilité (ex. 2025-06 : 897 ha, fiabilité 1.0).

## État d'avancement

Mois 1 : terminé (le rapport de familiarisation a été volontairement laissé de côté).
- Environnement, docker compose, index, script shell, service Python (CRUD, Sentinel Hub, ingestion),
  visualisation Kibana (data view « Surfaces d'eau », dashboard « WaterScope - Mer d'Aral »),
  token gardé en mémoire, logs dans un fichier.

Mois 2 :
- Étape 9 ✅ premier serveur FastAPI (`GET /`)
- Étape 10 ✅ `GET /api/waterbodies/{waterbody_id}/surface-area`
  (paramètres date_debut, date_fin, visible_min ; 404 si aucune donnée) – question 1
- Étape 11 ✅ 6 tests Pytest qui passent
- Étape 12 ✅ 4 lacs dans `lacs.py`, ingestion multi-lacs
- Étape 13 ✅ `GET /api/analytics/drought-risk` (question 3, user story US3.2) + 4 tests (10 tests au total).
  Méthode : moyenne des 3 derniers mois complets vs moyenne des mêmes 3 mois N mois plus tôt
  (comparaison d'une année sur l'autre pour éviter l'effet des saisons, ex. le Der vidé chaque automne).
  Calcul dans Elasticsearch : agrégation `terms` par lac → `date_range` (keyed, date math `now-3M/M`…)
  → `avg` ; puis `bucket_script` pour la variation en %. Paramètres : `seuil` (40), `mois` (12),
  `visible_min` (0.5). Lac ignoré si une des deux périodes n'a aucune mesure fiable.
  Vérifié à la main (nov. 2026, seuil 10) : Lake Mead −11,4 %, Der −23,1 % (dû surtout à août 2025,
  fiabilité 0,54 ; avec `visible_min=0.6` le Der disparaît).
  Lancer les tests avec `pytest test_api.py -v` (`es_test.py` se connecte à ES dès son import).

Livrable « 3 dockers » ✅ (2026-11-15) : 3ᵉ service `ingestion` dans docker-compose.
- Tous les lacs : `docker compose run --rm ingestion`
- Un seul lac (ajouté dans `lacs.py`) : `docker compose run --rm ingestion python ingestion.py <id>`
- Reconstruire l'image après une modification du code : `docker compose build ingestion`
- Testé : ingestion du Der via le conteneur, 99 documents (remplacés, pas dupliqués), 10 tests OK.

- Étape 14 ✅ `GET /api/waterbodies/{waterbody_id}/annual-cycle` (question 5) + 3 tests (13 tests au total).
  Agrégation `terms` avec script `doc['timestamp'].value.getMonthValue()` et **`value_type: long`**
  (sinon les mois sont du texte, triés « 1, 10, 11, 12, 2… ») → `avg` ; renvoie mois, surface moyenne,
  nombre de mesures ; 404 si aucune donnée. Paramètre `visible_min` (0.5).
  Vérifié : le Der est plein mars–août (≈ 4 000 ha), vidé en octobre (≈ 2 400 ha).
  Avec 25 mois de données, chaque mois n'a que 1 à 3 mesures.

- Étape 15 ✅ `GET /api/analytics/alerts` (question 4) + 4 tests (17 tests au total).
  Pour chaque lac : `terms` → `top_hits` (2 dernières mesures fiables, tri date décroissante) ;
  en Python : alerte si les 2 dates sont espacées de ≤ 31 jours et `abs(variation) > seuil`
  (hausse OU baisse). Paramètres : `seuil` (25), `visible_min` (0.5). Lac ignoré si surface précédente = 0.
  Vérifié (nov. 2026) : 0 alerte à 25 %, Der −22,2 % (sept. → oct. 2026) à 20 %.
  Limite : une mesure aberrante peut déclencher une fausse alerte.

- Étape 16a ✅ `GET /api/waterbodies/{waterbody_id}/vs-normal` (question 2) + 4 tests (21 tests au total).
  1) dernière mesure fiable (tri desc, size 1) ; 2) même mois (requête `script` getMonthValue == params.mois)
  ET strictement avant (`lt`) → `avg` ; `hits.total.value` = nombre d'années (1 doc par lac et par mois).
  Renvoie date/surface actuelles, mois, moyenne historique, nombre_annees, ecart_pct ; 404 si aucune donnée
  ou aucun historique. Pour l'instant 1 à 2 années seulement (ex. Der oct. 2026 : +5,8 % sur 2 ans).
  Les questions 1 à 5 sont toutes couvertes.
  Rappel : l'API se lance à part (`uvicorn main:app --reload`), elle n'est pas dans Docker.

- Étape 16b ✅ historique depuis 2017 pour les 5 lacs (2026-11-26).
  `ingestion.py` accepte une période : `python ingestion.py <id> 2017-01-01 2024-10-01` (fin exclue ;
  sans dates = période par défaut). Penser à `docker compose build ingestion` pour l'utiliser via Docker.
  ✅ Annecy fait (2026-11-26, en local avec le venv) : 85 mois en 22 s, premières données **2017-02**
  → 110 documents pour Annecy, 209 au total. `vs-normal` Annecy : 9 années, +1,6 % (au lieu de +13,1 % sur 1 an).
  Le cycle annuel d'Annecy reste bruité (déc. 486 ha sur 2 mesures, juin ≈ 1 880 ha) : erreurs de mesure NDWI.
  `test_secheresse_sans_historique` passé de `mois=60` à `mois=200` (60 mois tombe maintenant dans l'historique).
  ✅ Der (82 mois) et Serre-Ponçon (88 mois) faits le 2026-11-26 → 379 documents au total, 21 tests OK.
  `vs-normal` en oct. 2026 : Der +11,7 % sur 7 ans, Serre-Ponçon +9,2 % sur 9 ans.
  ✅ Mead (92 mois, 13 s) et Aral (91 mois, 61 s, une seule requête sans erreur) faits → **562 documents**.
  Quota Copernicus (compte « General ») : **30 000 PU/mois** ; consommé en novembre 2026 : 276 PU avant Mead,
  **933 PU** après Mead + Aral (≈ 660 PU pour les deux). Lire la colonne « Consumed since 01-… »,
  pas « Credits Usage » (31 derniers jours glissants).
  Résultats vs-normal (oct. 2026, 9 ans) : Mead +2,1 %, **Aral −17,7 %** ; drought-risk `mois=60, seuil=10` :
  Aral −15,4 %, Der −11,6 % en 5 ans. 21 tests OK.
Mois 4 :
- Étape 17a ✅ (2026-11-26) premier `dashboard.py` : liste déroulante des lacs (noms lus dans `lacs.py`)
  + courbe d'évolution (Q1, `/surface-area`, `st.line_chart` sur un DataFrame pandas avec dates converties).
  Message clair si l'API ne répond pas (`ConnectionError` → `st.error` + `st.stop()`), avertissement si 404.
  `streamlit` (1.67) et `pandas` ajoutés à requirements. Lancement : API dans un terminal
  (`uvicorn main:app --reload`), puis `streamlit run dashboard.py` → http://localhost:8501.
- Étape 17b ✅ Q2 (`/vs-normal` → `st.metric` : surface actuelle + écart en delta, vert/rouge ; légende avec
  nombre d'années) et Q5 (`/annual-cycle` → `st.bar_chart`, mois 1 à 12 en nombres pour garder l'ordre).
  Vérifié : Aral −17,7 % (9 ans), Der +11,7 % (7 ans), Annecy +1,6 % (9 ans).
- Étape 17c ✅ partie « Tous les lacs » : Q3 (curseurs baisse 5–80 %, 40 par défaut, et mois 12–108 par pas de 12
  → `/drought-risk` → `st.dataframe`, ou `st.success` si aucun lac) et Q4 (curseur 5–50 %, 25 par défaut →
  `/alerts` → `st.warning` + tableau). Identifiants remplacés par les noms via le dict `noms_par_id`.
  Vérifié : seuil 10/12 mois → Mead −11,4 %, Der −23,1 % ; seuil 10/60 mois → Der −11,6 %, Aral −15,4 % ;
  alertes 20 % → Der −22,2 %. Le tableau de bord couvre les questions 1 à 5.
  Remarque : les courbes montrent un vrai cycle pour le Der, mais beaucoup de creux aberrants pour Annecy
  (erreurs NDWI) → bonne base pour la question 8 (détection d'anomalies).
- Étape 18a ✅ (2026-11-27) question avancée **8 choisie** (détection d'anomalies, IsolationForest de scikit-learn 1.9).
  `anomalies_essai.py` : mesures fiables d'un lac (lues dans ES) → 2 indicateurs par mesure :
  écart à la moyenne du même mois (%) et variation vs mesure précédente (%) → `IsolationForest(contamination=0.05,
  random_state=0)`, entraîné lac par lac. Trouvé : Der 2025-08 (5 494 ha), 2017-08, 2021-02 ; Annecy 2022-06 (149 ha).
  Limite : la mesure qui **suit** un creux est aussi signalée (grosse variation au retour à la normale),
  ex. Annecy 2022-07 ; juin 2025 (897 ha) n'est pas signalé mais juillet 2025 l'est.
- Étape 18b ✅ (2026-12-14) : `GET /api/waterbodies/{waterbody_id}/anomalies` écrit dans `main.py`
  (même méthode que l'essai ; paramètres `sensibilite` = contamination (0.05, 400 si ≤ 0 ou > 0.5) et `visible_min` (0.5) ;
  404 si moins de 10 mesures ; renvoie nombre_mesures, nombre_anomalies, anomalies[date, surface, ecart_mois_pct, variation_pct]).
  Vérifié : mêmes résultats que l'essai ; sensibilite 0.15 → 16 anomalies pour le Der.
  + 5 tests (répond, trouve Der 2025-08, plus de sensibilité → plus d'anomalies, 404 lac inconnu, 400 sensibilité 0.9) → **26 tests OK**.
- Étape 18c ✅ (2026-12-14) section « Détection d'anomalies » dans `dashboard.py` (après le cycle annuel) :
  curseur 1–20 % (5 par défaut, divisé par 100 → `sensibilite`), `st.scatter_chart` avec 2 colonnes
  « Mesure normale » (bleu) / « Anomalie » (rouge, `None` ailleurs), tableau des anomalies, légende sur la limite.
  Vérifié avec AppTest : Aral 5, Annecy 5, Der 6 anomalies ; 16 à 15 %.
  Bug corrigé : `/anomalies` renvoyait la date complète (`…T00:00:00Z`) alors que `/surface-area` renvoie `AAAA-MM-JJ`
  → aucun point rouge ; corrigé avec `[:10]` + test `test_anomalies_dates_comme_la_serie` → **27 tests OK**.
  Attention : le 2026-12-14 le port 8000 était occupé par un autre projet (« AeroSafe ») → le tableau de bord
  affichait « Aucune donnée » ; arrêter l'autre serveur avant `uvicorn main:app --reload`.
  Suite : 18d (bonus) comparaison entre lacs, mise à jour de la présentation.
Rendu final (pas d'oral, à envoyer le 2026-12-15 au soir) : lien GitHub, vidéo (lancement, fonctionnement, résultats),
rapport d'expérience (difficultés, compréhension), wiki.
- Rendu 1 ✅ (2026-12-14) dépôt **public** https://github.com/florent29-max/waterscope (branche main, wiki activé).
  `.gitignore` : .env, venv/, logs/, __pycache__/, .pytest_cache/ ; `README.md` (présentation, installation, lancement,
  endpoints, tests). Connexion via `gh auth login`. Vérifié : `.env` absent du dépôt en ligne.
  Pour envoyer une modification : `git add -A && git commit -m "message" && git push`.
- Rendu 2 ✅ (2026-12-14) wiki https://github.com/florent29-max/waterscope/wiki : 10 pages + `_Sidebar.md`
  (Home, Architecture, Installation et lancement, Mesure de la surface, Elasticsearch et Kibana, API, Tableau de bord,
  Détection d'anomalies, Tests, Résultats et limites). Source locale : `~/waterscope-wiki` (le dépôt du wiki est
  `waterscope.wiki.git`, à part du code).
  Reste : rapport d'expérience (écrit par l'étudiant), vidéo (en dernier).
- Question avancée à choisir parmi : 6 volume via bathymétrie, 8 détection d'anomalies par ML
  (vs son propre historique ou vs les autres lacs), 9 corrélation précipitations (API météo) / surface.
- Améliorations possibles : champ `region` par lac, ingestion planifiée, contours exacts des lacs
