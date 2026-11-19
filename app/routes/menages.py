"""Recherche / création de personnes et fiche ménage."""

import re
import unicodedata
from datetime import date

from fastapi import APIRouter, Depends, Form, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import referentiels as R
from .. import services as S
from ..db import get_db
from ..horloge import aujourdhui
from ..models import Demande, Menage, Note, Personne, Trace
from ..web import date_form, flash, rediriger, rendre, utilisateur

router = APIRouter()


def _sans_accent(s: str) -> str:
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().upper()


def phonetique(s: str) -> str:
    """Clé phonétique simplifiée pour le français (recherche phonétique)."""
    s = re.sub(r"[^A-Z]", "", _sans_accent(s))
    for a, b in (("PH", "F"), ("GN", "N"), ("QU", "K"), ("CK", "K"), ("SCH", "S"), ("CH", "S"),
                 ("SH", "S"), ("TH", "T"), ("EAU", "O"), ("AU", "O"), ("OU", "U"), ("AI", "E"),
                 ("EI", "E"), ("Y", "I"), ("W", "V"), ("Z", "S"), ("C", "K"), ("Q", "K"), ("H", "")):
        s = s.replace(a, b)
    if not s:
        return s
    s = s[0] + re.sub(r"[AEIOU]", "", s[1:])  # voyelles internes ignorées (type Soundex)
    s = re.sub(r"(.)\1+", r"\1", s)
    return re.sub(r"[TDSX]$", "", s) if len(s) > 2 else s


def _recherche(db: Session, f: dict) -> list[Personne]:
    q = select(Personne)
    if f.get("id_personne", "").isdigit():
        q = q.where(Personne.id == int(f["id_personne"]))
    if f.get("id_menage", "").isdigit():
        q = q.where(Personne.menage_id == int(f["id_menage"]))
    if f.get("genre") in R.SEXES:
        q = q.where(Personne.sexe == f["genre"])
    if f.get("date_naissance"):
        d = date_form(f["date_naissance"])
        if d:
            q = q.where(Personne.date_naissance == d)
    if f.get("telephone"):
        q = q.where(Personne.telephone.contains(f["telephone"].replace(" ", "")))
    if f.get("pmr"):
        q = q.where(Personne.pmr.is_(True))
    if f.get("enceinte"):
        q = q.where(Personne.enceinte.is_(True))
    if f.get("situation") in R.SITUATIONS_FAMILIALES:
        q = q.where(Personne.situation_familiale == f["situation"])
    res = db.scalars(q.order_by(Personne.nom, Personne.prenom)).all()

    def correspond(valeur: str, critere: str) -> bool:
        if not critere:
            return True
        if f.get("phonetique"):
            return phonetique(valeur).startswith(phonetique(critere))
        return _sans_accent(valeur).startswith(_sans_accent(critere))

    res = [p for p in res if correspond(p.nom, f.get("nom", "")) and
           correspond(p.prenom, f.get("prenom", "")) and
           correspond(p.nom_usage, f.get("nom_usage", ""))]
    if f.get("age", "").isdigit():
        res = [p for p in res if p.age == int(f["age"])]
    if f.get("typologie"):
        res = [p for p in res if p.menage.typologie == f["typologie"]]
    if f.get("note_epinglee"):
        res = [p for p in res if any(n.epinglee for n in p.menage.notes)]
    return res[:200]


CHAMPS_RECHERCHE = ("nom", "nom_usage", "prenom", "genre", "date_naissance", "telephone", "tel_nr",
                    "phonetique", "pmr", "enceinte", "note_epinglee", "age", "situation",
                    "typologie", "id_personne", "id_menage", "cle_delta")


@router.get("/personnes")
def personnes(request: Request, db: Session = Depends(get_db), user=Depends(utilisateur)):
    f = {k: request.query_params.get(k, "") for k in CHAMPS_RECHERCHE}
    cherche = request.query_params.get("rechercher") is not None
    res = _recherche(db, f) if cherche else []
    ajout = request.query_params.get("ajout_menage", "")
    return rendre(request, "personnes.html", db, user, f=f, cherche=cherche, resultats=res,
                  ajout_menage=ajout, onglet_nav="consultation")


