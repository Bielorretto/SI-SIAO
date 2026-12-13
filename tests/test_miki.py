"""Mode MIKI : file d'attente, verrou, injoignable, correction du classement, réitération,
création pré-remplie de la fiche et de la demande 115 (option B), retour dans la file."""
import html, os, re, tempfile
from datetime import timedelta

if os.environ.get("SISIAO_TEST") != "1":  # base temporaire, partagée entre fichiers de tests
    os.environ["SISIAO_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")
    os.environ["SISIAO_TEST"] = "1"

from fastapi.testclient import TestClient
from app import horloge, seed
from app import miki as M
from app import referentiels as R
from app.main import app
from app.db import SessionLocal
from app.models import Appel, Demande, DossierMiki, Personne, Territoire, Utilisateur

horloge.FICHIER = horloge.FICHIER.parent / "horloge_test.json"
horloge.regler_decalage(timedelta())
with SessionLocal() as _db:  # base partagée avec les autres fichiers de tests
    if not _db.query(Territoire).count():
        seed.remplir()
c = TestClient(app)


def _id(nom, prenom):
    with SessionLocal() as db:
        return next(d.id for d in db.query(DossierMiki).all()
                    if d.principal.get("nom") == nom and d.principal.get("prenom") == prenom)


def _file(r):
    assert r.status_code == 200, r.text[:500]
    return r.text[r.text.index("File d'attente MIKI"):r.text.index("Demandes du cycle en cours")]


def _alertes(r):
    return html.unescape(" | ".join(re.findall(r"fr-alert--\w+ fr-alert--sm fr-mb-2w\"><p>([^<]*)", r.text)))


def test_file_ordre_et_droits():
    c.post("/connexion", data={"uid": 1})
    c.post("/profil", data={"profil": "ECOUTANT"})
    sec = _file(c.get("/"))
    # urgence vitale, puis prioritaires par ancienneté, puis le reste par ancienneté
    ordre = ["MODELE Inès", "DEMO Sarah", "EXEMPLE Fatou", "SPECIMEN Marc", "PROTO Ahmed",
             "FICTIF Jean", "EXEMPLE Paul"]
    pos = [sec.index(n) for n in ordre]
    assert pos == sorted(pos), list(zip(ordre, pos))
    assert sec.index("Par ancienneté") < sec.index("FICTIF Jean")
    for t in ("Urgence vitale", "Grossesse", "Enfant mineur (2 ans)", "Handicap (fauteuil roulant)",
              "Autre : Sortie d", "Dari · pas de français · interprète", "Injoignable ×1"):
        assert t in sec, t
    assert "0600000102" not in sec and "06 00 00 01 02" not in sec  # numéro : pré-dossier seulement
    # filtre par langue
    sec = _file(c.get("/", params={"langue": "Arabe"}))
    assert "SPECIMEN Marc" in sec and "DEMO Sarah" not in sec
    # gestionnaire de structure : ni file ni accès ; MIKI absent de la page de connexion
    g = TestClient(app)
    g.post("/connexion", data={"uid": 2})
    assert "File d'attente MIKI" not in g.get("/").text
    assert g.get(f"/miki/{_id('DEMO', 'Sarah')}").status_code == 403
    assert "(assistant vocal)" not in c.get("/connexion").text
    # les appels reçus par MIKI sont tracés et qualifiés
    with SessionLocal() as db:
        d = db.get(DossierMiki, _id("MODELE", "Inès"))
        a = db.get(Appel, d.appels_ids[-1])
        assert a.qualifie and a.type_appel == "Appel entrant" and a.utilisateur.nom_complet == "MIKI (assistant vocal)"


