"""Mode MIKI : file d'attente des pré-dossiers de l'assistant vocal du 115 (propre à la copie).

MIKI décroche, recueille la situation et enregistre l'appel (la trace existe dans le SI SIAO).
Il ne crée ni fiche ni demande : c'est l'écoutant qui décide. Quand il joint la personne, un clic
ouvre un appel sortant et crée la fiche ménage et la demande 115, pré-remplies ; l'écoutant
vérifie et choisit la réponse sur l'écran habituel de la demande.

Ordre de la file : les dossiers prioritaires (urgence vitale, grossesse, mineur, handicap, autre
vulnérabilité justifiée) passent devant tous les autres. Dans chaque groupe, l'ordre est
l'ancienneté depuis le premier appel ; les urgences vitales sont en tête des prioritaires.
Rappeler ne fait jamais perdre sa place : un nouvel appel du même numéro complète le dossier.
"""

import re
import unicodedata
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import referentiels as R
from . import services as S
from .horloge import maintenant
from .models import (Appel, Demande, DossierMiki, Menage, Note, Personne, Reglage, Utilisateur,
                     _date_iso)
from .services import ErreurMetier

MIKI_PRENOM, MIKI_NOM, PROFIL_MIKI = "MIKI", "(assistant vocal)", "MIKI"

# Informations qu'un appel à MIKI peut apporter (voir enregistrer_appel).
CHAMPS_APPEL = ("source", "personnes", "a_verifier", "animal", "animaux", "adresse", "ville",
                "code_postal", "langue", "niveau_francais", "interprete", "urgence_detail",
                "autre_vulnerabilite", "resume", "transcription")


# ---------------------------------------------------------------- activation (avant / après)

def actif(db: Session, territoire_id: int) -> bool:
    """Mode MIKI activé sur le territoire (activé par défaut)."""
    r = db.get(Reglage, territoire_id)
    return True if r is None else r.miki_actif


def activer(db: Session, territoire_id: int, valeur: bool) -> None:
    """Interrupteur de démonstration. Désactivé, la copie redevient le SI SIAO d'aujourd'hui :
    pas de file, pas de bandeau, appels de MIKI masqués, MIKI ne décroche plus. Rien n'est
    supprimé : en réactivant, tout réapparaît tel quel."""
    r = db.get(Reglage, territoire_id)
    if r is None:
        r = Reglage(territoire_id=territoire_id)
        db.add(r)
    r.miki_actif = valeur


def ids_utilisateurs_miki():
    """Sous-requête : comptes MIKI (pour masquer ses appels quand le mode est désactivé)."""
    return select(Utilisateur.id).where(Utilisateur.prenom == MIKI_PRENOM, Utilisateur.nom == MIKI_NOM)


# ---------------------------------------------------------------- utilisateur MIKI

def est_miki(u: Utilisateur) -> bool:
    return u.prenom == MIKI_PRENOM and u.nom == MIKI_NOM


def utilisateur_miki(db: Session, territoire_id: int) -> Utilisateur:
    """Compte au nom duquel MIKI enregistre ses appels (« Écoutant : MIKI (assistant vocal) »).
    Il n'apparaît pas sur la page de connexion."""
    u = db.scalar(select(Utilisateur).where(Utilisateur.prenom == MIKI_PRENOM,
                                            Utilisateur.nom == MIKI_NOM,
                                            Utilisateur.territoire_id == territoire_id))
    if u is None:
        u = Utilisateur(prenom=MIKI_PRENOM, nom=MIKI_NOM, territoire_id=territoire_id,
                        profils=[PROFIL_MIKI])
        db.add(u)
        db.flush()
    return u


# ---------------------------------------------------------------- outils

def normaliser_tel(t: str) -> str:
    chiffres = re.sub(r"\D", "", t or "")
    if chiffres.startswith("33") and len(chiffres) == 11:
        chiffres = "0" + chiffres[2:]
    return chiffres[:20]


def _horodater(d: DossierMiki, auteur: str, texte: str, quand: datetime | None = None):
    # Réaffectation (et non append) : SQLAlchemy ne détecte pas la modification d'une liste JSON.
    d.historique = (d.historique or []) + [
        {"date": (quand or maintenant()).strftime("%d/%m/%Y %H:%M"), "auteur": auteur, "texte": texte}]


def _sans_accent(s: str) -> str:
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().upper().strip()


def _liberer(d: DossierMiki):
    d.pris_par_id, d.pris_le = None, None


