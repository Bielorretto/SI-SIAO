"""Administration > Gérer les structures : structures 115, groupes de places, personnes orientées."""

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import referentiels as R
from .. import services as S
from ..db import get_db
from ..horloge import aujourdhui
from ..models import Demande, GroupePlaces, LigneReponse, Structure
from ..web import date_form, exiger, flash, rediriger, rendre, utilisateur

router = APIRouter()

GESTION_GROUPES = {R.ADMIN_115, R.COORDINATEUR, R.GESTIONNAIRE_STRUCTURE}


def _peut_modifier(user, s: Structure) -> bool:
    if user.profil in R.PROFILS_ADMIN:
        return True
    return user.profil == R.GESTIONNAIRE_STRUCTURE and user.structure_id == s.id


@router.get("/structures")
def liste(request: Request, db: Session = Depends(get_db), user=Depends(utilisateur)):
    q = request.query_params
    stmt = select(Structure).where(Structure.territoire_id == user.territoire_id)
    if q.get("nom"):
        stmt = stmt.where(Structure.nom.ilike(f"%{q['nom']}%"))
    if q.get("type_structure"):
        stmt = stmt.where(Structure.type_structure == q["type_structure"])
    if q.get("dispositif"):
        stmt = stmt.where(Structure.dispositif == q["dispositif"])
    if q.get("ville"):
        stmt = stmt.where(Structure.ville.ilike(f"%{q['ville']}%"))
    if q.get("masquer_inactifs") == "1":
        stmt = stmt.where(Structure.actif.is_(True))
    res = db.scalars(stmt.order_by(Structure.nom)).all()
    return rendre(request, "structures.html", db, user, resultats=res, q=q,
                  peut=lambda s: _peut_modifier(user, s), onglet_nav="administration")


@router.get("/structures/{sid}")
def fiche(request: Request, sid: int, onglet: str = "structure", fin_hebergement: int = 0,
          db: Session = Depends(get_db), user=Depends(utilisateur)):
    s = db.get(Structure, sid)
    if s is None:
        raise HTTPException(404)
    lignes = db.scalars(select(LigneReponse).join(Demande).where(
        LigneReponse.structure_id == s.id, LigneReponse.statut == R.LIGNE_POURVUE,
        LigneReponse.active.is_(True), Demande.cloturee_le.is_(None))
        .order_by(LigneReponse.date_fin)).all()
    if fin_hebergement:
        from datetime import timedelta
        lignes = [l for l in lignes if l.date_fin and l.date_fin <= aujourdhui() + timedelta(days=3)]
    edit_gp = request.query_params.get("groupe", "")
    gp = db.get(GroupePlaces, int(edit_gp)) if edit_gp.isdigit() else None
    return rendre(request, "structure.html", db, user, s=s, onglet=onglet, lignes=lignes,
                  peut_modifier=_peut_modifier(user, s), gp=gp, nouveau=edit_gp == "nouveau",
                  fin_hebergement=fin_hebergement, onglet_nav="administration")


@router.post("/structures/{sid}")
def enregistrer_structure(request: Request, sid: int, nom: str = Form(...), adresse: str = Form(""),
                          code_postal: str = Form(""), ville: str = Form(""), telephone: str = Form(""),
                          type_etablissement: str = Form(""), dispositif: str = Form(""),
                          nuitees_defaut: int = Form(1), prix_participation: int = Form(0),
                          accepte_animaux: str = Form(""), actif: str = Form(""),
                          db: Session = Depends(get_db), user=Depends(utilisateur)):
    s = db.get(Structure, sid)
    if not _peut_modifier(user, s):
        raise HTTPException(403)
    s.nom, s.adresse, s.code_postal, s.ville, s.telephone = nom, adresse, code_postal[:5], ville, telephone
    s.type_etablissement = type_etablissement or s.type_etablissement
    s.dispositif = dispositif if dispositif in R.DISPOSITIFS_115 else s.dispositif
    s.nuitees_defaut, s.prix_participation = max(nuitees_defaut, 1), max(prix_participation, 0)
    s.accepte_animaux, s.actif = accepte_animaux == "Oui", actif == "Oui"
    db.commit()
    flash(request, "La structure a été enregistrée.")
    return rediriger(f"/structures/{sid}")