def test_verrou_injoignable_cloture():
    c.post("/connexion", data={"uid": 1})
    did = _id("FICTIF", "Jean")
    r = c.get(f"/miki/{did}")
    assert "06 00 00 01 06" in r.text and "Prendre en charge et rappeler" in r.text
    assert "Prenez d'abord" in _alertes(c.post(f"/miki/{did}/injoignable"))
    r = c.post(f"/miki/{did}/prendre")
    assert "Rappel en cours par vous" in r.text
    with SessionLocal() as db:
        u = Utilisateur(prenom="Lou", nom="Autre", territoire_id=1, profils=[R.ECOUTANT])
        db.add(u)
        db.commit()
        autre_id = u.id
    autre = TestClient(app)
    autre.post("/connexion", data={"uid": autre_id})
    assert "déjà pris en charge par Camille Martin" in _alertes(autre.post(f"/miki/{did}/prendre"))
    assert "Rappel en cours — Camille Martin" in _file(autre.get("/"))
    # injoignable : reste dans la file, ancienneté conservée, verrou levé
    with SessionLocal() as db:
        avant = db.get(DossierMiki, did).premier_appel
    c.post(f"/miki/{did}/injoignable")
    with SessionLocal() as db:
        d = db.get(DossierMiki, did)
        assert (d.essais, d.statut, d.premier_appel, d.pris_par_id) == (2, R.MIKI_A_RAPPELER, avant, None)
    # verrou expiré au bout de 30 min : un autre écoutant peut prendre le dossier
    c.post(f"/miki/{did}/prendre")
    with SessionLocal() as db:
        db.get(DossierMiki, did).pris_le -= timedelta(minutes=31)
        db.commit()
    assert "Rappel en cours par vous" in autre.post(f"/miki/{did}/prendre").text
    # clôture : motif obligatoire, le dossier sort de la file
    assert "obligatoire" in _alertes(autre.post(f"/miki/{did}/clore", data={"motif": ""}))
    autre.post(f"/miki/{did}/clore", data={"motif": "Plus de besoin d'hébergement"})
    with SessionLocal() as db:
        assert db.get(DossierMiki, did).statut == R.MIKI_CLOS
    assert "FICTIF Jean" not in _file(c.get("/"))


def test_correction_du_classement():
    c.post("/connexion", data={"uid": 1})
    did = _id("PROTO", "Ahmed")
    c.post("/profil", data={"profil": "ECOUTANT"})
    assert c.post(f"/miki/{did}/priorite", data={"choix": "standard", "motif": "x"}).status_code == 403
    c.post("/profil", data={"profil": "COORDINATEUR"})
    assert "motif" in _alertes(c.post(f"/miki/{did}/priorite", data={"choix": "standard"}))
    c.post(f"/miki/{did}/priorite", data={"choix": "standard", "motif": "Pris en charge par l'hôpital"})
    sec = _file(c.get("/"))
    assert sec.index("Par ancienneté") < sec.index("PROTO Ahmed")
    c.post(f"/miki/{did}/priorite", data={"choix": ""})
    sec = _file(c.get("/"))
    assert sec.index("PROTO Ahmed") < sec.index("Par ancienneté")
    with SessionLocal() as db:
        assert "Retiré des prioritaires" in str(db.get(DossierMiki, did).historique)
    c.post("/profil", data={"profil": "ECOUTANT"})


def test_reiteration_garde_l_anciennete():
    did = _id("SPECIMEN", "Marc")
    with SessionLocal() as db:
        d0 = db.get(DossierMiki, did)
        nb, premier, t = d0.nb_appels, d0.premier_appel, d0.territoire_id
        d = M.enregistrer_appel(db, t, {"telephone": "+33 6 00 00 01 03",
                                        "resume": "Rappelle : toujours à la rue."})
        db.commit()
        assert (d.id, d.nb_appels, d.premier_appel) == (did, nb + 1, premier)
        assert d.resume == "Rappelle : toujours à la rue." and d.personnes  # complété, rien d'effacé
        n = M.enregistrer_appel(db, t, {"telephone": "0600009999",
                                        "personnes": [{"nom": "NOUVEAU", "prenom": "Test"}]})
        db.commit()
        assert n.id != did and n.nb_appels == 1


