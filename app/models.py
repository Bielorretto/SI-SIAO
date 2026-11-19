"""Modèle de données du module 115.

Ménage ⟶ Personnes ; Demande 115 ⟶ Lignes de réponse (une par personne concernée) ;
Structure ⟶ Groupes de places ; Appel (qualifié à la fin) ⟶ Demandes.
"""

from datetime import date, datetime, timedelta

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base
from .horloge import aujourdhui, jour_cycle, maintenant
from . import referentiels as R


class Territoire(Base):
    __tablename__ = "territoire"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(3))
    libelle: Mapped[str] = mapped_column(String(120))
    heure_cycle: Mapped[int] = mapped_column(Integer, default=11)  # changement de cycle (h)
    dernier_cycle: Mapped[datetime | None] = mapped_column(DateTime)

    @property
    def nom(self):
        return f"{self.code} - {self.libelle}"


class Utilisateur(Base):
    __tablename__ = "utilisateur"
    id: Mapped[int] = mapped_column(primary_key=True)
    prenom: Mapped[str] = mapped_column(String(80))
    nom: Mapped[str] = mapped_column(String(80))
    profils: Mapped[list] = mapped_column(JSON, default=list)
    territoire_id: Mapped[int] = mapped_column(ForeignKey("territoire.id"))
    structure_id: Mapped[int | None] = mapped_column(ForeignKey("structure.id"))  # gestionnaire

    territoire = relationship("Territoire")
    structure = relationship("Structure")

    @property
    def nom_complet(self):
        return f"{self.prenom} {self.nom}"


class Structure(Base):
    __tablename__ = "structure"
    id: Mapped[int] = mapped_column(primary_key=True)
    nom: Mapped[str] = mapped_column(String(160))
    type_structure: Mapped[str] = mapped_column(String(20), default="115")  # 115 / Insertion
    dispositif: Mapped[str] = mapped_column(String(40), default="Structure hébergement")
    type_etablissement: Mapped[str] = mapped_column(String(60), default="CHU")
    adresse: Mapped[str] = mapped_column(String(200), default="")
    code_postal: Mapped[str] = mapped_column(String(5), default="")
    ville: Mapped[str] = mapped_column(String(80), default="")
    telephone: Mapped[str] = mapped_column(String(20), default="")
    territoire_id: Mapped[int] = mapped_column(ForeignKey("territoire.id"))
    accepte_animaux: Mapped[bool] = mapped_column(Boolean, default=False)
    nuitees_defaut: Mapped[int] = mapped_column(Integer, default=1)
    prix_participation: Mapped[int] = mapped_column(Integer, default=0)
    actif: Mapped[bool] = mapped_column(Boolean, default=True)

    territoire = relationship("Territoire")
    groupes = relationship("GroupePlaces", back_populates="structure", order_by="GroupePlaces.id")


class GroupePlaces(Base):
    __tablename__ = "groupe_places"
    id: Mapped[int] = mapped_column(primary_key=True)
    structure_id: Mapped[int] = mapped_column(ForeignKey("structure.id"))
    nom: Mapped[str] = mapped_column(String(120))
    type_groupe: Mapped[str] = mapped_column(String(20), default="115")
    type_place: Mapped[str] = mapped_column(String(80))
    categorie: Mapped[str] = mapped_column(String(80))
    caracteristique: Mapped[str] = mapped_column(String(80), default="")
    adresse: Mapped[str] = mapped_column(String(200), default="")
    places_totales: Mapped[int] = mapped_column(Integer, default=1)
    places_ouvertes: Mapped[int] = mapped_column(Integer, default=0)
    places_fermees: Mapped[int] = mapped_column(Integer, default=0)
    motif_fermeture: Mapped[str] = mapped_column(String(80), default="")
    variable: Mapped[bool] = mapped_column(Boolean, default=False)  # « V » : places variables
    immobilise: Mapped[bool] = mapped_column(Boolean, default=False)  # orientation fermée
    mobilisable: Mapped[bool] = mapped_column(Boolean, default=False)
    pmr: Mapped[bool] = mapped_column(Boolean, default=False)
    ephemere: Mapped[bool] = mapped_column(Boolean, default=False)
    actif: Mapped[bool] = mapped_column(Boolean, default=True)
    valide: Mapped[bool] = mapped_column(Boolean, default=True)  # créé par un gestionnaire → à valider
    date_disponibilite: Mapped[date | None] = mapped_column(Date)

    structure = relationship("Structure", back_populates="groupes")
    lignes = relationship("LigneReponse", back_populates="groupe")

    @property
    def places_disponibles(self):
        return max(self.places_totales - self.places_fermees, 0)

    @property
    def places_occupees(self):
        return sum(1 for l in self.lignes if l.occupe_place)

    @property
    def places_libres(self):
        if self.variable:
            return "V"
        return max(self.places_disponibles - self.places_occupees, 0)

    @property
    def orientable(self):
        return self.actif and self.valide and not self.immobilise and (
            self.variable or self.places_libres > 0)


