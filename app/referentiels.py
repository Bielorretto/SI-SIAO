"""Listes de valeurs du SI SIAO (module 115).

Sources : base de connaissances publique du SI SIAO (Dihal), consultée le 19/11/2026.
- [OFFICIEL] : valeur reprise telle quelle d'un article, d'une capture d'écran ou d'un document Dihal.
- [APPROX]   : la base de connaissances ne donne pas la liste complète ; valeurs plausibles à
               remplacer dès que la liste réelle est connue (capture de l'écran réel, par exemple).
"""

# --- Profils (115) --------------------------------------------------------- [OFFICIEL]
ECOUTANT = "ECOUTANT"
COORDINATEUR = "COORDINATEUR"
ADMIN_115 = "ADMIN_115"
GESTIONNAIRE_STRUCTURE = "GESTIONNAIRE_STRUCTURE"

PROFILS = {
    ECOUTANT: "Ecoutant",
    COORDINATEUR: "Coordinateur 115",
    ADMIN_115: "Administrateur fonctionnel 115",
    GESTIONNAIRE_STRUCTURE: "Gestionnaire de structure",
}
PROFILS_APPEL = {ECOUTANT, COORDINATEUR, ADMIN_115}
PROFILS_ADMIN = {COORDINATEUR, ADMIN_115}

# --- Statuts d'une demande d'hébergement 115 --------------------------------
# Libellés des tableaux de bord [OFFICIEL] ; le statut « En création » est cité dans
# l'article sur les prestations [OFFICIEL].
EN_CREATION = "En création"
EN_ATTENTE = "En Attente de Traitement"
POURVUE = "Pourvue"
RENOUVELLEMENT = "Renouvellement"
NON_POURVUE = "Non Pourvue"
FIN_PECA = "Fin de Prise en Charge Anticipée"
ORIENTEE_VERS = "Orientée vers"
CLOTUREE = "Clôturée"

# Statut d'une personne dans la réponse (colonne « Statut demande »)
LIGNE_EN_ATTENTE = "En attente"
LIGNE_POURVUE = "Pourvue"
LIGNE_NON_POURVUE = "Non pourvue"
LIGNE_FIN_PECA = "Fin PECA"
LIGNE_ORIENTEE_VERS = "Orientée vers"
LIGNE_TERMINEE = "Clôturée"

# --- Demande ---------------------------------------------------------------- [OFFICIEL]
SOURCES = ["Usager", "Tiers", "Maraude"]
PRIORITES = ["1", "2", "3", "4", "5"]
ANIMAUX = ["Chien", "Chat", "Autres"]

# --- Qualification d'appel ---------------------------------------------------
TYPES_APPEL = ["Appel entrant", "Appel sortant"]  # [OFFICIEL]
# [APPROX] la base cite « particulier, maraude, 3919... »
TYPES_CONTACT = [
    "Particulier", "Maraude", "3919", "Tiers", "Travailleur social", "Accueil de jour",
    "Hôpital", "Police / Gendarmerie", "Pompiers / SAMU", "Autre",
]
# Les 6 premiers sont visibles sur la capture officielle (ordre alphabétique) [OFFICIEL] ;
# la suite est [APPROX] (l'article cite « demande d'hébergement, demande de prestation maraude »).
MOTIFS_APPEL = [
    "Actualisation de la situation",
    "Appel raccroché",
    "Besoin d'informations",
    "Besoins d'écoute sociale",
    "Changement de prise en charge",
    "Demande de certificat d'hébergement",
    "Demande d'hébergement",
    "Demande de prestation maraude",
    "Signalement d'une personne",
    "Autre",
]

# --- Motifs (référentiel Dihal « Referentiel motifs et RDD - VF2 », version 20260819) [OFFICIEL]
# (code, libellé, porteurs possibles pour l'évènement « Réponse négative (115) »)
MOTIFS_REPONSE_NEGATIVE = [
    ("M02", "Absence de places compatibles avec la composition du ménage", ("115",)),
    ("M03", "Absence de places disponibles", ("115",)),
    ("M08", "Contrainte résidentielle liée à une décision judiciaire", ("Usager",)),
    ("M12", "Autre", ("Usager", "115")),
    ("M13", "Conditions d'accueil inadaptées (bâti, configuration des lieux, sanitaires, mobilier, espaces privatifs, état) - Commodités et équipements", ("Usager", "115")),
    ("M14", "Conditions de prise en charge inadaptées (accompagnement, services proposés)", ("Usager", "115")),
    ("M16", "Animaux de compagnie non acceptés", ("Usager", "115")),
    ("M17", "Dispositif sans accès ni/ou aménagement PMR", ("Usager", "115")),
    ("M20", "Eloignement géographique (emploi, école, santé, suivi social)", ("Usager", "115")),
    ("M31", "Autre solution trouvée par le ménage ou nouvelle orientation hors SIAO", ("Usager",)),
    ("M35", "Manquement répété/grave au règlement intérieur ou contrat de séjour", ("115",)),
    ("M47", "Refus de se séparer des personnes qui l’accompagnent", ("Usager",)),
    ("M52", "Retour au pays d'origine", ("Usager",)),
    ("M67", "Contact perdu avec le ménage", ("Usager",)),
    ("M68", "Décédé(e)", ("Usager",)),
    ("M74", "Ménage ne relevant pas du SIAO", ("115",)),
    ("M78", "Changement de département", ("Usager",)),
    ("M81", "Transfert vers un autre SIAO", ("115",)),
]
# Évènement « Fin de prise en charge (115/DELTA) »
MOTIFS_FIN_PEC = [
    ("M04", "Refus d'orientation adaptée"),
    ("M08", "Contrainte résidentielle liée à une décision judiciaire"),
    ("M31", "Autre solution trouvée par le ménage ou nouvelle orientation hors SIAO"),
    ("M34", "Le ménage ne s'est pas présenté"),
    ("M35", "Manquement répété/grave au règlement intérieur ou contrat de séjour"),
    ("M50", "Départ volontaire"),
    ("M52", "Retour au pays d'origine"),
    ("M53", "Changement de dispositif (nouvelle orientation SIAO)"),
    ("M68", "Décédé(e)"),
    ("M70", "Fermeture du dispositif"),
    ("M84", "Accès logement (hors glissement de bail)"),
    ("M85", "Fin de séjour prévue"),
]
MOTIFS = {c: l for c, l, *_ in MOTIFS_REPONSE_NEGATIVE} | dict(MOTIFS_FIN_PEC)

