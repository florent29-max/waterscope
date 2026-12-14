from elasticsearch import Elasticsearch

# Connexion a Elasticsearch
es = Elasticsearch("http://localhost:9200")

# Verifier que le serveur va bien
sante = es.cluster.health()
print("Etat du serveur :", sante["status"])

# CREATE : ajouter un document de test
document = {
    "waterbody_id": "test_001",
    "name": "Lac de test",
    "timestamp": "2024-01-01",
    "surface_area_hectares": 1000.0,
    "water_fraction": 0.5,
    "valid_pixel_ratio": 0.9,
}
es.index(index="waterbody_stats", id="test_001_2024-01", document=document)
print("1. Document ajoute")

# READ : relire le document
resultat = es.get(index="waterbody_stats", id="test_001_2024-01")
print("2. Document lu :", resultat["_source"]["surface_area_hectares"], "ha")

# UPDATE : modifier la surface
es.update(index="waterbody_stats", id="test_001_2024-01", doc={"surface_area_hectares": 2000.0})
resultat = es.get(index="waterbody_stats", id="test_001_2024-01")
print("3. Document modifie :", resultat["_source"]["surface_area_hectares"], "ha")

# DELETE : supprimer le document de test
es.delete(index="waterbody_stats", id="test_001_2024-01")
print("4. Document supprime")