def _exiger_ouvert(d: DossierMiki):
    if d.statut != R.MIKI_A_RAPPELER:
        raise ErreurMetier("Ce pré-dossier n'est plus dans la file d'attente.")


def _exiger_pris_par(d: DossierMiki, user):
    if not (d.verrou_actif and d.pris_par_id == user.id):
        raise ErreurMetier("Prenez d'abord le dossier en charge.")


# ---------------------------------------------------------------- appels reçus par MIKI

def enregistrer_appel(db: Session, territoire_id: int, donnees: dict,
                      quand: datetime | None = None, duree_minutes: int = 4,
                      forcer: bool = False) -> DossierMiki:
    """Enregistre un appel traité par MIKI : trace d'appel qualifiée + pré-dossier.

    Si un pré-dossier ouvert existe déjà pour ce numéro, il est complété (nombre d'appels,
    dernières informations) et garde son ancienneté. Point d'entrée prévu pour brancher MIKI.
    Mode désactivé : MIKI ne décroche pas (forcer=True réservé au jeu de données de test).
    """
    if not forcer and not actif(db, territoire_id):
        raise ErreurMetier("Le mode MIKI est désactivé : MIKI ne décroche pas.")
    quand = quand or maintenant()
    miki = utilisateur_miki(db, territoire_id)
    source = donnees.get("source") if donnees.get("source") in R.SOURCES else "Usager"
    appel = Appel(utilisateur_id=miki.id, territoire_id=territoire_id,
                  debut=quand - timedelta(minutes=duree_minutes), fin=quand,
                  type_appel="Appel entrant", type_contact=R.MIKI_CONTACT_PAR_SOURCE[source],
                  motifs=["Demande d'hébergement"], qualifie=True)
    db.add(appel)
    db.flush()

    tel = normaliser_tel(donnees.get("telephone", ""))
    d = None
    if tel:
        d = db.scalar(select(DossierMiki).where(DossierMiki.territoire_id == territoire_id,
                                                DossierMiki.statut == R.MIKI_A_RAPPELER,
                                                DossierMiki.telephone == tel))
    if d is None:
        d = DossierMiki(territoire_id=territoire_id, telephone=tel, premier_appel=quand,
                        nb_appels=0, appels_ids=[], historique=[])
        db.add(d)
        texte = "Premier appel : pré-dossier créé"
    else:
        texte = "Nouvel appel : dossier complété, ancienneté conservée"
    d.nb_appels += 1
    d.dernier_appel = quand
    d.appels_ids = (d.appels_ids or []) + [appel.id]
    for champ in CHAMPS_APPEL:
        v = donnees.get(champ)
        if v not in (None, "", [], {}):
            setattr(d, champ, v)
    if donnees.get("source"):
        d.source = source
    if d.niveau_francais not in R.MIKI_NIVEAUX_FRANCAIS:
        d.niveau_francais = ""
    if donnees.get("urgence_vitale"):
        d.urgence_vitale = True
    if d.menage_id:
        appel.menage_id = d.menage_id
    db.flush()
    _horodater(d, f"{MIKI_PRENOM} {MIKI_NOM}", texte, quand)
    return d


# ---------------------------------------------------------------- file d'attente

def synchroniser(db: Session, territoire_id: int) -> None:
    """Suit les demandes créées depuis la file : enregistrée → dossier transmis ;
    supprimée avant enregistrement (fin de cycle) → dossier remis dans la file."""
    en_saisie = db.scalars(select(DossierMiki).where(DossierMiki.territoire_id == territoire_id,
                                                     DossierMiki.statut == R.MIKI_A_RAPPELER,
                                                     DossierMiki.demande_id.is_not(None))).all()
    for d in en_saisie:
        dem = db.get(Demande, d.demande_id)
        if dem is None:
            _horodater(d, "SI SIAO", f"Demande 115 N° {d.demande_id} abandonnée avant son "
                                     "enregistrement : dossier remis dans la file")
            d.demande_id = None
            _liberer(d)
        elif dem.enregistree:
            _transmis(d, dem)
    if en_saisie:
        db.commit()


def _transmis(d: DossierMiki, dem: Demande):
    d.statut = R.MIKI_TRANSMIS
    _liberer(d)
    _horodater(d, dem.createur.nom_complet,
               f"Demande 115 N° {dem.id} enregistrée : dossier transmis au SI SIAO")


