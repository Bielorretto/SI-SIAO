"""Demandes d'hébergement d'urgence 115 : création, formulaire, bloc Réponse, recherche."""

from datetime import timedelta

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import miki as M
from .. import referentiels as R
from .. import services as S
from ..db import get_db
from ..horloge import aujourdhui, jour_cycle, maintenant
from ..models import Demande, GroupePlaces, Menage, Structure
from ..web import date_form, exiger, flash, rediriger, rendre, utilisateur

router = APIRouter()


def _demande(db: Session, did: int) -> Demande:
    d = db.get(Demande, did)
    if d is None:
        raise HTTPException(404, "Demande introuvable")
    return d


@router.post("/menages/{mid}/demande-115")
def creer(request: Request, mid: int, db: Session = Depends(get_db), user=Depends(utilisateur)):
    m = db.get(Menage, mid)
    try:
        d = S.creer_demande(db, m, user, S.appel_en_cours(db, user.id))
    except S.ErreurMetier as e:
        flash(request, str(e), "error")
        return rediriger(f"/menages/{mid}")
    S.tracer(db, m.id, user, user.profil, "Création", f"Demande d'hébergement 115 N° {d.id} en création")
    db.commit()
    return rediriger(f"/demandes/{d.id}")


@router.get("/demandes/{did}")
def voir(request: Request, did: int, modifier: int = 0, db: Session = Depends(get_db),
         user=Depends(utilisateur)):
    d = _demande(db, did)
    admin = user.profil in R.PROFILS_ADMIN
    editable = (not d.enregistree) or (modifier and admin)
    structures = db.scalars(select(Structure).where(Structure.territoire_id == user.territoire_id,
                                                    Structure.actif.is_(True))
                            .order_by(Structure.nom)).all()
    return rendre(request, "demande.html", db, user, d=d, m=d.menage, editable=editable,
                  boutons=S.boutons(d, user.profil), structures=structures,
                  qualifier=request.query_params.get("qualifier") == "1",
                  miki=M.dossier_de_demande(db, d.id) if M.actif(db, user.territoire_id) else None,
                  aujourdhui=aujourdhui(), jour_cycle=jour_cycle(d.territoire.heure_cycle), onglet_nav="consultation")


