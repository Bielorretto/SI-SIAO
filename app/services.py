"""Règles de gestion du 115 : cycle, actions du bloc Réponse, droits sur les boutons."""

import random
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import referentiels as R
from .horloge import aujourdhui, jour_cycle, maintenant
from .models import (Appel, Demande, GroupePlaces, LigneReponse, Menage, Personne, Territoire,
                     Trace, Transfert)


class ErreurMetier(Exception):
    """Erreur affichée à l'utilisateur (règle de gestion non respectée)."""


# ---------------------------------------------------------------- identifiants

def nouvel_id(db: Session, modele, chiffres: int) -> int:
    while True:
        i = random.randint(10 ** (chiffres - 1), 10 ** chiffres - 1)
        if db.get(modele, i) is None:
            return i


# ---------------------------------------------------------------- traçabilité

def tracer(db: Session, menage_id: int, user, profil: str, action: str, detail: str = ""):
    db.add(Trace(menage_id=menage_id, utilisateur=user.nom_complet,
                 profil=R.PROFILS.get(profil, profil), action=action, detail=detail[:300]))
    if action != "Consultation":
        m = db.get(Menage, menage_id)
        if m:
            m.maj_le, m.maj_par = maintenant(), user.nom_complet


# ---------------------------------------------------------------- cycle

def borne_cycle(t: Territoire, instant: datetime | None = None) -> datetime:
    """Début du cycle en cours (dernier passage à l'heure de changement de cycle)."""
    instant = instant or maintenant()
    b = instant.replace(hour=t.heure_cycle, minute=0, second=0)
    return b if instant >= b else b - timedelta(days=1)


def appliquer_cycles(db: Session, t: Territoire) -> None:
    """Joue les fins de cycle qui ne l'ont pas encore été (rattrapage si l'appli était arrêtée)."""
    borne = borne_cycle(t)
    if t.dernier_cycle is None:
        t.dernier_cycle = borne
        db.commit()
        return
    while t.dernier_cycle < borne:
        prochain = t.dernier_cycle + timedelta(days=1)
        fin_de_cycle(db, t, prochain)
        t.dernier_cycle = prochain
    db.commit()


def fin_de_cycle(db: Session, t: Territoire, instant: datetime) -> None:
    jour = instant.date()
    demandes = db.scalars(select(Demande).where(Demande.territoire_id == t.id,
                                                Demande.cloturee_le.is_(None))).all()
    for d in demandes:
        if not d.enregistree:
            if d.cree_le < instant:  # demande abandonnée en cours de création
                db.delete(d)
            continue
        if d.statut in (R.EN_ATTENTE, R.NON_POURVUE, R.EN_CREATION):
            # « Si la demande n'est pas traitée à la fin du cycle, celle-ci est clôturée. »
            _cloturer(d, instant)
        elif d.statut in (R.POURVUE, R.RENOUVELLEMENT):
            continue_, renouvelee = False, False
            for l in d.lignes_actives:
                if l.statut != R.LIGNE_POURVUE:
                    continue
                if l.date_fin and l.date_fin <= jour:
                    if l.renouv_perm or l.renouv_auto > 0:
                        l.date_fin = l.date_fin + timedelta(days=l.nuits or 1)
                        if not l.renouv_perm:
                            l.renouv_auto -= 1
                        l.nb_renouvellements += 1
                        renouvelee = continue_ = True
                    else:  # départ automatique après la dernière nuitée
                        l.statut, l.date_fin_pec, l.motif_code = R.LIGNE_TERMINEE, l.date_fin, "M85"
                else:
                    continue_ = True
            if not continue_:
                _cloturer(d, instant)
            elif renouvelee:
                d.statut = R.RENOUVELLEMENT
            else:
                d.statut = R.POURVUE


def _cloturer(d: Demande, instant: datetime | None = None):
    d.cloturee_le = instant or maintenant()
    if d.statut not in (R.FIN_PECA, R.ORIENTEE_VERS):  # ces statuts restent visibles une fois clos
        d.statut = R.CLOTUREE


# ---------------------------------------------------------------- appel