def apres_enregistrement(db: Session, dem: Demande) -> None:
    """Appelé au premier « Enregistrer la demande » : le dossier sort de la file."""
    d = db.scalar(select(DossierMiki).where(DossierMiki.demande_id == dem.id,
                                            DossierMiki.statut == R.MIKI_A_RAPPELER))
    if d:
        _transmis(d, dem)


def dossier_de_demande(db: Session, demande_id: int) -> DossierMiki | None:
    return db.scalar(select(DossierMiki).where(DossierMiki.demande_id == demande_id))


def file_attente(db: Session, user, langue: str = "") -> dict:
    synchroniser(db, user.territoire_id)
    ouverts = db.scalars(select(DossierMiki).where(DossierMiki.territoire_id == user.territoire_id,
                                                   DossierMiki.statut == R.MIKI_A_RAPPELER)
                         .order_by(DossierMiki.premier_appel)).all()
    langues = sorted({d.langue for d in ouverts if d.langue})
    if langue:
        ouverts = [d for d in ouverts if d.langue == langue]
    prioritaires = sorted((d for d in ouverts if d.prioritaire),
                          key=lambda d: (not d.est_urgence, d.premier_appel))
    standard = [d for d in ouverts if not d.prioritaire]
    return {"prioritaires": prioritaires, "standard": standard, "langues": langues,
            "langue": langue, "total": len(prioritaires) + len(standard)}


# ---------------------------------------------------------------- actions de l'écoutant

def prendre(d: DossierMiki, user):
    _exiger_ouvert(d)
    if d.verrou_actif and d.pris_par_id != user.id:
        raise ErreurMetier(f"Ce dossier est déjà pris en charge par {d.pris_par.nom_complet} "
                           f"depuis {d.pris_le:%H:%M}.")
    d.pris_par_id, d.pris_le = user.id, maintenant()
    _horodater(d, user.nom_complet, "Pris en charge pour rappel")


def liberer(d: DossierMiki, user):
    _exiger_ouvert(d)
    if d.pris_par_id != user.id and user.profil not in R.PROFILS_ADMIN:
        raise ErreurMetier("Seul l'écoutant qui a pris le dossier, ou un coordinateur, peut le libérer.")
    if d.saisie_en_cours:
        raise ErreurMetier("Une demande 115 est en cours de saisie pour ce dossier : "
                           "enregistrez-la, ou elle sera abandonnée à la fin du cycle.")
    _liberer(d)
    _horodater(d, user.nom_complet, "Dossier remis dans la file")


def injoignable(d: DossierMiki, user):
    _exiger_ouvert(d)
    _exiger_pris_par(d, user)
    if d.saisie_en_cours:
        raise ErreurMetier("La personne a été jointe : une demande 115 est en cours de saisie.")
    d.essais += 1
    d.dernier_essai = maintenant()
    _liberer(d)
    _horodater(d, user.nom_complet, f"Injoignable (essai n° {d.essais}) : le dossier reste dans "
                                    "la file avec son ancienneté")


def clore(d: DossierMiki, user, motif: str, commentaire: str = ""):
    _exiger_ouvert(d)
    if d.verrou_actif and d.pris_par_id != user.id:
        raise ErreurMetier(f"Ce dossier est pris en charge par {d.pris_par.nom_complet}.")
    if d.saisie_en_cours:
        raise ErreurMetier("Une demande 115 est en cours de saisie pour ce dossier.")
    if motif not in R.MIKI_MOTIFS_CLOTURE:
        raise ErreurMetier("Le motif de clôture est obligatoire.")
    d.statut, d.clos_le = R.MIKI_CLOS, maintenant()
    d.motif_cloture, d.commentaire_cloture = motif, commentaire.strip()[:250]
    _liberer(d)
    _horodater(d, user.nom_complet, f"Dossier clos : {motif}" + (f" ({d.commentaire_cloture})"
                                                                 if d.commentaire_cloture else ""))


def corriger_priorite(d: DossierMiki, user, choix: str, motif: str):
    """Le coordinateur corrige le classement proposé par MIKI (correction tracée)."""
    _exiger_ouvert(d)
    if choix not in ("", "prioritaire", "standard"):
        raise ErreurMetier("Classement inconnu.")
    if choix and not motif.strip():
        raise ErreurMetier("Indiquez le motif de la correction.")
    d.priorite_forcee = choix
    texte = {"": "Classement automatique rétabli (selon les situations déclarées)",
             "prioritaire": "Classé prioritaire par le coordinateur",
             "standard": "Retiré des prioritaires par le coordinateur"}[choix]
    _horodater(d, user.nom_complet, texte + (f" : {motif.strip()[:200]}" if choix else ""))


