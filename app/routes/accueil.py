"""Connexion, page d'accueil (tableaux de bord 115), appels, indicateurs, extractions."""

from datetime import datetime, timedelta
from io import BytesIO

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import miki as M
from .. import referentiels as R
from .. import services as S
from ..db import get_db
from ..horloge import decalage, maintenant, regler_decalage
from ..models import (Appel, Demande, GroupePlaces, LigneReponse, Message, Personne, Structure,
                      Utilisateur)
from ..web import exiger, flash, rediriger, rendre, utilisateur

router = APIRouter()


# ------------------------------------------------------------------ connexion

@router.get("/connexion")
def connexion(request: Request, db: Session = Depends(get_db)):
    users = [u for u in db.scalars(select(Utilisateur).order_by(Utilisateur.id)).all() if not M.est_miki(u)]
    return rendre(request, "connexion.html", db, None, utilisateurs=users)


@router.post("/connexion")
def connexion_post(request: Request, uid: int = Form(...), db: Session = Depends(get_db)):
    user = db.get(Utilisateur, uid)
    if user and not M.est_miki(user):
        request.session.clear()
        request.session.update(uid=user.id, profil=user.profils[0])
    return rediriger("/")


@router.get("/deconnexion")
def deconnexion(request: Request):
    request.session.clear()
    return rediriger("/connexion")


@router.post("/profil")
def changer_profil(request: Request, profil: str = Form(...), user=Depends(utilisateur)):
    if profil in user.profils:
        request.session["profil"] = profil
    return rediriger("/")


# ------------------------------------------------------------------ tableaux de bord

def _base_demandes(db: Session, user):
    q = select(Demande).where(Demande.territoire_id == user.territoire_id,
                              Demande.enregistree.is_(True))
    if user.profil == R.GESTIONNAIRE_STRUCTURE:
        q = q.where(Demande.id.in_(select(LigneReponse.demande_id)
                                   .where(LigneReponse.structure_id == user.structure_id)))
    return q


def _ligne_standard(d: Demande):
    p = d.demandeur_principal
    return [d.id, len(d.lignes_actives), d.cree_le.strftime("%d/%m/%Y %H:%M"), p.nom if p else "",
            p.prenom if p else "", d.structure.nom if d.structure else "",
            d.date_debut.strftime("%d/%m/%Y") if d.date_debut else "",
            d.date_fin.strftime("%d/%m/%Y") if d.date_fin else "",
            "Oui" if d.pourvue else "Non", d.statut]


COL_STD = ["Numéro de la demande", "Nombre de personnes", "Date", "Nom", "Prénom", "Structure",
           "Date de début", "Date de fin", "Demande pourvue", "Statut"]


