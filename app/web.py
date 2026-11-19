"""Outils communs aux routes : utilisateur connecté, rendu des gabarits, messages flash."""

from datetime import date, datetime
from pathlib import Path

from fastapi import Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from . import referentiels as R
from . import services as S
from .db import get_db
from .horloge import decalage, maintenant
from .models import Utilisateur

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")


def _fdate(v, fmt="%d/%m/%Y"):
    if not v:
        return ""
    return v.strftime(fmt)


templates.env.filters["d"] = _fdate
templates.env.filters["dt"] = lambda v: _fdate(v, "%d/%m/%Y %H:%M")
templates.env.filters["iso"] = lambda v: v.isoformat() if v else ""
templates.env.globals["R"] = R


class NonConnecte(Exception):
    pass


def utilisateur(request: Request, db: Session = Depends(get_db)) -> Utilisateur:
    uid = request.session.get("uid")
    user = db.get(Utilisateur, uid) if uid else None
    if user is None:
        raise NonConnecte()
    profil = request.session.get("profil")
    if profil not in user.profils:
        profil = user.profils[0]
        request.session["profil"] = profil
    user.profil = profil  # profil actif (attribut non persisté)
    S.appliquer_cycles(db, user.territoire)
    return user


def exiger(user: Utilisateur, *profils: str):
    if user.profil not in profils:
        raise HTTPException(403, "Cette action n'est pas autorisée pour votre profil.")


def flash(request: Request, texte: str, niveau: str = "success"):
    request.session.setdefault("flash", []).append({"texte": texte, "niveau": niveau})


def rendre(request: Request, gabarit: str, db: Session, user: Utilisateur | None, **ctx):
    if user is not None:
        ctx.setdefault("appel", S.appel_en_cours(db, user.id))
        ctx.setdefault("appel_a_qualifier", S.appel_a_qualifier(db, user.id))
        ctx["peut_appeler"] = user.profil in R.PROFILS_APPEL
        ctx["borne_cycle"] = S.borne_cycle(user.territoire)
    ctx.update(request=request, user=user, maintenant=maintenant(),
               horloge_decalee=bool(decalage()), flashes=request.session.pop("flash", []))
    return templates.TemplateResponse(request, gabarit, ctx)


def rediriger(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


def date_form(v: str | None) -> date | None:
    if not v:
        return None
    try:
        return date.fromisoformat(v)
    except ValueError:
        try:
            return datetime.strptime(v, "%d/%m/%Y").date()
        except ValueError:
            return None