# --- Personne / ménage ---------------------------------------------------------
SEXES = ["Homme", "Femme"]  # « Sexe déclaré : homme ou femme » [OFFICIEL]
SITUATIONS_FAMILIALES = [  # [OFFICIEL]
    "Célibataire", "Concubinage", "Divorcé", "Enfant mineur en famille", "Enfant mineur isolé",
    "Marié", "Non renseignée", "Pacsé", "Séparé", "Veuf", "Vie maritale",
]
TYPOLOGIES_MENAGE = [  # [APPROX]
    "Personne seule", "Couple sans enfant", "Couple avec enfant(s)",
    "Femme seule avec enfant(s)", "Homme seul avec enfant(s)",
    "Groupe d'adultes sans enfant", "Groupe d'adultes avec enfant(s)", "Mineur isolé",
]
OUI_NON_NR = ["Oui", "Non", "NR"]
DUREES_ERRANCE = [  # [APPROX]
    "Moins d'une semaine", "Moins d'un mois", "De 1 à 6 mois", "De 6 mois à 1 an",
    "De 1 à 2 ans", "Plus de 2 ans",
]

# --- Offre ----------------------------------------------------------------------
TYPES_PLACE = [  # [APPROX] exemples cités : « places pour les femmes victimes de violences »
    "Hébergement d'urgence généraliste", "Places femmes victimes de violences",
    "Places familles", "Places hivernales", "Mise à l'abri",
]
CATEGORIES_PLACE = [  # [APPROX] « Chambre 3 places » visible sur capture
    "Chambre 1 place", "Chambre 2 places", "Chambre 3 places", "Chambre 4 places",
    "Dortoir", "Appartement", "Chambre d'hôtel",
]
TYPES_ETABLISSEMENT = ["CHU", "CHRS", "Hôtel", "Halte de nuit", "Accueil de nuit"]  # [APPROX]
DISPOSITIFS_115 = ["Structure hébergement", "Hôtel"]  # [OFFICIEL]
MOTIFS_FERMETURE = [  # [OFFICIEL] (article groupes de places)
    "Sinistre", "Dégradation ou vol", "Travaux", "Perte de clés", "Délai de vacance", "Autre",
]

# --- Mode MIKI ------------------------------------------------------------- [PROPRE À LA COPIE]
# MIKI, l'assistant vocal de pré-accueil du 115, n'existe pas dans le SI SIAO officiel.
MIKI_A_RAPPELER, MIKI_TRANSMIS, MIKI_CLOS = "A_RAPPELER", "TRANSMIS", "CLOS"
MIKI_VERROU_MINUTES = 30        # « Prendre en charge » verrouille le dossier pendant 30 min
MIKI_ESSAIS_SIGNALEMENT = 3     # au-delà, le dossier est signalé (jamais supprimé)
MIKI_NIVEAUX_FRANCAIS = ["Courant", "Quelques mots", "Aucun"]
MIKI_MOTIFS_CLOTURE = [
    "Solution trouvée par la personne", "Plus de besoin d'hébergement",
    "Doublon d'un autre pré-dossier", "Changement de département",
    "Injoignable depuis plusieurs jours", "Autre",
]
MIKI_CONTACT_PAR_SOURCE = {"Usager": "Particulier", "Tiers": "Tiers", "Maraude": "Maraude"}
# Priorité proposée dans la demande 115. Les priorités 1 à 5 sont définies localement par
# chaque SIAO : correspondance à adapter au territoire.
MIKI_PRIORITE_SIAO = {"urgence": "1", "prioritaire": "2", "standard": ""}
MIKI_CHAMPS = {"nom": "nom", "prenom": "prénom", "date_naissance": "date de naissance",
               "telephone": "téléphone", "adresse": "lieu où dort la personne"}
