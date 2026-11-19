"""Horloge de l'application, avec décalage réglable pour les tests.

Le 115 fonctionne par cycles de 24 h (changement de cycle à 11 h par défaut). Pour tester un
renouvellement ou une clôture sans attendre le lendemain, un administrateur peut avancer
l'horloge (page Administration > Paramètres du cycle). Le décalage est stocké dans data/horloge.json.
"""

import json
from datetime import date, datetime, timedelta

from .db import ROOT

FICHIER = ROOT / "data" / "horloge.json"


def decalage() -> timedelta:
    try:
        return timedelta(seconds=json.loads(FICHIER.read_text())["secondes"])
    except (OSError, ValueError, KeyError):
        return timedelta()


def regler_decalage(delta: timedelta) -> None:
    FICHIER.parent.mkdir(exist_ok=True)
    FICHIER.write_text(json.dumps({"secondes": int(delta.total_seconds())}))


def maintenant() -> datetime:
    return (datetime.now() + decalage()).replace(microsecond=0)


def aujourdhui() -> date:
    return maintenant().date()


def jour_cycle(heure: int = 11) -> date:
    """Date du cycle en cours : avant l'heure de changement de cycle, on est encore dans la
    nuit commencée la veille (une orientation à 1 h du matin porte la date de la veille)."""
    return (maintenant() - timedelta(hours=heure)).date()