@router.post("/demandes/{did}/enregistrer")
async def enregistrer(request: Request, did: int, db: Session = Depends(get_db),
                      user=Depends(utilisateur)):
    d = _demande(db, did)
    f = await request.form()
    g = lambda k, defaut="": (f.get(k) or defaut).strip() if isinstance(f.get(k, defaut), str) else defaut
    premiere = not d.enregistree
    admin = user.profil in R.PROFILS_ADMIN

    # --- Formulaire de demande (modifiable à la création, ou via « Modifier la demande »)
    if premiere or (g("modifier") == "1" and admin):
        if g("source") not in R.SOURCES or not g("adresse") or not g("ville") or not g("code_postal"):
            flash(request, "Les champs marqués d'un astérisque rouge (*) sont obligatoires : "
                           "Territoire, Source / Appelant, Adresse, Ville, Code postal.", "error")
            return rediriger(f"/demandes/{did}" + ("?modifier=1" if not premiere else ""))
        d.source, d.priorite = g("source"), g("priorite") if g("priorite") in R.PRIORITES else ""
        d.date_rappel = date_form(g("date_rappel"))
        d.animal = g("animal") if g("animal") in ("Oui", "Non") else ""
        d.animaux = {a: int(g(f"nb_{a}") or 1) for a in R.ANIMAUX if f.get(f"animal_{a}")} \
            if d.animal == "Oui" else {}
        d.adresse, d.ville, d.code_postal, d.code_epci = (g("adresse"), g("ville"),
                                                          g("code_postal")[:5], g("code_epci"))
        d.commentaire = g("commentaire")[:250]
        if g("demandeur_principal").isdigit():
            d.demandeur_principal_id = int(g("demandeur_principal"))
        if g("typologie_sous_ensemble") in R.TYPOLOGIES_MENAGE:
            d.typologie_sous_ensemble = g("typologie_sous_ensemble")

    # --- Réponse
    d.reponse_identique = g("reponse_identique", "Oui") == "Oui"
    action = g("action")
    ids = [l.personne_id for l in d.lignes_actives if f.get(f"sel_{l.personne_id}")]
    try:
        if action == "orientation":
            lignes = []
            for l in S._lignes_choisies(d, ids):
                pid = l.personne_id
                if not g(f"o_groupe_{pid}"):
                    continue
                lignes.append({"personne_id": pid, "groupe_id": int(g(f"o_groupe_{pid}")),
                               "date_entree": date_form(g(f"o_entree_{pid}")) or jour_cycle(d.territoire.heure_cycle),
                               "nuits": g(f"o_nuits_{pid}", "1"),
                               "renouv_auto": g(f"o_auto_{pid}", "0"),
                               "renouv_perm": g(f"o_perm_{pid}") == "1",
                               "participation": g(f"o_participation_{pid}", "0")})
            S.action_orientation(db, d, lignes)
        elif action == "reponse_negative":
            S.action_reponse_negative(d, [
                {"personne_id": l.personne_id, "porteur": g(f"r_porteur_{l.personne_id}"),
                 "motif": g(f"r_motif_{l.personne_id}"), "commentaire": g(f"r_commentaire_{l.personne_id}")}
                for l in S._lignes_choisies(d, ids)])
        elif action == "en_attente":
            S.action_en_attente(d)
        elif action == "fin_peca":
            S.action_fin_peca(d, [{"personne_id": l.personne_id, "date": date_form(g(f"f_date_{l.personne_id}")),
                                   "motif": g(f"f_motif_{l.personne_id}")}
                                  for l in S._lignes_choisies(d, ids)])
        elif action == "orienter_vers":
            S.action_orienter_vers(d, g("ov_texte"), g("ov_commentaire"))
        elif action == "transfert":
            S.action_transfert(db, d, int(g("t_groupe") or 0), user)
        elif action:
            raise S.ErreurMetier("Action inconnue.")
    except S.ErreurMetier as e:
        db.rollback()
        flash(request, str(e), "error")
        return rediriger(f"/demandes/{did}")

    if premiere:
        d.enregistree = True
        S.statut_global(d)
        M.apres_enregistrement(db, d)  # pré-dossier MIKI éventuel : transmis, sort de la file
        # « Enregistrer la demande » clôture l'appel, qu'il faut ensuite qualifier.
        if d.appel and d.appel.fin is None:
            d.appel.fin = maintenant()
    S.tracer(db, d.menage_id, user, user.profil, "Modification",
             f"Demande 115 N° {d.id} enregistrée" + (f" (action : {action})" if action else ""))
    db.commit()
    flash(request, "La demande a été enregistrée.")
    return rediriger(f"/demandes/{did}" + ("?qualifier=1" if premiere and d.appel and not d.appel.qualifie else ""))


@router.post("/demandes/{did}/supprimer")
def supprimer(request: Request, did: int, db: Session = Depends(get_db), user=Depends(utilisateur)):
    exiger(user, *R.PROFILS_ADMIN)
    d = _demande(db, did)
    if not d.cloturee:
        flash(request, "Seule une demande clôturée peut être supprimée.", "error")
        return rediriger(f"/demandes/{did}")
    mid = d.menage_id
    S.tracer(db, mid, user, user.profil, "Modification", f"Suppression de la demande 115 N° {did}")
    db.delete(d)
    db.commit()
    flash(request, f"La demande N° {did} a été supprimée définitivement.")
    return rediriger(f"/menages/{mid}#demandes")


@router.post("/demandes/{did}/dupliquer")
def dupliquer(request: Request, did: int, db: Session = Depends(get_db), user=Depends(utilisateur)):
    d = _demande(db, did)
    try:
        n = S.dupliquer(db, d, user, S.appel_en_cours(db, user.id))
    except S.ErreurMetier as e:
        flash(request, str(e), "error")
        return rediriger(f"/demandes/{did}")
    db.commit()
    return rediriger(f"/demandes/{n.id}")


@router.post("/demandes/{did}/personnes")
def ajouter_personnes(request: Request, did: int, personnes: list[int] = Form([]),
                      db: Session = Depends(get_db), user=Depends(utilisateur)):
    d = _demande(db, did)
    from ..models import LigneReponse
    deja = {l.personne_id: l for l in d.lignes}
    for pid in personnes:
        if pid in deja:
            deja[pid].active, deja[pid].statut = True, R.LIGNE_EN_ATTENTE
        elif any(p.id == pid for p in d.menage.personnes):
            d.lignes.append(LigneReponse(personne_id=pid))
    S.tracer(db, d.menage_id, user, user.profil, "Modification", f"Ajout de personnes à la demande {did}")
    db.commit()
    flash(request, "La ou les personnes ont été ajoutées à la demande.")
    return rediriger(f"/demandes/{did}")


# ------------------------------------------------------------------ orientation