def test_joint_cree_fiche_et_demande_preremplies():
    c.post("/connexion", data={"uid": 1})
    c.post("/profil", data={"profil": "ECOUTANT"})
    did = _id("DEMO", "Sarah")
    assert "Prenez d'abord" in _alertes(c.post(f"/miki/{did}/transmettre", data={"menage": "nouveau"}))
    c.post(f"/miki/{did}/prendre")
    r = c.post(f"/miki/{did}/transmettre", data={"menage": "nouveau"})
    assert r.status_code == 200 and "Formulaire de demande" in r.text and "M-" in r.text, _alertes(r)
    assert "À vérifier avec la personne" in r.text
    dem_id = int(re.search(r"Demande N° (\d+)", r.text).group(1))
    with SessionLocal() as db:
        dem = db.get(Demande, dem_id)
        assert not dem.enregistree and dem.priorite == "2" and dem.source == "Usager"
        assert (dem.adresse, dem.ville, dem.code_postal) == ("Gare du Nord", "Paris", "75010")
        assert len(dem.lignes) == 2 and dem.typologie_sous_ensemble == "Femme seule avec enfant(s)"
        sarah = dem.demandeur_principal
        assert sarah.prenom == "Sarah" and sarah.enceinte and sarah.date_terme and sarah.telephone == "0600000102"
        noe = next(l.personne for l in dem.lignes if l.personne.prenom == "Noé")
        assert noe.situation_familiale == "Enfant mineur en famille"
        assert dem.appel.type_appel == "Appel sortant" and dem.appel.fin is None
        assert "Langue : Français" in dem.commentaire and len(dem.commentaire) <= 250
        assert any(n.profil == "Assistant vocal MIKI" and "Transcription" in n.texte for n in dem.menage.notes)
        d = db.get(DossierMiki, did)
        assert d.demande_id == dem_id and d.statut == R.MIKI_A_RAPPELER
        assert all(db.get(Appel, a).menage_id == dem.menage_id for a in d.appels_ids)
    assert "Saisie en cours — Camille Martin" in _file(c.get("/"))
    # « Enregistrer la demande » : le dossier est transmis et sort de la file
    r = c.post(f"/demandes/{dem_id}/enregistrer", data={
        "source": "Usager", "adresse": "Gare du Nord", "ville": "Paris", "code_postal": "75010",
        "reponse_identique": "Oui", "action": "en_attente"})
    assert "La demande a été enregistrée" in r.text
    assert 'value="Appel sortant" required checked' in r.text  # qualification pré-remplie
    with SessionLocal() as db:
        assert db.get(DossierMiki, did).statut == R.MIKI_TRANSMIS
    assert "DEMO Sarah" not in _file(c.get("/"))
    r = c.post("/appel/qualifier", data={"type_appel": "Appel sortant", "type_contact": "Particulier",
                                         "motifs": ["Demande d'hébergement"]})
    assert "Appel qualifié" in r.text


def test_lien_fiche_existante_et_abandon():
    c.post("/connexion", data={"uid": 1})
    did = _id("EXEMPLE", "Paul")
    with SessionLocal() as db:
        paul = db.query(Personne).filter_by(nom="EXEMPLE", prenom="Paul").one()
        mid = paul.menage_id
    r = c.get(f"/miki/{did}")
    assert "même nom et même date de naissance" in r.text and str(mid) in r.text
    c.post(f"/miki/{did}/prendre")
    assert "Choisissez" in _alertes(c.post(f"/miki/{did}/transmettre"))  # choix obligatoire
    r = c.post(f"/miki/{did}/transmettre", data={"menage": str(mid)})
    dem_id = int(re.search(r"Demande N° (\d+)", r.text).group(1))
    with SessionLocal() as db:
        assert db.get(Demande, dem_id).menage_id == mid
        assert db.query(Personne).filter_by(nom="EXEMPLE", prenom="Paul").count() == 1  # pas de doublon
        assert db.query(Personne).filter_by(nom="EXEMPLE", prenom="Paul").one().telephone == "0600000107"
        # demande abandonnée sans être enregistrée (supprimée à la fin du cycle)
        db.delete(db.get(Demande, dem_id))
        db.commit()
    c.post("/appel/qualifier", data={"type_appel": "Appel sortant", "type_contact": "Particulier",
                                     "motifs": ["Appel raccroché"]})
    sec = _file(c.get("/"))
    assert "EXEMPLE Paul" in sec
    with SessionLocal() as db:
        d = db.get(DossierMiki, did)
        assert d.demande_id is None and d.pris_par_id is None and d.menage_id == mid
        assert "abandonnée" in str(d.historique)
    assert "fiche déjà créée depuis ce pré-dossier" in c.get(f"/miki/{did}").text