def tableaux(db: Session, user) -> list[dict]:
    """Catégories du tableau de bord 115 (article « Tableaux de bord du 115 »)."""
    borne = S.borne_cycle(user.territoire)
    fin_cycle = (borne + timedelta(days=1)).date()
    base = _base_demandes(db, user)
    ouvertes = base.where(Demande.cloturee_le.is_(None))
    recentes = lambda q: db.scalars(q.order_by(Demande.cree_le.desc()).limit(50)).all()
    p = user.profil
    E_C_A_GS = {R.ECOUTANT, R.COORDINATEUR, R.ADMIN_115, R.GESTIONNAIRE_STRUCTURE}
    E_C_A = {R.ECOUTANT, R.COORDINATEUR, R.ADMIN_115}
    groupes = []

    heb = []

    def cat(titre, profils, demandes, colonnes=COL_STD, ligne=_ligne_standard, cle=None):
        if p in profils:
            heb.append({"titre": titre, "cle": cle or titre, "colonnes": colonnes,
                        "lignes": [(f"/demandes/{d.id}", ligne(d)) for d in demandes]})

    cat("Pourvues", E_C_A_GS, recentes(ouvertes.where(Demande.statut == R.POURVUE)),
        COL_STD + ["Statut SMS"], lambda d: _ligne_standard(d) + [""])
    cat("Pourvues via l'insertion", E_C_A_GS, [])
    cat("Renouvellement", E_C_A_GS, recentes(ouvertes.where(Demande.statut == R.RENOUVELLEMENT)),
        COL_STD[:8] + ["Renouv.", "Statut SMS"],
        lambda d: _ligne_standard(d)[:8] + [sum(l.nb_renouvellements for l in d.lignes), ""])
    cat("Non Pourvues", E_C_A, recentes(ouvertes.where(Demande.statut == R.NON_POURVUE)))
    cat("En Attente de Traitement", E_C_A_GS, recentes(ouvertes.where(Demande.statut == R.EN_ATTENTE)))
    cat("Fin de Prise en Charge Anticipée", E_C_A_GS,
        recentes(base.where(Demande.statut == R.FIN_PECA, Demande.cloturee_le >= borne)))
    echeance = [d for d in recentes(ouvertes.where(Demande.statut.in_([R.POURVUE, R.RENOUVELLEMENT])))
                if any(l.statut == R.LIGNE_POURVUE and l.date_fin == fin_cycle
                       and not l.renouv_perm and not l.renouv_auto for l in d.lignes_actives)]
    cat("Arrivant à échéance", E_C_A_GS, echeance,
        ["Numéro de la demande", "Demandeur principal", "Nom", "Prénom", "Date de naissance",
         "Structure", "Groupe de place", "Date de début", "Date de fin"],
        lambda d: [d.id, "Oui", d.demandeur_principal.nom, d.demandeur_principal.prenom,
                   d.demandeur_principal.date_naissance.strftime("%d/%m/%Y")
                   if d.demandeur_principal.date_naissance else "",
                   d.structure.nom if d.structure else "",
                   next((l.groupe.nom for l in d.lignes if l.groupe), ""),
                   d.date_debut.strftime("%d/%m/%Y") if d.date_debut else "",
                   d.date_fin.strftime("%d/%m/%Y") if d.date_fin else ""])
    cat("Clôturées du jour", E_C_A_GS, recentes(base.where(Demande.cloturee_le >= borne)))
    if heb:
        groupes.append({"titre": "Demandes d'hébergement (50 plus récentes)", "categories": heb})

    if p in E_C_A:
        q_appels = select(Appel).where(Appel.territoire_id == user.territoire_id,
                                       Appel.debut >= borne, Appel.menage_id.is_(None),
                                       Appel.fin.is_not(None))
        if not M.actif(db, user.territoire_id):  # « avant » : MIKI ne décroche pas
            q_appels = q_appels.where(Appel.utilisateur_id.not_in(M.ids_utilisateurs_miki()))
        appels = db.scalars(q_appels.order_by(Appel.debut.desc()).limit(50)).all()
        cycle = db.scalars(base.where(Demande.cree_le >= borne).order_by(Demande.cree_le)).all()
        vus, reiter = set(), []
        for d in cycle:
            if d.menage_id in vus:
                reiter.append(d)
            vus.add(d.menage_id)
        groupes.append({"titre": "Appels (50 plus récents)", "categories": [
            {"titre": "Appels Anonymes", "cle": "Appels Anonymes",
             "colonnes": ["Identifiant", "Date", "Type d'appel", "Type de contact", "Motifs", "Écoutant"],
             "lignes": [(None, [a.id, a.debut.strftime("%d/%m/%Y %H:%M"), a.type_appel, a.type_contact,
                                ", ".join(a.motifs or []), a.utilisateur.nom_complet]) for a in appels]},
            {"titre": "Réitérations d'appel", "cle": "Réitérations d'appel",
             "colonnes": ["Numéro de la demande", "Nombre de personnes", "Date", "Nom", "Prénom",
                          "Type de demande réitérée"],
             "lignes": [(f"/demandes/{d.id}", [d.id, len(d.lignes_actives),
                                              d.cree_le.strftime("%d/%m/%Y %H:%M"),
                                              d.demandeur_principal.nom, d.demandeur_principal.prenom,
                                              d.type_demande]) for d in reiter]},
        ]})
        terme = maintenant().date() + timedelta(days=30)
        enceintes = db.scalars(select(Personne).where(Personne.enceinte.is_(True),
                                                      Personne.date_terme <= terme)).all()
        lignes = []
        for pers in enceintes:
            d = db.scalar(_base_demandes(db, user).join(LigneReponse).where(
                LigneReponse.personne_id == pers.id).order_by(Demande.cree_le.desc()))
            if d:
                lignes.append((f"/demandes/{d.id}", [pers.nom, pers.prenom,
                               pers.date_naissance.strftime("%d/%m/%Y") if pers.date_naissance else "",
                               d.id, d.statut, d.cree_le.strftime("%d/%m/%Y"),
                               d.structure.nom if d.structure else "",
                               pers.date_terme.strftime("%d/%m/%Y")]))
        groupes.append({"titre": "Personnes", "categories": [{
            "titre": "Personnes en fin de grossesse", "cle": "Personnes en fin de grossesse",
            "colonnes": ["Nom", "Prénom", "Date de naissance", "ID Demande", "Statut",
                         "Date de création", "Structure", "Date de fin du terme"],
            "lignes": lignes}]})

    if p in {R.COORDINATEUR, R.ADMIN_115, R.GESTIONNAIRE_STRUCTURE}:
        q = select(GroupePlaces).join(Structure).where(GroupePlaces.valide.is_(False),
                                                       Structure.territoire_id == user.territoire_id)
        if p == R.GESTIONNAIRE_STRUCTURE:
            q = q.where(Structure.id == user.structure_id)
        gp = db.scalars(q).all()
        groupes.append({"titre": "Groupes de places", "categories": [{
            "titre": "Groupes de places en attente de validation",
            "cle": "Groupes de places en attente de validation",
            "colonnes": ["Nom de la structure", "Nom du groupe de places", "Type de places",
                         "Catégorie de place", "Date de disponibilité", "Capacité totale",
                         "Places disponibles calculées"],
            "lignes": [(f"/structures/{g.structure_id}?onglet=groupes",
                        [g.structure.nom, g.nom, g.type_place, g.categorie,
                         g.date_disponibilite.strftime("%d/%m/%Y") if g.date_disponibilite else "",
                         g.places_totales, g.places_disponibles]) for g in gp]}]})
    return groupes