# ---------------------------------------------------------------- fiches existantes

def fiches_proches(db: Session, d: DossierMiki) -> list[tuple[Menage, Personne, str]]:
    """Fiches du SI SIAO qui pourraient correspondre au demandeur (MIKI ne fusionne jamais)."""
    from .routes.menages import phonetique  # recherche phonétique de l'écran de recherche

    res: dict[int, tuple[Menage, Personne, str]] = {}
    if d.menage_id and (m := db.get(Menage, d.menage_id)) and m.personnes:
        res[m.id] = (m, m.personnes[0], "fiche déjà créée depuis ce pré-dossier")
    p = d.principal
    if d.telephone:
        for x in db.scalars(select(Personne).where(Personne.telephone == d.telephone,
                                                   Personne.decede.is_(False))):
            res.setdefault(x.menage_id, (x.menage, x, "même numéro de téléphone"))
    nom, prenom, dn = p.get("nom", ""), p.get("prenom", ""), _date_iso(p.get("date_naissance"))
    if nom:
        cle = phonetique(nom)
        for x in db.scalars(select(Personne).where(Personne.decede.is_(False))):
            if phonetique(x.nom) != cle:
                continue
            if dn and x.date_naissance == dn:
                res.setdefault(x.menage_id, (x.menage, x, "même nom et même date de naissance"))
            elif prenom and phonetique(x.prenom) == phonetique(prenom):
                res.setdefault(x.menage_id, (x.menage, x, "nom et prénom proches"))
    return list(res.values())[:5]


# ---------------------------------------------------------------- joint : fiche + demande

def typologie(d: DossierMiki) -> str:
    adultes = [p for p in d.membres if not (p["age"] is not None and p["age"] < 18)]
    n_min = len(d.membres) - len(adultes)
    if not adultes:
        return "Mineur isolé"
    if len(adultes) == 1:
        if not n_min:
            return "Personne seule"
        return "Femme seule avec enfant(s)" if adultes[0].get("sexe") == "Femme" else "Homme seul avec enfant(s)"
    if len(adultes) == 2:
        return "Couple avec enfant(s)" if n_min else "Couple sans enfant"
    return "Groupe d'adultes avec enfant(s)" if n_min else "Groupe d'adultes sans enfant"


def _champs_personne(p: dict, d: DossierMiki, principal: bool) -> dict:
    dn, annee_seule = _date_iso(p.get("date_naissance")), False
    if not dn and str(p.get("annee_naissance") or "").isdigit():
        dn, annee_seule = date(int(p["annee_naissance"]), 1, 1), True
    mineur = p["age"] is not None and p["age"] < 18
    seul_mineurs = all(x["age"] is not None and x["age"] < 18 for x in d.membres)
    return dict(nom=(p.get("nom") or "").strip().upper(), prenom=(p.get("prenom") or "").strip().capitalize(),
                sexe=p.get("sexe") if p.get("sexe") in R.SEXES else "", date_naissance=dn,
                annee_naissance_seule=annee_seule, telephone=d.telephone if principal else "",
                enceinte=bool(p.get("enceinte")), date_terme=_date_iso(p.get("date_terme")),
                pmr=bool(p.get("pmr")),
                situation_familiale=("Enfant mineur isolé" if seul_mineurs else "Enfant mineur en famille")
                if mineur else "Non renseignée")


def _meme_personne(x: Personne, p: dict) -> bool:
    if _sans_accent(x.nom) == _sans_accent(p.get("nom")) and _sans_accent(x.prenom) == _sans_accent(p.get("prenom")):
        return True
    dn = _date_iso(p.get("date_naissance"))
    return bool(dn) and x.date_naissance == dn and _sans_accent(x.prenom) == _sans_accent(p.get("prenom"))


def _texte_note(d: DossierMiki) -> str:
    lignes = [f"Pré-dossier MIKI {d.numero} : {d.nb_appels} appel(s) entre le "
              f"{d.premier_appel:%d/%m/%Y %H:%M} et le {d.dernier_appel:%d/%m/%Y %H:%M}.",
              f"Langue : {d.langue_detail}"]
    if d.motifs:
        lignes.append("Situations prioritaires déclarées : " + " ; ".join(d.motifs))
    if d.urgence_detail:
        lignes.append(f"Urgence vitale : {d.urgence_detail}")
    for p in d.membres:
        if p.get("handicap"):
            lignes.append(f"Handicap de {p.get('prenom', '')} : {p['handicap']}")
    if d.resume:
        lignes += ["", f"Résumé : {d.resume}"]
    if d.transcription:
        lignes += ["", "Transcription :", d.transcription[:4000]]
    return "\n".join(lignes)