class Menage(Base):
    __tablename__ = "menage"
    id: Mapped[int] = mapped_column(primary_key=True)  # 8 chiffres
    typologie: Mapped[str] = mapped_column(String(60), default="")
    contact_principal_id: Mapped[int | None] = mapped_column(Integer)
    animal: Mapped[str] = mapped_column(String(3), default="")  # Oui / Non / ""
    animaux: Mapped[dict] = mapped_column(JSON, default=dict)  # {"Chien": 1, ...}
    suivi_social: Mapped[dict] = mapped_column(JSON, default=dict)
    cree_le: Mapped[datetime] = mapped_column(DateTime, default=maintenant)
    maj_le: Mapped[datetime] = mapped_column(DateTime, default=maintenant)
    maj_par: Mapped[str] = mapped_column(String(160), default="")

    personnes = relationship("Personne", back_populates="menage", order_by="Personne.id")
    demandes = relationship("Demande", back_populates="menage", order_by="Demande.cree_le.desc()")
    notes = relationship("Note", back_populates="menage", order_by="Note.date.desc()")

    @property
    def vivants(self):
        return [p for p in self.personnes if not p.decede]


class Personne(Base):
    __tablename__ = "personne"
    id: Mapped[int] = mapped_column(primary_key=True)  # 8 chiffres
    menage_id: Mapped[int] = mapped_column(ForeignKey("menage.id"))
    nom: Mapped[str] = mapped_column(String(80))
    nom_usage: Mapped[str] = mapped_column(String(80), default="")
    prenom: Mapped[str] = mapped_column(String(80))
    sexe: Mapped[str] = mapped_column(String(10))
    date_naissance: Mapped[date | None] = mapped_column(Date)
    annee_naissance_seule: Mapped[bool] = mapped_column(Boolean, default=False)
    telephone: Mapped[str] = mapped_column(String(20), default="")
    situation_familiale: Mapped[str] = mapped_column(String(40), default="Non renseignée")
    papiers_identite: Mapped[str] = mapped_column(String(3), default="")
    domicilie: Mapped[str] = mapped_column(String(3), default="")
    adresse_domiciliation: Mapped[str] = mapped_column(String(200), default="")
    duree_errance: Mapped[str] = mapped_column(String(40), default="")
    enceinte: Mapped[bool] = mapped_column(Boolean, default=False)
    date_terme: Mapped[date | None] = mapped_column(Date)
    pmr: Mapped[bool] = mapped_column(Boolean, default=False)
    victime_violences: Mapped[bool] = mapped_column(Boolean, default=False)
    decede: Mapped[bool] = mapped_column(Boolean, default=False)
    date_deces: Mapped[date | None] = mapped_column(Date)
    situation: Mapped[dict] = mapped_column(JSON, default=dict)  # onglet Situation du ménage

    menage = relationship("Menage", back_populates="personnes")

    @property
    def age(self):
        if not self.date_naissance:
            return None
        d, t = self.date_naissance, aujourdhui()
        return t.year - d.year - ((t.month, t.day) < (d.month, d.day))

    @property
    def nom_affiche(self):
        return f"{self.nom.upper()} {self.prenom}"