@router.get("/orientation/groupes")
def groupes_disponibles(request: Request, db: Session = Depends(get_db), user=Depends(utilisateur)):
    """Données de la fenêtre « Liste des groupes de places disponibles »."""
    q = request.query_params
    if q.get("type_structure", "115") != "115":
        return JSONResponse({"resultats": [], "message":
                             "Le module Insertion n'est pas reproduit dans cet environnement de test."})
    stmt = (select(GroupePlaces).join(Structure)
            .where(Structure.type_structure == "115", Structure.actif.is_(True),
                   Structure.territoire_id == user.territoire_id, GroupePlaces.actif.is_(True),
                   GroupePlaces.valide.is_(True), GroupePlaces.immobilise.is_(False)))
    if q.get("structure"):
        stmt = stmt.where(Structure.id == int(q["structure"]))
    if q.get("type_etablissement"):
        stmt = stmt.where(Structure.type_etablissement == q["type_etablissement"])
    if q.get("type_place"):
        stmt = stmt.where(GroupePlaces.type_place == q["type_place"])
    if q.get("categorie"):
        stmt = stmt.where(GroupePlaces.categorie == q["categorie"])
    if q.get("groupe"):
        stmt = stmt.where(GroupePlaces.nom.ilike(f"%{q['groupe']}%"))
    if q.get("code_postal"):
        stmt = stmt.where((Structure.code_postal.startswith(q["code_postal"])) |
                          (Structure.ville.ilike(f"%{q['code_postal']}%")))
    oui = lambda k: q.get(k) == "Oui"
    non = lambda k: q.get(k) == "Non"
    if oui("animaux"):
        stmt = stmt.where(Structure.accepte_animaux.is_(True))
    if non("animaux"):
        stmt = stmt.where(Structure.accepte_animaux.is_(False))
    if oui("pmr"):
        stmt = stmt.where(GroupePlaces.pmr.is_(True))
    if non("pmr"):
        stmt = stmt.where(GroupePlaces.pmr.is_(False))
    if oui("ephemere"):
        stmt = stmt.where(GroupePlaces.ephemere.is_(True))
    if non("ephemere"):
        stmt = stmt.where(GroupePlaces.ephemere.is_(False))
    res = []
    for gp in db.scalars(stmt.order_by(Structure.nom, GroupePlaces.nom)).all():
        if oui("libres") and not gp.orientable:
            continue
        if non("libres") and gp.orientable:
            continue
        s = gp.structure
        attente = 0  # listes d'attente : propres à l'insertion, non reproduites
        res.append({"id": gp.id, "structure": s.nom, "structure_id": s.id, "groupe": gp.nom,
                    "adresse": gp.adresse or f"{s.ville}, {s.adresse}", "categorie": gp.categorie,
                    "libres": gp.places_libres, "prix": s.prix_participation,
                    "nuitees": s.nuitees_defaut, "attente": attente, "orientable": gp.orientable})
    total = len(res)
    return JSONResponse({"resultats": res[:30], "total": total})


# ------------------------------------------------------------------ recherche de demandes

@router.get("/demandes")
def recherche(request: Request, db: Session = Depends(get_db), user=Depends(utilisateur)):
    q = request.query_params
    stmt = select(Demande).where(Demande.territoire_id == user.territoire_id,
                                 Demande.enregistree.is_(True))
    if q.get("numero", "").isdigit():
        stmt = stmt.where(Demande.id == int(q["numero"]))
    if q.get("statut"):
        stmt = stmt.where(Demande.statut == q["statut"])
    if q.get("du"):
        d = date_form(q["du"])
        if d:
            stmt = stmt.where(Demande.cree_le >= d)
    if q.get("au"):
        d = date_form(q["au"])
        if d:
            stmt = stmt.where(Demande.cree_le < d + timedelta(days=1))
    res = db.scalars(stmt.order_by(Demande.cree_le.desc()).limit(500)).all()
    if q.get("nom"):
        n = q["nom"].upper()
        res = [d for d in res if any(n in l.personne.nom.upper() for l in d.lignes)]
    if q.get("structure", "").isdigit():
        res = [d for d in res if d.structure and d.structure.id == int(q["structure"])]
    structures = db.scalars(select(Structure).where(Structure.territoire_id == user.territoire_id)
                            .order_by(Structure.nom)).all()
    statuts = [R.EN_ATTENTE, R.POURVUE, R.RENOUVELLEMENT, R.NON_POURVUE, R.FIN_PECA,
               R.ORIENTEE_VERS, R.CLOTUREE]
    return rendre(request, "demandes.html", db, user, resultats=res[:200], q=q, statuts=statuts,
                  structures=structures, cherche=bool(q), onglet_nav="consultation")