def _commentaire(d: DossierMiki) -> str:
    parts = [f"MIKI {d.numero}", f"Langue : {d.langue_detail}"]
    if d.motifs:
        parts.append("Prioritaire : " + ", ".join(d.motifs))
    if d.resume:
        parts.append(d.resume)
    txt = " · ".join(parts)
    return txt if len(txt) <= 250 else txt[:249] + "…"


def transmettre(db: Session, d: DossierMiki, user, cible: str) -> Demande:
    """« Joint » : ouvre un appel sortant et crée (ou complète) la fiche ménage et la demande 115,
    pré-remplies. La demande reste « En création » : l'écoutant vérifie puis l'enregistre."""
    _exiger_ouvert(d)
    _exiger_pris_par(d, user)
    if d.saisie_en_cours:
        raise ErreurMetier(f"La demande 115 N° {d.demande_id} est déjà en cours de saisie.")
    if not d.personnes:
        raise ErreurMetier("Le pré-dossier ne contient aucune personne.")
    if cible != "nouveau" and not cible.isdigit():
        raise ErreurMetier("Choisissez une fiche existante, ou « créer un nouveau ménage ».")
    if S.appel_a_qualifier(db, user.id):
        raise ErreurMetier("Qualifiez d'abord l'appel précédent.")
    if S.appel_en_cours(db, user.id):
        raise ErreurMetier("Un appel est déjà en cours : raccrochez-le avant de rappeler une "
                           "personne de la file MIKI.")

    appel = Appel(utilisateur_id=user.id, territoire_id=user.territoire_id, type_appel="Appel sortant",
                  type_contact="Particulier", motifs=["Demande d'hébergement"])
    db.add(appel)
    db.flush()

    ids: list[int] = []
    if cible == "nouveau":
        menage = None
        for i, p in enumerate(d.membres):
            pers = S.creer_personne(db, menage, **_champs_personne(p, d, principal=i == 0))
            menage = db.get(Menage, pers.menage_id)
            ids.append(pers.id)
        menage.typologie = typologie(d)
        S.tracer(db, menage.id, user, user.profil, "Création",
                 f"Création du ménage à partir du pré-dossier MIKI {d.numero}")
    else:
        menage = db.get(Menage, int(cible))
        if menage is None:
            raise ErreurMetier("Ménage introuvable.")
        for i, p in enumerate(d.membres):
            x = next((x for x in menage.vivants if _meme_personne(x, p)), None)
            if x is None:
                x = S.creer_personne(db, menage, **_champs_personne(p, d, principal=i == 0))
            else:  # on complète sans jamais effacer
                if i == 0 and d.telephone and not x.telephone:
                    x.telephone = d.telephone
                if p.get("enceinte"):
                    x.enceinte = True
                    x.date_terme = _date_iso(p.get("date_terme")) or x.date_terme
                if p.get("pmr"):
                    x.pmr = True
            ids.append(x.id)
        S.tracer(db, menage.id, user, user.profil, "Modification",
                 f"Fiche complétée à partir du pré-dossier MIKI {d.numero}")
    if d.animal in ("Oui", "Non"):
        menage.animal, menage.animaux = d.animal, dict(d.animaux or {}) if d.animal == "Oui" else {}
    db.add(Note(menage_id=menage.id, auteur=f"{MIKI_PRENOM} {MIKI_NOM}", profil="Assistant vocal MIKI",
                texte=_texte_note(d)))
    db.flush()
    db.expire(menage, ["personnes"])

    dem = S.creer_demande(db, menage, user, appel)
    dem.lignes = [l for l in dem.lignes if l.personne_id in ids] or dem.lignes
    dem.demandeur_principal_id = ids[0]
    dem.source = d.source if d.source in R.SOURCES else "Usager"
    dem.priorite = R.MIKI_PRIORITE_SIAO[d.groupe]
    dem.adresse, dem.ville, dem.code_postal = d.adresse, d.ville, (d.code_postal or "")[:5]
    dem.animal, dem.animaux = menage.animal, dict(menage.animaux or {})
    dem.typologie_sous_ensemble = typologie(d)
    dem.commentaire = _commentaire(d)
    for aid in d.appels_ids or []:  # les appels reçus par MIKI sont rattachés au ménage
        a = db.get(Appel, aid)
        if a and a.menage_id is None:
            a.menage_id = menage.id
    d.demande_id, d.menage_id = dem.id, menage.id
    S.tracer(db, menage.id, user, user.profil, "Création",
             f"Demande d'hébergement 115 N° {dem.id} en création (pré-dossier MIKI {d.numero})")
    _horodater(d, user.nom_complet, f"Personne jointe : fiche ménage {menage.id} et demande 115 "
                                    f"N° {dem.id} créées, en cours de saisie")
    return dem


