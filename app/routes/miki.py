"""Mode MIKI (propre à la copie) : pré-dossier de l'assistant vocal et actions de l'écoutant."""

import os
import secrets

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import miki as M
from .. import referentiels as R
from ..db import get_db
from ..models import DossierMiki, Territoire
from ..services import ErreurMetier
from ..web import MikiDesactive, exiger, flash, rediriger, rendre, utilisateur

router = APIRouter()


def _dossier(db: Session, did: int, user) -> DossierMiki:
    exiger(user, *R.PROFILS_APPEL)
    if not M.actif(db, user.territoire_id):
        raise MikiDesactive()
    d = db.get(DossierMiki, did)
    if d is None or d.territoire_id != user.territoire_id:
        raise HTTPException(404, "Pré-dossier MIKI introuvable")
    return d


def _executer(request: Request, db: Session, d: DossierMiki, action, succes: str, retour: str):
    try:
        action()
    except ErreurMetier as e:
        db.rollback()
        flash(request, str(e), "error")
        return rediriger(f"/miki/{d.id}")
    db.commit()
    flash(request, succes)
    return rediriger(retour)


@router.post("/administration/miki")
def interrupteur(request: Request, actif: str = Form("1"), retour: str = Form("/"),
                 db: Session = Depends(get_db), user=Depends(utilisateur)):
    """Interrupteur de démonstration « avant / après » (en-tête), pour tout le territoire."""
    exiger(user, *R.PROFILS_APPEL)
    valeur = actif == "1"
    M.activer(db, user.territoire_id, valeur)
    db.commit()
    flash(request, "Mode MIKI activé : file d'attente et pré-dossiers de l'assistant vocal." if valeur else
          "Mode MIKI désactivé : le SI SIAO fonctionne comme aujourd'hui, sans assistant vocal. "
          "Rien n'est supprimé.", "info")
    if not retour.startswith("/") or retour.startswith("//") or (not valeur and retour.startswith("/miki")):
        retour = "/"
    return rediriger(retour)


@router.get("/miki/{did}")
def voir(request: Request, did: int, db: Session = Depends(get_db), user=Depends(utilisateur)):
    d = _dossier(db, did, user)
    M.synchroniser(db, user.territoire_id)
    return rendre(request, "miki_dossier.html", db, user, d=d, proches=M.fiches_proches(db, d),
                  onglet_nav="accueil")


@router.post("/miki/{did}/prendre")
def prendre(request: Request, did: int, db: Session = Depends(get_db), user=Depends(utilisateur)):
    d = _dossier(db, did, user)
    return _executer(request, db, d, lambda: M.prendre(d, user),
                     "Dossier pris en charge : vous pouvez rappeler la personne.", f"/miki/{did}")


@router.post("/miki/{did}/liberer")
def liberer(request: Request, did: int, db: Session = Depends(get_db), user=Depends(utilisateur)):
    d = _dossier(db, did, user)
    return _executer(request, db, d, lambda: M.liberer(d, user), "Dossier remis dans la file.", "/")


@router.post("/miki/{did}/injoignable")
def injoignable(request: Request, did: int, db: Session = Depends(get_db), user=Depends(utilisateur)):
    d = _dossier(db, did, user)
    return _executer(request, db, d, lambda: M.injoignable(d, user),
                     f"Injoignable noté. {d.numero} reste dans la file avec son ancienneté.", "/")


@router.post("/miki/{did}/clore")
def clore(request: Request, did: int, motif: str = Form(""), commentaire: str = Form(""),
          db: Session = Depends(get_db), user=Depends(utilisateur)):
    d = _dossier(db, did, user)
    return _executer(request, db, d, lambda: M.clore(d, user, motif, commentaire),
                     f"Pré-dossier {d.numero} clos.", "/")


@router.post("/miki/{did}/priorite")
def priorite(request: Request, did: int, choix: str = Form(""), motif: str = Form(""),
             db: Session = Depends(get_db), user=Depends(utilisateur)):
    exiger(user, *R.PROFILS_ADMIN)
    d = _dossier(db, did, user)
    return _executer(request, db, d, lambda: M.corriger_priorite(d, user, choix, motif),
                     "Classement mis à jour.", f"/miki/{did}")


@router.post("/miki/{did}/transmettre")
def transmettre(request: Request, did: int, menage: str = Form(""), db: Session = Depends(get_db),
                user=Depends(utilisateur)):
    d = _dossier(db, did, user)
    try:
        dem = M.transmettre(db, d, user, menage)
    except ErreurMetier as e:
        db.rollback()
        flash(request, str(e), "error")
        return rediriger(f"/miki/{did}")
    db.commit()
    flash(request, "Appel sortant ouvert. Fiche et demande 115 pré-remplies à partir du pré-dossier "
                   "MIKI : vérifiez, choisissez la réponse, puis « Enregistrer la demande ».")
    return rediriger(f"/demandes/{dem.id}")


# ---------------------------------------------------------------- API de l'assistant vocal (miki/cascade/sisiao.py)

async def _requete_miki(request: Request, db: Session) -> tuple[dict, int]:
    """Jeton MIKI_JETON s'il est défini, sinon seulement depuis ce poste. Corps JSON obligatoire
    (un formulaire d'une autre page du navigateur ne peut pas en envoyer sans autorisation)."""
    jeton = os.environ.get("MIKI_JETON", "")
    if jeton:
        if not secrets.compare_digest(request.headers.get("x-miki-jeton", ""), jeton):
            raise HTTPException(403, "Jeton MIKI invalide")
    elif request.client is None or request.client.host not in ("127.0.0.1", "::1", "testclient"):
        raise HTTPException(403, "Sans MIKI_JETON, seul ce poste peut envoyer des appels")
    if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
        raise HTTPException(415, "JSON attendu")
    try:
        corps = await request.json()
    except ValueError:
        raise HTTPException(400, "JSON invalide")
    if not isinstance(corps, dict):
        raise HTTPException(400, "Objet JSON attendu")
    # shortcut: un seul territoire dans la copie de test ; passer le code territoire dans la requête s'il y en a plusieurs.
    t = db.scalar(select(Territoire).order_by(Territoire.id))
    if t is None:
        raise HTTPException(503, "Aucun territoire : lancer python -m app.seed")
    return corps, t.id


@router.post("/api/miki/appels")
async def api_appel(request: Request, db: Session = Depends(get_db)):
    corps, tid = await _requete_miki(request, db)
    duree = corps.get("duree_secondes")
    minutes = max(1, round(duree / 60)) if isinstance(duree, (int, float)) and 0 < duree < 86400 else 4
    try:
        d = M.enregistrer_appel(db, tid, M.nettoyer_appel(corps), duree_minutes=minutes)
    except ErreurMetier as e:
        db.rollback()
        return JSONResponse({"erreur": str(e)}, status_code=409)
    n = M.places_compatibles(db, tid, len(d.membres), any(p.get("pmr") for p in d.membres), d.animal == "Oui")
    db.commit()
    return {"numero": d.numero, "profil": d.composition, "places": n}


@router.post("/api/miki/places")
async def api_places(request: Request, db: Session = Depends(get_db)):
    corps, tid = await _requete_miki(request, db)
    if not M.actif(db, tid):
        return JSONResponse({"erreur": "Le mode MIKI est désactivé."}, status_code=409)
    return M.places_pour_profil(db, tid, corps)