@router.post("/personnes/creer")
def creer_personne(request: Request, nom: str = Form(""), prenom: str = Form(""),
                   nom_usage: str = Form(""), genre: str = Form(""), date_naissance: str = Form(""),
                   annee_seule: str = Form(""), telephone: str = Form(""), tel_nr: str = Form(""),
                   ajout_menage: str = Form(""), db: Session = Depends(get_db),
                   user=Depends(utilisateur)):
    d = date_form(date_naissance)
    if annee_seule and annee_seule.isdigit():
        d = date(int(annee_seule), 1, 1)
    if not (nom.strip() and prenom.strip() and genre in R.SEXES and d and (telephone.strip() or tel_nr)):
        flash(request, "Les champs Nom, Prénom, Genre, Date de naissance et Téléphone sont "
                       "obligatoires pour créer une nouvelle personne.", "error")
        return rediriger(str(request.headers.get("referer", "/personnes")))
    menage = db.get(Menage, int(ajout_menage)) if ajout_menage.isdigit() else None
    p = S.creer_personne(db, menage, nom=nom.strip().upper(), prenom=prenom.strip().capitalize(),
                         nom_usage=nom_usage.strip().upper(), sexe=genre, date_naissance=d,
                         annee_naissance_seule=bool(annee_seule),
                         telephone="" if tel_nr else telephone.replace(" ", ""))
    S.tracer(db, p.menage_id, user, user.profil, "Création", f"Création de la personne {p.nom_affiche} ({p.id})")
    a = S.appel_en_cours(db, user.id)
    if a and not menage:
        a.menage_id = p.menage_id
    db.commit()
    flash(request, f"Personne {p.nom_affiche} créée (ID {p.id}).")
    return rediriger(f"/menages/{p.menage_id}" + ("?onglet=identite" if menage else ""))


# ------------------------------------------------------------------ fiche ménage

ONGLETS = [("menage", "Ménage"), ("identite", "Identité"), ("situation", "Situation du ménage"),
           ("notes", "Notes"), ("suivi", "Suivi des modifications")]


def _menage(db: Session, mid: int) -> Menage:
    m = db.get(Menage, mid)
    if m is None:
        from fastapi import HTTPException
        raise HTTPException(404, "Ménage introuvable")
    return m


@router.get("/menages/{mid}")
def fiche_menage(request: Request, mid: int, onglet: str = "menage", modifier: int = 0,
                 db: Session = Depends(get_db), user=Depends(utilisateur)):
    m = _menage(db, mid)
    S.tracer(db, m.id, user, user.profil, "Consultation", f"Onglet {dict(ONGLETS).get(onglet, onglet)}")
    a = S.appel_en_cours(db, user.id)
    if a and a.menage_id is None:
        a.menage_id = m.id
    db.commit()
    traces = db.scalars(select(Trace).where(Trace.menage_id == m.id).order_by(Trace.date.desc())
                        .limit(300)).all() if onglet == "suivi" else []
    d115 = [d for d in m.demandes if d.enregistree]
    filtre = request.query_params.get("personne", "")
    if filtre.isdigit():
        d115 = [d for d in d115 if any(l.personne_id == int(filtre) for l in d.lignes)]
    return rendre(request, "menage.html", db, user, m=m, onglet=onglet, onglets=ONGLETS,
                  modifier=modifier, traces=traces, demandes115=d115, filtre_personne=filtre,
                  onglet_nav="consultation")