# ---------------------------------------------------------------- branchement de l'assistant vocal

def places_compatibles(db: Session, territoire_id: int, taille: int, pmr: bool, animal: bool) -> int:
    """Groupes de places 115 orientables ce soir pour ce ménage (nombre de groupes, pas de places)."""
    # shortcut: ni public (femmes, familles) ni type de place, dont les listes sont [APPROX] ; à ajouter avec les vraies listes.
    from .models import GroupePlaces, Structure
    stmt = (select(GroupePlaces).join(Structure)
            .where(Structure.territoire_id == territoire_id, Structure.actif.is_(True),
                   GroupePlaces.type_groupe == "115"))
    if pmr:
        stmt = stmt.where(GroupePlaces.pmr.is_(True))
    if animal:
        stmt = stmt.where(Structure.accepte_animaux.is_(True))
    return sum(1 for gp in db.scalars(stmt)
               if gp.orientable and (gp.variable or gp.places_libres >= max(taille, 1)))


def places_pour_profil(db: Session, territoire_id: int, profil: dict) -> dict:
    """Réponse à MIKI pendant l'appel : y a-t-il des places pour ce ménage ? (profil tenu par le penseur)"""
    entier = lambda v: int(v) if isinstance(v, (int, float)) and 0 <= v < 50 else 0
    ages = profil.get("ages_enfants") if isinstance(profil.get("ages_enfants"), list) else []
    adultes, enfants = entier(profil.get("adultes")), max(entier(profil.get("enfants")), len(ages))
    n = places_compatibles(db, territoire_id, adultes + enfants, profil.get("pmr") is True,
                           profil.get("animal") is True)
    texte = f"{adultes} adulte{'s' if adultes > 1 else ''}" if adultes else "—"
    texte += f" + {enfants} enfant{'s' if enfants > 1 else ''}" if enfants else ""
    return {"disponible": n > 0, "profil": texte, "places": n}


def _texte(v, n: int = 250):
    return v.strip()[:n] if isinstance(v, str) else None


def nettoyer_appel(brut: dict) -> dict:
    """Données envoyées par l'assistant vocal (JSON non fiable) → champs attendus par enregistrer_appel."""
    personnes = []
    for p in brut.get("personnes") if isinstance(brut.get("personnes"), list) else []:
        if isinstance(p, dict):
            q = {k: _texte(p.get(k), 80) for k in ("nom", "prenom", "sexe", "date_naissance",
                                                   "annee_naissance", "date_terme", "handicap")}
            q.update({k: True for k in ("enceinte", "pmr") if p.get(k) is True})
            personnes.append({k: v for k, v in q.items() if v not in (None, "")})
    d = {k: _texte(brut.get(k)) for k in ("telephone", "source", "adresse", "ville", "langue",
                                          "niveau_francais", "urgence_detail", "autre_vulnerabilite")}
    d["code_postal"] = (_texte(brut.get("code_postal")) or "")[:5]
    d["animal"] = brut.get("animal") if brut.get("animal") in ("Oui", "Non") else None
    d["animaux"] = {str(k)[:20]: v for k, v in brut["animaux"].items() if isinstance(v, int) and 0 < v < 20} \
        if isinstance(brut.get("animaux"), dict) else {}
    d["a_verifier"] = [x for x in brut.get("a_verifier") or [] if isinstance(x, str)][:10] \
        if isinstance(brut.get("a_verifier"), list) else []
    d["interprete"] = brut.get("interprete") is True or None
    d["urgence_vitale"] = brut.get("urgence_vitale") is True
    d["resume"] = _texte(brut.get("resume"), 2000)
    d["transcription"] = _texte(brut.get("transcription"), 100_000)
    d["personnes"] = personnes[:12]
    return d