@router.get("/")
def accueil(request: Request, langue: str = "", db: Session = Depends(get_db), user=Depends(utilisateur)):
    messages = db.scalars(select(Message).order_by(Message.date.desc()).limit(4)).all()
    # File d'attente MIKI (propre à la copie) : écoutants, coordinateurs, administrateurs 115.
    file_miki = M.file_attente(db, user, langue) \
        if user.profil in R.PROFILS_APPEL and M.actif(db, user.territoire_id) else None
    return rendre(request, "accueil.html", db, user, groupes=tableaux(db, user), messages=messages,
                  file_miki=file_miki, onglet_nav="accueil")


def xlsx(nom: str, colonnes: list[str], lignes: list[list]) -> StreamingResponse:
    wb = Workbook()
    ws = wb.active
    ws.title = nom[:31]
    ws.append(colonnes)
    for l in lignes:
        ws.append([str(c) if c is not None else "" for c in l])
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    fichier = "".join(c if c.isalnum() else "_" for c in nom) + ".xlsx"
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="{fichier}"'})


@router.get("/export/tableau")
def export_tableau(cle: str, db: Session = Depends(get_db), user=Depends(utilisateur)):
    """Bouton Excel d'une catégorie du tableau de bord."""
    for g in tableaux(db, user):
        for c in g["categories"]:
            if c["cle"] == cle:
                return xlsx(cle, c["colonnes"], [l for _, l in c["lignes"]])
    return xlsx(cle, [], [])


# ------------------------------------------------------------------ appel