class Appel(Base):
    __tablename__ = "appel"
    id: Mapped[int] = mapped_column(primary_key=True)
    utilisateur_id: Mapped[int] = mapped_column(ForeignKey("utilisateur.id"))
    territoire_id: Mapped[int] = mapped_column(ForeignKey("territoire.id"))
    debut: Mapped[datetime] = mapped_column(DateTime, default=maintenant)
    fin: Mapped[datetime | None] = mapped_column(DateTime)
    saisie_indirecte: Mapped[bool] = mapped_column(Boolean, default=False)
    type_appel: Mapped[str] = mapped_column(String(20), default="")
    type_contact: Mapped[str] = mapped_column(String(40), default="")
    motifs: Mapped[list] = mapped_column(JSON, default=list)
    qualifie: Mapped[bool] = mapped_column(Boolean, default=False)
    menage_id: Mapped[int | None] = mapped_column(ForeignKey("menage.id"))

    utilisateur = relationship("Utilisateur")
    menage = relationship("Menage")


class Demande(Base):
    """Demande 115 (hébergement d'urgence)."""
    __tablename__ = "demande"
    id: Mapped[int] = mapped_column(primary_key=True)  # 9 chiffres
    type_demande: Mapped[str] = mapped_column(String(20), default="HEBERGEMENT")
    menage_id: Mapped[int] = mapped_column(ForeignKey("menage.id"))
    territoire_id: Mapped[int] = mapped_column(ForeignKey("territoire.id"))
    appel_id: Mapped[int | None] = mapped_column(ForeignKey("appel.id"))
    createur_id: Mapped[int] = mapped_column(ForeignKey("utilisateur.id"))
    cree_le: Mapped[datetime] = mapped_column(DateTime, default=maintenant)
    enregistree: Mapped[bool] = mapped_column(Boolean, default=False)
    statut: Mapped[str] = mapped_column(String(40), default=R.EN_CREATION)
    pourvue: Mapped[bool] = mapped_column(Boolean, default=False)  # « Demande pourvue »
    cloturee_le: Mapped[datetime | None] = mapped_column(DateTime)
    demandeur_principal_id: Mapped[int | None] = mapped_column(Integer)
    typologie_sous_ensemble: Mapped[str] = mapped_column(String(60), default="")
    # Formulaire
    source: Mapped[str] = mapped_column(String(20), default="Usager")
    priorite: Mapped[str] = mapped_column(String(2), default="")
    date_rappel: Mapped[date | None] = mapped_column(Date)
    animal: Mapped[str] = mapped_column(String(3), default="")
    animaux: Mapped[dict] = mapped_column(JSON, default=dict)
    adresse: Mapped[str] = mapped_column(String(200), default="")
    ville: Mapped[str] = mapped_column(String(80), default="")
    code_postal: Mapped[str] = mapped_column(String(5), default="")
    code_epci: Mapped[str] = mapped_column(String(12), default="")
    commentaire: Mapped[str] = mapped_column(Text, default="")
    # Réponse
    date_reponse: Mapped[date | None] = mapped_column(Date)
    reponse_identique: Mapped[bool] = mapped_column(Boolean, default=True)
    orientee_vers: Mapped[str] = mapped_column(String(250), default="")
    commentaire_reponse: Mapped[str] = mapped_column(String(250), default="")

    menage = relationship("Menage", back_populates="demandes")
    territoire = relationship("Territoire")
    appel = relationship("Appel")
    createur = relationship("Utilisateur")
    lignes = relationship("LigneReponse", back_populates="demande", order_by="LigneReponse.id",
                          cascade="all, delete-orphan")
    transferts = relationship("Transfert", back_populates="demande", order_by="Transfert.date",
                              cascade="all, delete-orphan")

    @property
    def cloturee(self):
        return self.cloturee_le is not None

    @property
    def lignes_actives(self):
        return [l for l in self.lignes if l.active]

    @property
    def personnes(self):
        return [l.personne for l in self.lignes]

    @property
    def demandeur_principal(self):
        for l in self.lignes:
            if l.personne_id == self.demandeur_principal_id:
                return l.personne
        return self.lignes[0].personne if self.lignes else None

    @property
    def structure(self):
        for l in self.lignes:
            if l.structure:
                return l.structure
        return None

    @property
    def date_debut(self):
        d = [l.date_entree for l in self.lignes if l.date_entree]
        return min(d) if d else None

    @property
    def date_fin(self):
        d = [l.date_fin for l in self.lignes if l.date_fin]
        return max(d) if d else None

    @property
    def nuit_passee(self):
        """Au moins une nuitée passée dans la structure (active Fin PECA / Transfert)."""
        return any(l.occupe_place and l.date_entree and l.date_entree < jour_cycle(self.territoire.heure_cycle)
                   for l in self.lignes)


