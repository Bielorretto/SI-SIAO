"""Parcours complet d'un écoutant 115 : appel → personne → demande → orientation → cycle."""
import os, re, tempfile
from datetime import timedelta

if os.environ.get("SISIAO_TEST") != "1":  # base temporaire, partagée entre fichiers de tests
    os.environ["SISIAO_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")
    os.environ["SISIAO_TEST"] = "1"

from fastapi.testclient import TestClient
from app import seed, horloge
from app.main import app
from app.db import SessionLocal
from app.models import Demande, Personne, GroupePlaces, Appel, Territoire
from app import referentiels as R

horloge.FICHIER = horloge.FICHIER.parent / "horloge_test.json"
horloge.regler_decalage(timedelta())
with SessionLocal() as _db:  # base partagée avec les autres fichiers de tests
    if not _db.query(Territoire).count():
        seed.remplir()
c = TestClient(app)


def ok(r, *textes):
    assert r.status_code == 200, (r.status_code, r.text[:2000])
    for t in textes:
        assert t in r.text, f"« {t} » absent de {r.url} : " + " | ".join(re.findall(r"fr-alert--\w+ fr-alert--sm fr-mb-2w\"><p>([^<]*)", r.text))
    return r


def test_parcours():
    c.post("/connexion", data={"uid": 1})
    ok(c.get("/"), "Messages à l'attention des utilisateurs", "En Attente de Traitement", "Pourvues")
    # Appel → recherche personne
    r = c.post("/appel/debut")
    ok(r, "Rechercher une personne", "Appel :")
    ok(c.get("/personnes", params={"nom": "test", "rechercher": 1}), "Romain", "Anna")
    ok(c.get("/personnes", params={"nom": "tst", "phonetique": 1, "rechercher": 1}), "Romain")
    # Création d'une personne inconnue
    r = c.post("/personnes/creer", data={"nom": "Nouveau", "prenom": "jean", "genre": "Homme",
                                         "date_naissance": "1980-05-05", "tel_nr": "1"})
    ok(r, "NOUVEAU", "Ménage - ID")
    mid = int(re.search(r"Ménage - ID (\d+)", r.text).group(1))
    # Demande 115
    r = c.post(f"/menages/{mid}/demande-115")
    ok(r, "Formulaire de demande", "Liste des groupes de places disponibles")
    did = int(re.search(r"Demande N° (\d+)", r.text).group(1))
    # champs obligatoires
    r = c.post(f"/demandes/{did}/enregistrer", data={"source": "Usager"})
    ok(r, "obligatoires")
    # orientation
    with SessionLocal() as db:
        g = db.query(GroupePlaces).filter_by(nom="Tilleuls - Chambres hommes").one()
        libres_avant = g.places_libres
        pid = db.query(Personne).filter_by(menage_id=mid).one().id
    j = c.get("/orientation/groupes", params={"type_structure": "115", "libres": "Oui"}).json()
    assert any(x["id"] == g.id for x in j["resultats"])
    r = c.post(f"/demandes/{did}/enregistrer", data={
        "source": "Usager", "adresse": "Gare de l'Est", "ville": "Paris", "code_postal": "75010",
        "reponse_identique": "Oui", "action": "orientation", f"o_groupe_{pid}": g.id,
        f"o_entree_{pid}": horloge.jour_cycle().isoformat(), f"o_nuits_{pid}": "2", f"o_auto_{pid}": "1"})
    ok(r, "La demande a été enregistrée", "Enregistrer et raccrocher")
    with SessionLocal() as db:
        d = db.get(Demande, did)
        assert d.statut == R.POURVUE and d.appel.fin is not None
        assert db.get(GroupePlaces, g.id).places_libres == libres_avant - 1
    # Qualification obligatoire de l'appel
    r = c.post("/appel/qualifier", data={"type_appel": "Appel entrant", "type_contact": "Particulier",
                                         "motifs": ["Demande d'hébergement"], "retour": f"/demandes/{did}"})
    ok(r, "Appel qualifié")
    # Tableau de bord : la demande apparaît dans « Pourvues »
    ok(c.get("/"), str(did))
    # Écoutant : pas de Supprimer actif ; coordinateur : Modifier la demande
    c.post("/profil", data={"profil": "COORDINATEUR"})
    ok(c.get(f"/demandes/{did}"), "Modifier la demande")
    # Cycle : J+1 → toujours pourvue ; J+2 fin → renouvellement automatique ; J+4 → clôture
    for _ in range(2):
        c.post("/administration/cycle", data={"action": "avancer"})
    with SessionLocal() as db:
        d = db.get(Demande, did)
        assert d.statut == R.RENOUVELLEMENT, d.statut
    for _ in range(2):
        c.post("/administration/cycle", data={"action": "avancer"})
    with SessionLocal() as db:
        d = db.get(Demande, did)
        assert d.statut == R.CLOTUREE and d.pourvue, d.statut
    # Demande en attente de la famille TEST → clôturée au premier cycle
    with SessionLocal() as db:
        att = db.query(Demande).filter(Demande.statut == R.CLOTUREE, Demande.pourvue.is_(False)).count()
        assert att >= 2
    # Suppression (coordinateur, demande clôturée)
    r = c.post(f"/demandes/{did}/supprimer")
    ok(r, "supprimée définitivement")
    # Pages diverses
    ok(c.get("/structures"), "CHU Les Tilleuls")
    ok(c.get("/structures/1?onglet=groupes"), "Places libres")
    ok(c.get("/indicateurs"), "Appels")
    assert c.get("/extraction/demandes-115").status_code == 200
    ok(c.get(f"/menages/{mid}?onglet=suivi"), "Consultation")
    horloge.regler_decalage(timedelta())