def appel_en_cours(db: Session, user_id: int) -> Appel | None:
    return db.scalar(select(Appel).where(Appel.utilisateur_id == user_id, Appel.fin.is_(None))
                     .order_by(Appel.id.desc()))


def appel_a_qualifier(db: Session, user_id: int) -> Appel | None:
    return db.scalar(select(Appel).where(Appel.utilisateur_id == user_id,
                                         Appel.fin.is_not(None), Appel.qualifie.is_(False))
                     .order_by(Appel.id.desc()))


# ---------------------------------------------------------------- demandes

def creer_demande(db: Session, menage: Menage, user, appel: Appel | None) -> Demande:
    if appel is None:
        raise ErreurMetier("La demande d'hébergement d'urgence ne peut être réalisée que "
                           "lorsqu'un appel est en cours.")
    d = Demande(id=nouvel_id(db, Demande, 9), menage_id=menage.id,
                territoire_id=user.territoire_id, appel_id=appel.id, createur_id=user.id,
                cree_le=appel.debut if appel.saisie_indirecte else maintenant(),
                demandeur_principal_id=menage.contact_principal_id or menage.personnes[0].id,
                typologie_sous_ensemble=menage.typologie, animal=menage.animal,
                animaux=dict(menage.animaux or {}))
    for p in menage.vivants:
        d.lignes.append(LigneReponse(personne_id=p.id))
    appel.menage_id = menage.id
    db.add(d)
    return d


def boutons(d: Demande, profil: str) -> dict[str, str]:
    """État de chaque bouton du bloc Réponse : 'principal', 'actif' ou 'inactif'.

    D'après l'article « Gestion d'une demande d'hébergement 115 : les actions disponibles »
    et ses captures (écoutant / administrateur fonctionnel ou coordinateur).
    """
    admin = profil in R.PROFILS_ADMIN
    b = {k: "inactif" for k in ("Delta", "Fin PECA", "Transfert", "Créer une demande insertion",
                                "Orienter vers", "Supprimer", "Modifier la demande",
                                "En attente", "Réponse négative", "Orientation")}
    if d.cloturee:
        if admin:
            b["Supprimer"] = b["Modifier la demande"] = "actif"
        return b
    b["Créer une demande insertion"] = b["Orienter vers"] = "actif"
    if admin:
        b["Modifier la demande"] = "actif"
    if d.nuit_passee:
        b["Fin PECA"] = b["Transfert"] = "actif"
    else:
        # Les orientations peuvent être modifiées plusieurs fois au cours d'un même cycle.
        b["Réponse négative"] = b["Orientation"] = "principal"
        if d.statut != R.EN_ATTENTE:
            b["En attente"] = "principal"
    if not admin:
        b.pop("Modifier la demande")
    return b


def _verifier_chevauchement(db: Session, l: LigneReponse, debut: date, fin: date):
    autres = db.scalars(select(LigneReponse).join(Demande).where(
        LigneReponse.personne_id == l.personne_id, LigneReponse.id != l.id,
        LigneReponse.statut == R.LIGNE_POURVUE, LigneReponse.active.is_(True),
        Demande.cloturee_le.is_(None))).all()
    for a in autres:
        if a.date_entree and a.date_fin and a.date_entree < fin and debut < a.date_fin:
            raise ErreurMetier(
                f"Chevauchement de dates pour {l.personne.nom_affiche} avec la demande "
                f"N° {a.demande_id} ({a.date_entree:%d/%m/%Y} – {a.date_fin:%d/%m/%Y}).")


def _lignes_choisies(d: Demande, ids: list[int]) -> list[LigneReponse]:
    if d.reponse_identique:
        return d.lignes_actives
    choisies = [l for l in d.lignes_actives if l.personne_id in ids]
    if not choisies:
        raise ErreurMetier("Sélectionnez au moins une personne.")
    return choisies


