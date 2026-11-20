"""Outils communs aux routes : utilisateur connecté, rendu des gabarits, messages flash."""

from datetime import date, datetime
from pathlib import Path

from fastapi import Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from . import miki as M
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


def _duree(td) -> str:
    """« 25 min », « 3 h 05 », « 2 j 4 h » (attente dans la file MIKI)."""
    m = max(int(td.total_seconds() // 60), 0)
    if m < 60:
        return f"{m} min"
    h = m // 60
    return f"{h} h {m % 60:02d}" if h < 24 else f"{h // 24} j {h % 24} h"


def _tel(t: str) -> str:
    return " ".join(t[i:i + 2] for i in range(0, len(t), 2)) if t and len(t) == 10 else (t or "")


def _date_texte(v: str) -> str:
    try:
        return date.fromisoformat(v).strftime("%d/%m/%Y") if v else ""
    except (TypeError, ValueError):
        return v


templates.env.filters["duree"] = _duree
templates.env.filters["tel"] = _tel
templates.env.filters["isodate"] = _date_texte


class NonConnecte(Exception):
    pass


class MikiDesactive(Exception):
    """Page MIKI demandée alors que le mode est désactivé (retour à l'accueil)."""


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
        ctx["miki_actif"] = M.actif(db, user.territoire_id)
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