def test_interrupteur_avant_apres():
    c.post("/connexion", data={"uid": 1})
    c.post("/profil", data={"profil": "ECOUTANT"})
    dem_id = next(d.demande_id for d in SessionLocal().query(DossierMiki).all()
                  if d.principal.get("prenom") == "Sarah")
    did = _id("SPECIMEN", "Marc")
    avant = c.get("/indicateurs").text
    # « avant » : désactivé, la copie redevient le SI SIAO d'aujourd'hui
    r = c.post("/administration/miki", data={"actif": "0", "retour": f"/miki/{did}"})
    assert r.url.path == "/" and "Mode MIKI désactivé" in _alertes(r)
    assert 'role="switch" aria-checked="false"' in r.text
    assert "File d'attente MIKI" not in r.text and "MIKI (assistant vocal)" not in r.text
    r = c.get(f"/miki/{did}")
    assert r.url.path == "/" and "désactivé" in _alertes(r)
    assert "pré-dossier" not in c.get(f"/demandes/{dem_id}").text  # pas de bandeau MIKI
    with SessionLocal() as db:
        try:
            M.enregistrer_appel(db, 1, {"telephone": "0600008888"})
            assert False, "MIKI ne doit pas décrocher quand le mode est désactivé"
        except M.ErreurMetier:
            db.rollback()
    nb = lambda html: int(re.search(r"<b>(\d+)</b>\s*<span>Appels", html).group(1))
    assert nb(c.get("/indicateurs").text) < nb(avant)  # appels de MIKI non comptés
    # le gestionnaire de structure ne peut pas basculer
    g = TestClient(app)
    g.post("/connexion", data={"uid": 2})
    assert g.post("/administration/miki", data={"actif": "1"}).status_code == 403
    # « après » : réactivé, tout réapparaît tel quel (rien n'a été supprimé)
    r = c.post("/administration/miki", data={"actif": "1", "retour": "/"})
    assert 'aria-checked="true"' in r.text and "SPECIMEN Marc" in _file(r)
    assert "pré-dossier" in c.get(f"/demandes/{dem_id}").text


def test_api_assistant_vocal():
    """Ce qu'envoie miki/cascade/sisiao.py : pré-dossier en fin d'appel, places pendant l'appel."""
    api = TestClient(app)
    appel = {"telephone": "+33 6 00 00 77 77", "source": "Usager", "duree_secondes": 185,
             "personnes": [{"nom": "TESTAPI", "prenom": "Lina", "sexe": "Femme", "annee_naissance": "1990",
                            "enceinte": True}, {"annee_naissance": "2022"}, "pas un objet"],
             "a_verifier": ["nom"], "langue": "Français", "niveau_francais": "Courant", "interprete": None,
             "animal": "Non", "animaux": {}, "urgence_vitale": False, "resume": "Résumé de test.",
             "transcription": "IA : Bonjour\nAppelant : Bonjour", "ville": "Saint-Denis", "code_postal": "93200999"}
    r = api.post("/api/miki/appels", json=appel)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["numero"].startswith("M-") and j["profil"] == "1 adulte + 1 enfant" and isinstance(j["places"], int)
    with SessionLocal() as db:
        d = db.query(DossierMiki).filter_by(telephone="0600007777").one()
        assert d.principal["prenom"] == "Lina" and len(d.personnes) == 2 and d.code_postal == "93200"
        assert d.prioritaire and db.get(Appel, d.appels_ids[-1]).fin - db.get(Appel, d.appels_ids[-1]).debut == timedelta(minutes=3)
    # même numéro : le dossier est complété, pas dupliqué
    assert api.post("/api/miki/appels", json=appel).json()["numero"] == j["numero"]
    # places pendant l'appel
    r = api.post("/api/miki/places", json={"adultes": 1, "ages_enfants": [3], "enfants": 1, "pmr": False})
    assert r.status_code == 200 and r.json()["profil"] == "1 adulte + 1 enfant", r.text
    assert isinstance(r.json()["disponible"], bool)
    # refus : pas du JSON, mauvais jeton
    assert api.post("/api/miki/appels", data={"telephone": "1"}).status_code == 415
    os.environ["MIKI_JETON"] = "secret"
    try:
        assert api.post("/api/miki/places", json={"adultes": 1}).status_code == 403
        assert api.post("/api/miki/places", json={"adultes": 1}, headers={"X-Miki-Jeton": "secret"}).status_code == 200
    finally:
        del os.environ["MIKI_JETON"]