@router.post("/menages/{mid}/composition")
def menage_composition(request: Request, mid: int, typologie: str = Form(""),
                       contact_principal: str = Form(""), animal: str = Form(""),
                       chien: int = Form(0), chat: int = Form(0), autres: int = Form(0),
                       suivi_type: str = Form(""), suivi_organisme: str = Form(""),
                       suivi_referent: str = Form(""), suivi_contact: str = Form(""),
                       db: Session = Depends(get_db), user=Depends(utilisateur)):
    m = _menage(db, mid)
    m.typologie = typologie if typologie in R.TYPOLOGIES_MENAGE else m.typologie
    if contact_principal.isdigit() and any(p.id == int(contact_principal) and not p.decede
                                           for p in m.personnes):
        m.contact_principal_id = int(contact_principal)
    m.animal = animal if animal in ("Oui", "Non") else ""
    m.animaux = {k: v for k, v in (("Chien", chien), ("Chat", chat), ("Autres", autres)) if v} \
        if m.animal == "Oui" else {}
    m.suivi_social = {"type": suivi_type, "organisme": suivi_organisme,
                      "referent": suivi_referent, "contact": suivi_contact} if suivi_type else {}
    S.tracer(db, m.id, user, user.profil, "Modification", "Onglet Ménage : composition, contact principal, animaux")
    db.commit()
    flash(request, "Les informations du ménage ont été enregistrées.")
    return rediriger(f"/menages/{mid}")


@router.post("/menages/{mid}/ajouter")
def menage_ajouter(request: Request, mid: int, personne_id: int = Form(...),
                   db: Session = Depends(get_db), user=Depends(utilisateur)):
    m = _menage(db, mid)
    p = db.get(Personne, personne_id)
    try:
        S.ajouter_au_menage(db, m, p)
    except S.ErreurMetier as e:
        flash(request, str(e), "error")
        return rediriger(f"/menages/{mid}")
    S.tracer(db, m.id, user, user.profil, "Modification", f"Ajout de {p.nom_affiche} au ménage")
    db.commit()
    flash(request, f"{p.nom_affiche} a été ajouté(e) au ménage.")
    return rediriger(f"/menages/{mid}")


@router.post("/menages/{mid}/retirer")
def menage_retirer(request: Request, mid: int, personnes: list[int] = Form([]),
                   db: Session = Depends(get_db), user=Depends(utilisateur)):
    m = _menage(db, mid)
    for pid in personnes:
        p = db.get(Personne, pid)
        if p is None or p.menage_id != m.id or len(m.personnes) <= 1:
            continue
        try:
            nouveau = S.retirer_du_menage(db, p)
        except S.ErreurMetier as e:
            flash(request, f"{p.nom_affiche} : {e}", "error")
            continue
        S.tracer(db, m.id, user, user.profil, "Modification",
                 f"Retrait de {p.nom_affiche} (nouveau ménage {nouveau.id})")
        S.tracer(db, nouveau.id, user, user.profil, "Création", f"Ménage créé par retrait de {p.nom_affiche} du ménage {m.id}")
        flash(request, f"{p.nom_affiche} a été déplacé(e) dans le nouveau ménage {nouveau.id}.")
    db.commit()
    return rediriger(f"/menages/{mid}")


@router.post("/menages/{mid}/deces")
def menage_deces(request: Request, mid: int, personne_id: int = Form(...), date_deces: str = Form(""),
                 annuler: str = Form(""), db: Session = Depends(get_db), user=Depends(utilisateur)):
    m = _menage(db, mid)
    p = db.get(Personne, personne_id)
    if p and p.menage_id == m.id:
        if annuler:
            p.decede, p.date_deces = False, None
            detail = f"Annulation du décès de {p.nom_affiche}"
        else:
            p.decede, p.date_deces = True, date_form(date_deces) or aujourdhui()
            detail = f"Déclaration du décès de {p.nom_affiche}"
        S.tracer(db, m.id, user, user.profil, "Modification", detail)
        db.commit()
        flash(request, detail + ".")
    return rediriger(f"/menages/{mid}")