@router.post("/appel/debut")
def appel_debut(request: Request, db: Session = Depends(get_db), user=Depends(utilisateur)):
    exiger(user, *R.PROFILS_APPEL)
    if S.appel_a_qualifier(db, user.id):
        flash(request, "Qualifiez d'abord l'appel précédent.", "warning")
        return rediriger("/")
    if not S.appel_en_cours(db, user.id):
        db.add(Appel(utilisateur_id=user.id, territoire_id=user.territoire_id))
        db.commit()
    return rediriger("/personnes")


@router.post("/appel/saisie-indirecte")
def appel_saisie_indirecte(request: Request, quand: str = Form(...), db: Session = Depends(get_db),
                           user=Depends(utilisateur)):
    exiger(user, *R.PROFILS_APPEL)
    a = S.appel_en_cours(db, user.id)
    try:
        instant = datetime.fromisoformat(quand)
    except ValueError:
        flash(request, "Date de saisie indirecte invalide.", "error")
        return rediriger(request.headers.get("referer", "/"))
    if a is None:
        a = Appel(utilisateur_id=user.id, territoire_id=user.territoire_id)
        db.add(a)
    a.debut, a.saisie_indirecte = instant, True
    db.commit()
    flash(request, f"Saisie indirecte : appel daté du {instant:%d/%m/%Y %H:%M}.")
    return rediriger(request.headers.get("referer", "/personnes"))


@router.post("/appel/qualifier")
def appel_qualifier(request: Request, type_appel: str = Form(""), type_contact: str = Form(""),
                    motifs: list[str] = Form([]), retour: str = Form("/"),
                    db: Session = Depends(get_db), user=Depends(utilisateur)):
    """« Enregistrer et raccrocher » : clôt l'appel en cours (ou qualifie l'appel déjà clos)."""
    a = S.appel_en_cours(db, user.id) or S.appel_a_qualifier(db, user.id)
    if a is None:
        return rediriger(retour)
    if type_appel not in R.TYPES_APPEL or type_contact not in R.TYPES_CONTACT or not motifs:
        flash(request, "Renseignez le type d'appel, le type de contact et au moins un motif.", "error")
        return rediriger(retour)
    a.type_appel, a.type_contact, a.motifs = type_appel, type_contact, motifs
    a.fin = a.fin or maintenant()
    a.qualifie = True
    db.commit()
    flash(request, "Appel qualifié et clôturé.")
    return rediriger(retour)


@router.post("/appel/annuler")
def appel_annuler(request: Request, retour: str = Form("/"), db: Session = Depends(get_db),
                  user=Depends(utilisateur)):
    """« Fermer » / « Annuler » la fenêtre de qualification : l'appel reste en cours."""
    return rediriger(retour)


# ------------------------------------------------------------------ indicateurs & extractions

@router.get("/indicateurs")
def indicateurs(request: Request, debut: str = "", fin: str = "", db: Session = Depends(get_db),
                user=Depends(utilisateur)):
    d1 = datetime.fromisoformat(debut) if debut else maintenant().replace(day=1, hour=0, minute=0)
    d2 = datetime.fromisoformat(fin) + timedelta(days=1) if fin else maintenant() + timedelta(days=1)
    t = user.territoire_id
    q_appels = select(func.count(Appel.id)).where(Appel.territoire_id == t,
                                                  Appel.debut >= d1, Appel.debut < d2)
    if not M.actif(db, t):  # « avant » : les appels décrochés par MIKI ne sont pas comptés
        q_appels = q_appels.where(Appel.utilisateur_id.not_in(M.ids_utilisateurs_miki()))
    appels = db.scalar(q_appels)
    dem = db.scalars(select(Demande).where(Demande.territoire_id == t, Demande.enregistree.is_(True),
                                           Demande.cree_le >= d1, Demande.cree_le < d2)).all()
    par_statut: dict[str, int] = {}
    for d in dem:
        par_statut[d.statut] = par_statut.get(d.statut, 0) + 1
    motifs: dict[str, int] = {}
    for d in dem:
        for l in d.lignes:
            if l.statut == R.LIGNE_NON_POURVUE and l.motif_code:
                k = f"{l.motif_code} - {l.motif_libelle}"
                motifs[k] = motifs.get(k, 0) + 1
    return rendre(request, "indicateurs.html", db, user, onglet_nav="indicateurs",
                  debut=d1.date(), fin=(d2 - timedelta(days=1)).date(), nb_appels=appels,
                  nb_demandes=len(dem), nb_pourvues=sum(1 for d in dem if d.pourvue),
                  nb_personnes=sum(len(d.lignes_actives) for d in dem),
                  par_statut=sorted(par_statut.items()), motifs=sorted(motifs.items(), key=lambda x: -x[1]))