@router.post("/structures/{sid}/groupes")
def enregistrer_groupe(request: Request, sid: int, gid: str = Form(""), nom: str = Form(...),
                       type_place: str = Form(...), categorie: str = Form(...),
                       caracteristique: str = Form(""), adresse: str = Form(""),
                       places_totales: int = Form(1), places_fermees: int = Form(0),
                       motif_fermeture: str = Form(""), variable: str = Form(""), pmr: str = Form(""),
                       ephemere: str = Form(""), mobilisable: str = Form(""),
                       date_disponibilite: str = Form(""), db: Session = Depends(get_db),
                       user=Depends(utilisateur)):
    s = db.get(Structure, sid)
    exiger(user, *GESTION_GROUPES)
    if not _peut_modifier(user, s):
        raise HTTPException(403)
    g = db.get(GroupePlaces, int(gid)) if gid.isdigit() else None
    if g is None:
        g = GroupePlaces(structure_id=s.id, type_groupe="115",
                         valide=user.profil != R.GESTIONNAIRE_STRUCTURE)
        db.add(g)
    if places_fermees > 0 and not motif_fermeture:
        flash(request, "Le motif de fermeture est obligatoire lorsque des places sont fermées.", "error")
        return rediriger(f"/structures/{sid}?onglet=groupes&groupe={gid or 'nouveau'}")
    g.nom, g.type_place, g.categorie, g.caracteristique, g.adresse = (nom, type_place, categorie,
                                                                      caracteristique, adresse)
    g.variable = variable == "Oui"
    g.places_totales = 1 if g.variable else max(places_totales, 0)
    g.places_fermees = min(max(places_fermees, 0), g.places_totales)
    g.motif_fermeture = motif_fermeture if g.places_fermees else ""
    g.pmr, g.ephemere, g.mobilisable = pmr == "Oui", ephemere == "Oui", mobilisable == "Oui"
    g.date_disponibilite = date_form(date_disponibilite)
    db.commit()
    flash(request, "Le groupe de places a été enregistré." +
          ("" if g.valide else " Il est en attente de validation (affiché en jaune)."))
    return rediriger(f"/structures/{sid}?onglet=groupes")


@router.post("/groupes/{gid}/{action}")
def action_groupe(request: Request, gid: int, action: str, db: Session = Depends(get_db),
                  user=Depends(utilisateur)):
    g = db.get(GroupePlaces, gid)
    if g is None or not _peut_modifier(user, g.structure):
        raise HTTPException(403)
    if action == "valider":
        exiger(user, *R.PROFILS_ADMIN)
        g.valide = True
        msg = "Groupe de places validé."
    elif action == "immobiliser":
        g.immobilise = not g.immobilise
        msg = "Orientation fermée vers ce groupe de places." if g.immobilise else \
            "Orientation rouverte vers ce groupe de places."
    elif action == "activer":
        g.actif = not g.actif
        msg = "Groupe de places activé." if g.actif else "Groupe de places désactivé."
    elif action == "dupliquer":
        c = GroupePlaces(**{k: getattr(g, k) for k in (
            "structure_id", "type_groupe", "type_place", "categorie", "caracteristique", "adresse",
            "places_totales", "variable", "pmr", "ephemere", "mobilisable")},
                         nom=f"{g.nom} (copie)", valide=user.profil != R.GESTIONNAIRE_STRUCTURE)
        db.add(c)
        msg = "Groupe de places dupliqué."
    elif action == "supprimer":
        if g.places_occupees:
            flash(request, "Des personnes sont actuellement présentes sur ce groupe de places : "
                           "suppression impossible.", "error")
            return rediriger(f"/structures/{g.structure_id}?onglet=groupes")
        if g.lignes:
            g.actif = False
            msg = "Groupe de places désactivé (il a un historique de demandes)."
        else:
            db.delete(g)
            msg = "Groupe de places supprimé."
    else:
        raise HTTPException(404)
    db.commit()
    flash(request, msg)
    return rediriger(f"/structures/{g.structure_id}?onglet=groupes")


@router.post("/structures/{sid}/fin-peca")
def fin_peca_structure(request: Request, sid: int, lignes: list[int] = Form([]),
                       date_fin: str = Form(""), motif: str = Form(""), db: Session = Depends(get_db),
                       user=Depends(utilisateur)):
    """Onglet « Personnes orientées » : fin de prise en charge anticipée de personnes cochées."""
    s = db.get(Structure, sid)
    if not _peut_modifier(user, s) and user.profil != R.ECOUTANT:
        raise HTTPException(403)
    par_demande: dict[int, list] = {}
    for lid in lignes:
        l = db.get(LigneReponse, lid)
        if l and l.structure_id == sid:
            par_demande.setdefault(l.demande_id, []).append(
                {"personne_id": l.personne_id, "date": date_form(date_fin), "motif": motif})
    try:
        for did, rows in par_demande.items():
            d = db.get(Demande, did)
            d.reponse_identique = False
            S.action_fin_peca(d, rows)
            S.tracer(db, d.menage_id, user, user.profil, "Modification", f"Fin PECA depuis la structure {s.nom}")
    except S.ErreurMetier as e:
        db.rollback()
        flash(request, str(e), "error")
        return rediriger(f"/structures/{sid}?onglet=personnes")
    db.commit()
    flash(request, "Fin de prise en charge anticipée enregistrée.")
    return rediriger(f"/structures/{sid}?onglet=personnes")
