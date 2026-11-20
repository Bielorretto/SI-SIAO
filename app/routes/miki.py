"""Mode MIKI (propre à la copie) : pré-dossier de l'assistant vocal et actions de l'écoutant."""

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from sqlalchemy.orm import Session

from .. import miki as M
from .. import referentiels as R
from ..db import get_db
from ..models import DossierMiki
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
