"""Copie de test du SI SIAO — module 115.

Lancer :  ./lancer.sh   puis ouvrir http://localhost:8000
"""

import os
import secrets
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from .db import Base, engine
from .routes import accueil, demandes, menages, miki, structures
from .web import MikiDesactive, NonConnecte, flash

Base.metadata.create_all(engine)

app = FastAPI(title="SI SIAO — environnement de test", docs_url=None, redoc_url=None)
app.add_middleware(SessionMiddleware, secret_key=os.environ.get("SISIAO_SECRET", secrets.token_hex(16)),
                   session_cookie="sisiao_test")
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")


@app.exception_handler(NonConnecte)
async def _non_connecte(request: Request, exc: NonConnecte):
    return RedirectResponse("/connexion", status_code=303)


@app.exception_handler(MikiDesactive)
async def _miki_desactive(request: Request, exc: MikiDesactive):
    flash(request, "Le mode MIKI est désactivé.", "info")
    return RedirectResponse("/", status_code=303)


for r in (accueil, menages, demandes, structures, miki):
    app.include_router(r.router)
