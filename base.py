# Connexion a Elasticsearch et operations de base sur l'index waterbody_stats
import os
from elasticsearch import Elasticsearch

INDEX = "waterbody_stats"
# "localhost" sur le PC, "elasticsearch" dans le conteneur Docker
es = Elasticsearch(f"http://{os.getenv('ES_HOST', 'localhost')}:9200")


def verifier_sante():
    """Etat du serveur : green, yellow ou red."""
    return es.cluster.health()["status"]


def creer_index():
    """Cree l'index avec le type de chaque champ, s'il n'existe pas encore."""
    if es.indices.exists(index=INDEX):
        return
    champs = {
        "waterbody_id": {"type": "keyword"},
        "name": {"type": "text"},
        "timestamp": {"type": "date"},
        "surface_area_hectares": {"type": "float"},
        "water_fraction": {"type": "float"},
        "valid_pixel_ratio": {"type": "float"},
        "geometry": {"type": "geo_shape"},
    }
    es.indices.create(index=INDEX, settings={"number_of_replicas": 0}, mappings={"properties": champs})


def enregistrer_mesure(identifiant, mesure):
    """Ajoute une mesure, ou la remplace si l'identifiant existe deja."""
    es.index(index=INDEX, id=identifiant, document=mesure)


def lire_mesure(identifiant):
    return es.get(index=INDEX, id=identifiant)["_source"]


def modifier_mesure(identifiant, changements):
    es.update(index=INDEX, id=identifiant, doc=changements)


def supprimer_mesure(identifiant):
    es.delete(index=INDEX, id=identifiant)


# python base.py : verifie le serveur et cree l'index
if __name__ == "__main__":
    creer_index()
    print("Elasticsearch :", verifier_sante())