class LigneReponse(Base):
    """Réponse apportée à une personne de la demande."""
    __tablename__ = "ligne_reponse"
    id: Mapped[int] = mapped_column(primary_key=True)
    demande_id: Mapped[int] = mapped_column(ForeignKey("demande.id"))
    personne_id: Mapped[int] = mapped_column(ForeignKey("personne.id"))
    active: Mapped[bool] = mapped_column(Boolean, default=True)  # retirée de la demande sinon
    statut: Mapped[str] = mapped_column(String(30), default=R.LIGNE_EN_ATTENTE)
    groupe_id: Mapped[int | None] = mapped_column(ForeignKey("groupe_places.id"))
    structure_id: Mapped[int | None] = mapped_column(ForeignKey("structure.id"))
    date_entree: Mapped[date | None] = mapped_column(Date)
    nuits: Mapped[int | None] = mapped_column(Integer)
    date_fin: Mapped[date | None] = mapped_column(Date)
    renouv_auto: Mapped[int] = mapped_column(Integer, default=0)  # renouvellements restants
    renouv_perm: Mapped[bool] = mapped_column(Boolean, default=False)
    nb_renouvellements: Mapped[int] = mapped_column(Integer, default=0)  # déjà effectués
    participation: Mapped[int] = mapped_column(Integer, default=0)
    refus_porteur: Mapped[str] = mapped_column(String(10), default="")  # 115 / Usager
    motif_code: Mapped[str] = mapped_column(String(4), default="")
    commentaire: Mapped[str] = mapped_column(String(250), default="")
    date_fin_pec: Mapped[date | None] = mapped_column(Date)

    demande = relationship("Demande", back_populates="lignes")
    personne = relationship("Personne")
    groupe = relationship("GroupePlaces", back_populates="lignes")
    structure = relationship("Structure")

    @property
    def occupe_place(self):
        return self.active and self.statut == R.LIGNE_POURVUE and not self.demande.cloturee

    @property
    def prix_total(self):
        if self.nuits is None:
            return ""
        return (self.participation or 0) * self.nuits

    @property
    def motif_libelle(self):
        return R.MOTIFS.get(self.motif_code, "")


class Transfert(Base):
    __tablename__ = "transfert"
    id: Mapped[int] = mapped_column(primary_key=True)
    demande_id: Mapped[int] = mapped_column(ForeignKey("demande.id"))
    date: Mapped[datetime] = mapped_column(DateTime, default=maintenant)
    de_structure: Mapped[str] = mapped_column(String(160))
    vers_structure: Mapped[str] = mapped_column(String(160))
    auteur: Mapped[str] = mapped_column(String(160))

    demande = relationship("Demande", back_populates="transferts")


class Note(Base):
    __tablename__ = "note"
    id: Mapped[int] = mapped_column(primary_key=True)
    menage_id: Mapped[int] = mapped_column(ForeignKey("menage.id"))
    date: Mapped[datetime] = mapped_column(DateTime, default=maintenant)
    auteur: Mapped[str] = mapped_column(String(160))
    profil: Mapped[str] = mapped_column(String(60))
    texte: Mapped[str] = mapped_column(Text)
    epinglee: Mapped[bool] = mapped_column(Boolean, default=False)

    menage = relationship("Menage", back_populates="notes")


class Trace(Base):
    """Onglet « Suivi des modifications » : consultations et modifications de la fiche ménage."""
    __tablename__ = "trace"
    id: Mapped[int] = mapped_column(primary_key=True)
    menage_id: Mapped[int] = mapped_column(ForeignKey("menage.id"))
    date: Mapped[datetime] = mapped_column(DateTime, default=maintenant)
    utilisateur: Mapped[str] = mapped_column(String(160))
    profil: Mapped[str] = mapped_column(String(60))
    action: Mapped[str] = mapped_column(String(40))  # Consultation / Modification / Création
    detail: Mapped[str] = mapped_column(String(300), default="")


class Message(Base):
    """« Messages à l'attention des utilisateurs » sur la page d'accueil."""
    __tablename__ = "message"
    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[datetime] = mapped_column(DateTime, default=maintenant)
    texte: Mapped[str] = mapped_column(Text)
    auteur: Mapped[str] = mapped_column(String(80), default="Administrateur National")