def test_reponse_negative_et_fin_peca():
    c.post("/connexion", data={"uid": 1})
    horloge.regler_decalage(timedelta())
    with SessionLocal() as db:
        p = db.query(Personne).filter_by(nom="FICTIF").one()
        mid, pid = p.menage_id, p.id
    c.post("/appel/debut")
    r = c.post(f"/menages/{mid}/demande-115")
    did = int(re.search(r"Demande N° (\d+)", r.text).group(1))
    base = {"source": "Tiers", "adresse": "Place X", "ville": "Paris", "code_postal": "75001"}
    r = c.post(f"/demandes/{did}/enregistrer", data={**base, "action": "reponse_negative",
               f"r_porteur_{pid}": "115", f"r_motif_{pid}": "M03"})
    ok(r)
    with SessionLocal() as db:
        assert db.get(Demande, did).statut == R.NON_POURVUE
    c.post("/appel/qualifier", data={"type_appel": "Appel entrant", "type_contact": "Particulier",
                                     "motifs": ["Demande d'hébergement"]})
    # nouvelle orientation dans le même cycle, puis Fin PECA impossible (pas de nuit passée)
    with SessionLocal() as db:
        g = db.query(GroupePlaces).filter_by(nom="Halte - Mise à l'abri").one()
    r = c.post(f"/demandes/{did}/enregistrer", data={"action": "orientation", f"o_groupe_{pid}": g.id,
               f"o_entree_{pid}": horloge.jour_cycle().isoformat(), f"o_nuits_{pid}": "5"})
    ok(r, "La demande a été enregistrée")
    r = c.post(f"/demandes/{did}/enregistrer", data={"action": "fin_peca",
               f"f_date_{pid}": horloge.aujourdhui().isoformat(), f"f_motif_{pid}": "M50"})
    ok(r, "après au moins une nuitée")
    assert c.post("/administration/cycle", data={"action": "avancer"}).status_code == 403  # écoutant
    c.post("/profil", data={"profil": "COORDINATEUR"})
    c.post("/administration/cycle", data={"action": "avancer"})
    c.post("/profil", data={"profil": "ECOUTANT"})
    r = c.post(f"/demandes/{did}/enregistrer", data={"action": "fin_peca",
               f"f_date_{pid}": horloge.aujourdhui().isoformat(), f"f_motif_{pid}": "M50"})
    ok(r, "La demande a été enregistrée")
    with SessionLocal() as db:
        d = db.get(Demande, did)
        assert d.statut == R.FIN_PECA and d.cloturee
    horloge.regler_decalage(timedelta())


def test_gestionnaire_structure():
    c.post("/connexion", data={"uid": 2})
    ok(c.get("/"), "Groupes de places en attente de validation")
    assert c.post("/appel/debut").status_code == 403