def statut_global(d: Demande) -> None:
    """Recalcule le statut de la demande à partir des réponses par personne."""
    st = [l.statut for l in d.lignes_actives]
    if R.LIGNE_POURVUE in st:
        d.pourvue = True
        if d.statut not in (R.POURVUE, R.RENOUVELLEMENT):
            d.statut = R.POURVUE
    elif st and all(s == R.LIGNE_NON_POURVUE for s in st):
        d.statut = R.NON_POURVUE
    elif d.statut == R.EN_CREATION:
        d.statut = R.EN_ATTENTE


def action_orientation(db: Session, d: Demande, lignes: list[dict]):
    if not lignes:
        raise ErreurMetier("Aucun groupe de places sélectionné : cliquez sur « Orientation ».")
    besoins: dict[int, int] = {}
    for row in lignes:
        l = next((x for x in d.lignes_actives if x.personne_id == row["personne_id"]), None)
        if l and (l.groupe_id != row["groupe_id"] or l.statut != R.LIGNE_POURVUE):
            besoins[row["groupe_id"]] = besoins.get(row["groupe_id"], 0) + 1
    for gid, n in besoins.items():
        g = db.get(GroupePlaces, gid)
        if g is None or not g.actif or not g.valide or g.immobilise:
            raise ErreurMetier("Le groupe de places choisi n'est plus ouvert à l'orientation.")
        if not g.variable and g.places_libres < n:
            raise ErreurMetier(f"Plus assez de places libres sur « {g.nom} » "
                               f"({g.places_libres} libre(s) pour {n} personne(s)).")
    for row in lignes:
        l = next((x for x in d.lignes_actives if x.personne_id == row["personne_id"]), None)
        if l is None:
            continue
        g = db.get(GroupePlaces, row["groupe_id"])
        debut, nuits = row["date_entree"], max(int(row["nuits"] or 1), 1)
        fin = debut + timedelta(days=nuits)
        _verifier_chevauchement(db, l, debut, fin)
        l.statut, l.groupe_id, l.structure_id = R.LIGNE_POURVUE, g.id, g.structure_id
        l.date_entree, l.nuits, l.date_fin = debut, nuits, fin
        l.renouv_perm = bool(row.get("renouv_perm"))
        l.renouv_auto = 0 if l.renouv_perm else int(row.get("renouv_auto") or 0)
        l.participation = int(row.get("participation") or 0)
        l.refus_porteur = l.motif_code = ""
    d.date_reponse = aujourdhui()
    statut_global(d)


def action_reponse_negative(d: Demande, lignes: list[dict]):
    if not lignes:
        raise ErreurMetier("Renseignez le refus et le motif.")
    for row in lignes:
        l = next((x for x in d.lignes_actives if x.personne_id == row["personne_id"]), None)
        if l is None:
            continue
        if row["porteur"] not in ("115", "Usager") or row["motif"] not in R.MOTIFS:
            raise ErreurMetier("Les champs Refus et Motif sont obligatoires.")
        l.statut, l.refus_porteur, l.motif_code = R.LIGNE_NON_POURVUE, row["porteur"], row["motif"]
        l.commentaire = row.get("commentaire", "")[:250]
        l.groupe_id = l.structure_id = l.date_entree = l.date_fin = l.nuits = None
    d.date_reponse = aujourdhui()
    statut_global(d)


def action_en_attente(d: Demande):
    for l in d.lignes_actives:
        if l.statut != R.LIGNE_POURVUE:
            l.statut = R.LIGNE_EN_ATTENTE
    d.statut = R.EN_ATTENTE


def action_fin_peca(d: Demande, lignes: list[dict]):
    if not d.nuit_passee:
        raise ErreurMetier("La Fin PECA n'est possible qu'après au moins une nuitée dans la structure.")
    for row in lignes:
        l = next((x for x in d.lignes_actives if x.personne_id == row["personne_id"]), None)
        if l is None or l.statut != R.LIGNE_POURVUE:
            continue
        if not row.get("date") or row.get("motif") not in dict(R.MOTIFS_FIN_PEC):
            raise ErreurMetier("La date de fin de prise en charge et le motif sont obligatoires.")
        l.statut, l.date_fin_pec, l.motif_code = R.LIGNE_FIN_PECA, row["date"], row["motif"]
    if not any(l.statut == R.LIGNE_POURVUE for l in d.lignes_actives):
        d.statut = R.FIN_PECA
        _cloturer(d)