@router.get("/extraction/demandes-115")
def extraction_demandes(db: Session = Depends(get_db), user=Depends(utilisateur)):
    """Extraction brute des demandes 115 : une ligne par personne et par demande."""
    dem = db.scalars(_base_demandes(db, user).order_by(Demande.cree_le.desc())).all()
    col = ["Numéro de la demande", "Date de création", "Créateur", "Source / Appelant", "Priorité",
           "Statut demande", "Demande pourvue", "Date de clôture", "ID ménage", "ID personne", "Nom",
           "Prénom", "Sexe", "Date de naissance", "Demandeur principal", "Statut personne",
           "Structure", "Groupe de places", "Date d'entrée", "Nuits", "Date de fin",
           "Renouvellements", "Refus", "Code motif", "Motif", "Orientée vers", "Adresse", "Ville",
           "Code postal"]
    lignes = []
    for d in dem:
        for l in d.lignes:
            p = l.personne
            lignes.append([d.id, d.cree_le.strftime("%d/%m/%Y %H:%M"), d.createur.nom_complet, d.source,
                           d.priorite, d.statut, "Oui" if d.pourvue else "Non",
                           d.cloturee_le.strftime("%d/%m/%Y %H:%M") if d.cloturee_le else "",
                           d.menage_id, p.id, p.nom, p.prenom, p.sexe,
                           p.date_naissance.strftime("%d/%m/%Y") if p.date_naissance else "",
                           "Oui" if p.id == d.demandeur_principal_id else "Non",
                           l.statut if l.active else "Retirée de la demande",
                           l.structure.nom if l.structure else "", l.groupe.nom if l.groupe else "",
                           l.date_entree.strftime("%d/%m/%Y") if l.date_entree else "", l.nuits or "",
                           l.date_fin.strftime("%d/%m/%Y") if l.date_fin else "",
                           "Permanent" if l.renouv_perm else l.renouv_auto, l.refus_porteur,
                           l.motif_code, l.motif_libelle, d.orientee_vers, d.adresse, d.ville,
                           d.code_postal])
    return xlsx("Extraction brute demandes 115", col, lignes)


# ------------------------------------------------------------------ paramètres du cycle (test)

@router.get("/administration/cycle")
def cycle(request: Request, db: Session = Depends(get_db), user=Depends(utilisateur)):
    return rendre(request, "cycle.html", db, user, onglet_nav="administration",
                  decalage_h=int(decalage().total_seconds() // 3600))


@router.post("/administration/cycle")
def cycle_post(request: Request, action: str = Form(...), heure: int = Form(11),
               db: Session = Depends(get_db), user=Depends(utilisateur)):
    exiger(user, R.ADMIN_115, R.COORDINATEUR)
    t = user.territoire
    if action == "avancer":
        # On se place juste après le prochain changement de cycle.
        cible = S.borne_cycle(t) + timedelta(days=1, minutes=1)
        regler_decalage(decalage() + (cible - maintenant()))
        S.appliquer_cycles(db, t)
        flash(request, f"Horloge avancée au {maintenant():%d/%m/%Y %H:%M} : fin de cycle appliquée.")
    elif action == "reinitialiser":
        regler_decalage(timedelta())
        t.dernier_cycle = S.borne_cycle(t)
        db.commit()
        flash(request, "Horloge remise à l'heure réelle.")
    elif action == "heure" and 0 <= heure <= 23:
        t.heure_cycle = heure
        t.dernier_cycle = S.borne_cycle(t)
        db.commit()
        flash(request, f"Changement de cycle fixé à {heure} h.")
    return rediriger("/administration/cycle")