@router.post("/personnes/{pid}/identite")
def personne_identite(request: Request, pid: int, nom: str = Form(...), prenom: str = Form(...),
                      nom_usage: str = Form(""), sexe: str = Form(...), date_naissance: str = Form(""),
                      situation_familiale: str = Form("Non renseignée"), papiers_identite: str = Form(""),
                      telephone: str = Form(""), tel_nr: str = Form(""), domicilie: str = Form(""),
                      adresse_domiciliation: str = Form(""), db: Session = Depends(get_db),
                      user=Depends(utilisateur)):
    p = db.get(Personne, pid)
    p.nom, p.prenom, p.nom_usage = nom.strip().upper(), prenom.strip(), nom_usage.strip().upper()
    p.sexe = sexe if sexe in R.SEXES else p.sexe
    p.date_naissance = date_form(date_naissance) or p.date_naissance
    p.situation_familiale = situation_familiale
    p.papiers_identite = papiers_identite
    p.telephone = "" if tel_nr else telephone.replace(" ", "")
    p.domicilie, p.adresse_domiciliation = domicilie, adresse_domiciliation
    S.tracer(db, p.menage_id, user, user.profil, "Modification", f"Onglet Identité : {p.nom_affiche}")
    db.commit()
    flash(request, "Les informations d'identité ont été enregistrées.")
    return rediriger(f"/menages/{p.menage_id}?onglet=identite")


@router.post("/personnes/{pid}/situation")
def personne_situation(request: Request, pid: int, duree_errance: str = Form(""),
                       victime_violences: str = Form(""), enceinte: str = Form(""),
                       date_terme: str = Form(""), pmr: str = Form(""),
                       probleme_sante: str = Form(""), sans_solution: str = Form(""),
                       premiere_demande: str = Form(""), situation_residentielle: str = Form(""),
                       db: Session = Depends(get_db), user=Depends(utilisateur)):
    p = db.get(Personne, pid)
    p.duree_errance = duree_errance
    p.victime_violences, p.pmr = victime_violences == "Oui", pmr == "Oui"
    p.enceinte = enceinte == "Oui" and p.sexe == "Femme"
    p.date_terme = date_form(date_terme) if p.enceinte else None
    p.situation = {**(p.situation or {}), "probleme_sante": probleme_sante,
                   "sans_solution": sans_solution, "premiere_demande": premiere_demande,
                   "situation_residentielle": situation_residentielle,
                   "victime_violences": victime_violences, "pmr": pmr, "enceinte": enceinte}
    S.tracer(db, p.menage_id, user, user.profil, "Modification", f"Onglet Situation : {p.nom_affiche}")
    db.commit()
    flash(request, "La situation a été enregistrée.")
    return rediriger(f"/menages/{p.menage_id}?onglet=situation")


@router.post("/menages/{mid}/notes")
def menage_note(request: Request, mid: int, texte: str = Form(""), epinglee: str = Form(""),
                db: Session = Depends(get_db), user=Depends(utilisateur)):
    m = _menage(db, mid)
    if texte.strip():
        db.add(Note(menage_id=m.id, auteur=user.nom_complet, profil=R.PROFILS[user.profil],
                    texte=texte.strip()[:2000], epinglee=bool(epinglee)))
        S.tracer(db, m.id, user, user.profil, "Modification", "Ajout d'une note")
        db.commit()
    return rediriger(f"/menages/{mid}?onglet=notes")


@router.post("/notes/{nid}/epingler")
def note_epingler(nid: int, db: Session = Depends(get_db), user=Depends(utilisateur)):
    n = db.get(Note, nid)
    n.epinglee = not n.epinglee
    db.commit()
    return rediriger(f"/menages/{n.menage_id}?onglet=notes")


@router.get("/menages/{mid}/fiche")
def fiche_imprimable(request: Request, mid: int, db: Session = Depends(get_db), user=Depends(utilisateur)):
    """« Télécharger la fiche » : version imprimable (Ctrl+P → PDF)."""
    m = _menage(db, mid)
    S.tracer(db, m.id, user, user.profil, "Consultation", "Téléchargement de la fiche ménage")
    db.commit()
    return rendre(request, "fiche_imprimable.html", db, user, m=m,
                  demandes115=[d for d in m.demandes if d.enregistree])