def action_orienter_vers(d: Demande, texte: str, commentaire: str):
    if not texte.strip():
        raise ErreurMetier("Le champ « Orientée vers » est obligatoire.")
    d.orientee_vers, d.commentaire_reponse = texte.strip()[:250], commentaire[:250]
    for l in d.lignes_actives:
        l.statut = R.LIGNE_ORIENTEE_VERS
    d.statut, d.pourvue, d.date_reponse = R.ORIENTEE_VERS, True, aujourdhui()
    _cloturer(d)


def action_transfert(db: Session, d: Demande, groupe_id: int, user):
    if not d.nuit_passee:
        raise ErreurMetier("Le transfert n'est possible qu'après au moins une nuitée dans la structure.")
    g = db.get(GroupePlaces, groupe_id)
    if g is None or not g.orientable:
        raise ErreurMetier("Ce groupe de places n'est pas disponible.")
    ancienne = d.structure.nom if d.structure else ""
    for l in d.lignes_actives:
        if l.statut == R.LIGNE_POURVUE:
            l.groupe_id, l.structure_id, l.date_entree = g.id, g.structure_id, jour_cycle(d.territoire.heure_cycle)
    d.transferts.append(Transfert(de_structure=ancienne, vers_structure=g.structure.nom,
                                  auteur=user.nom_complet))


def retirer_de_demande(d: Demande, personne_id: int):
    for l in d.lignes:
        if l.personne_id == personne_id:
            l.active = False


def dupliquer(db: Session, d: Demande, user, appel: Appel | None) -> Demande:
    n = creer_demande(db, d.menage, user, appel)
    for champ in ("source", "priorite", "animal", "animaux", "adresse", "ville", "code_postal",
                  "code_epci", "commentaire", "typologie_sous_ensemble", "demandeur_principal_id"):
        setattr(n, champ, getattr(d, champ))
    ids = {l.personne_id for l in d.lignes_actives}
    n.lignes = [l for l in n.lignes if l.personne_id in ids] or n.lignes
    return n


# ---------------------------------------------------------------- ménages

def creer_personne(db: Session, menage: Menage | None, **champs) -> Personne:
    if menage is None:
        menage = Menage(id=nouvel_id(db, Menage, 8), typologie="Personne seule")
        db.add(menage)
        db.flush()
    p = Personne(id=nouvel_id(db, Personne, 8), menage_id=menage.id, **champs)
    db.add(p)
    db.flush()
    if not menage.contact_principal_id:
        menage.contact_principal_id = p.id
    return p


def retirer_du_menage(db: Session, p: Personne) -> Menage:
    """Retirer une personne la déplace dans un nouveau ménage dont elle est seule membre."""
    actives = [d for d in p.menage.demandes if not d.cloturee and
               any(l.personne_id == p.id and l.active for l in d.lignes) and
               any(l.personne_id != p.id and l.active for l in d.lignes)]
    if actives:
        raise ErreurMetier("Une personne ne peut être retirée du ménage que si elle ne partage "
                           "plus de demande active avec d'autres personnes du ménage.")
    ancien = p.menage
    nouveau = Menage(id=nouvel_id(db, Menage, 8), typologie="Personne seule",
                     contact_principal_id=p.id)
    db.add(nouveau)
    db.flush()
    p.menage_id = nouveau.id
    if ancien.contact_principal_id == p.id:
        reste = [x for x in ancien.personnes if x.id != p.id]
        ancien.contact_principal_id = reste[0].id if reste else None
    return nouveau


def ajouter_au_menage(db: Session, menage: Menage, p: Personne):
    if p.menage_id == menage.id:
        return
    if len(p.menage.personnes) > 1:
        raise ErreurMetier("La personne doit être seule dans son ménage pour être ajoutée à un "
                           "autre ménage : retirez-la d'abord de son ménage actuel.")
    ancien = p.menage
    p.menage_id = menage.id
    db.flush()
    if not ancien.personnes and not ancien.demandes:
        db.delete(ancien)
