"""Jeu de données fictif.  Usage : python -m app.seed [--reset]

Tous les noms, adresses et numéros sont inventés.
"""

import sys
from datetime import date, timedelta

from .db import DB_PATH, Base, SessionLocal, engine
from . import referentiels as R
from . import services as S
from .horloge import aujourdhui, jour_cycle, maintenant, regler_decalage
from .models import (Demande, GroupePlaces, LigneReponse, Menage, Message, Note, Structure,
                     Territoire, Utilisateur)


def remplir():
    db = SessionLocal()
    t = Territoire(code="999", libelle="Territoire de test", heure_cycle=11)
    db.add(t)
    db.flush()
    t.dernier_cycle = S.borne_cycle(t)

    def structure(nom, etab, dispositif, adresse, cp, ville, nuitees, prix, animaux, groupes):
        s = Structure(nom=nom, type_structure="115", dispositif=dispositif, type_etablissement=etab,
                      adresse=adresse, code_postal=cp, ville=ville, territoire_id=t.id,
                      nuitees_defaut=nuitees, prix_participation=prix, accepte_animaux=animaux,
                      telephone="01 00 00 00 00")
        db.add(s)
        db.flush()
        for g in groupes:
            db.add(GroupePlaces(structure_id=s.id, adresse=f"{ville}, {adresse}", **g))
        return s

    chu = structure("CHU Les Tilleuls (fictif)", "CHU", "Structure hébergement", "10 rue des Tilleuls",
                    "75011", "Paris", 3, 0, False, [
                        dict(nom="Tilleuls - Chambres hommes", type_place="Hébergement d'urgence généraliste",
                             categorie="Chambre 2 places", places_totales=12),
                        dict(nom="Tilleuls - Chambres familles", type_place="Places familles",
                             categorie="Chambre 4 places", places_totales=8, pmr=True),
                        dict(nom="Tilleuls - Places hivernales", type_place="Places hivernales",
                             categorie="Dortoir", places_totales=10, ephemere=True, mobilisable=True),
                    ])
    iris = structure("Centre Iris (fictif)", "CHRS", "Structure hébergement", "4 allée des Iris",
                     "75019", "Paris", 7, 0, True, [
                         dict(nom="Iris - Femmes victimes de violences",
                              type_place="Places femmes victimes de violences", categorie="Chambre 1 place",
                              places_totales=6),
                         dict(nom="Iris - Mères avec enfants", type_place="Places familles",
                              categorie="Chambre 3 places", places_totales=6, places_fermees=3,
                              motif_fermeture="Travaux"),
                     ])
    structure("Halte de nuit Saint-Exemple (fictif)", "Halte de nuit", "Structure hébergement",
              "2 place de l'Exemple", "75018", "Paris", 1, 0, True, [
                  dict(nom="Halte - Mise à l'abri", type_place="Mise à l'abri", categorie="Dortoir",
                       places_totales=20),
              ])
    hotel = structure("Hôtel du Relais (fictif)", "Hôtel", "Hôtel", "25 boulevard Imaginaire",
                      "93200", "Saint-Denis", 7, 2, False, [
                          dict(nom="Relais - Chambres", type_place="Hébergement d'urgence généraliste",
                               categorie="Chambre d'hôtel", places_totales=1, variable=True),
                      ])
    db.add(GroupePlaces(structure_id=iris.id, nom="Iris - Nouvelle chambre", type_place="Places familles",
                        categorie="Chambre 2 places", places_totales=2, valide=False,
                        adresse="Paris, 4 allée des Iris", date_disponibilite=aujourdhui() + timedelta(days=7)))

    u1 = Utilisateur(prenom="Camille", nom="Martin", territoire_id=t.id,
                     profils=[R.ECOUTANT, R.COORDINATEUR, R.ADMIN_115])
    u2 = Utilisateur(prenom="Samir", nom="Benali", territoire_id=t.id, structure_id=chu.id,
                     profils=[R.GESTIONNAIRE_STRUCTURE])
    db.add_all([u1, u2])
    db.add_all([
        Message(date=maintenant() - timedelta(days=2),
                texte="Bienvenue sur l'<b>environnement de test du SI SIAO</b>. Il s'agit d'un environnement "
                      "avec des <b>données fictives</b> : n'y saisissez jamais de données réelles."),
        Message(date=maintenant() - timedelta(days=9),
                texte="Le changement de cycle a lieu chaque jour à 11 h. Pour le tester sans attendre, "
                      "utilisez Administration &gt; Paramètres du cycle."),
    ])
    db.flush()

    def menage(personnes, typologie, **kw):
        m = None
        for p in personnes:
            pers = S.creer_personne(db, m, **p)
            m = pers.menage
        m.typologie = typologie
        for k, v in kw.items():
            setattr(m, k, v)
        db.flush()
        return m

    def demande(m, jours, statut, **kw):
        d = Demande(id=S.nouvel_id(db, Demande, 9), menage_id=m.id, territoire_id=t.id,
                    createur_id=u1.id, cree_le=maintenant() - timedelta(days=jours, hours=1),
                    enregistree=True, statut=statut, demandeur_principal_id=m.contact_principal_id,
                    typologie_sous_ensemble=m.typologie, source="Usager", adresse="Gare du Nord",
                    ville="Paris", code_postal="75010", date_reponse=aujourdhui() - timedelta(days=jours))
        for p in m.personnes:
            d.lignes.append(LigneReponse(personne_id=p.id))
        for k, v in kw.items():
            setattr(d, k, v)
        db.add(d)
        db.flush()
        return d

    j = jour_cycle()
    aude = menage([dict(nom="DEMO", prenom="Aude", sexe="Femme", date_naissance=date(1990, 3, 14),
                        telephone="0600000001", duree_errance="De 1 à 6 mois")], "Personne seule")
    d = demande(aude, 1, R.POURVUE, pourvue=True, priorite="3")
    g = chu.groupes[0]
    for l in d.lignes:
        l.statut, l.groupe_id, l.structure_id = R.LIGNE_POURVUE, g.id, chu.id
        l.date_entree, l.nuits, l.date_fin = j - timedelta(days=1), 3, j + timedelta(days=2)

    test = menage([
        dict(nom="TEST", prenom="Romain", sexe="Homme", date_naissance=date(1990, 1, 1),
             telephone="0000000000", pmr=True, victime_violences=True),
        dict(nom="TEST", prenom="Anna", sexe="Femme", date_naissance=date(1992, 2, 2), telephone="",
             enceinte=True, date_terme=j + timedelta(days=20)),
        dict(nom="TEST", prenom="Léo", sexe="Homme", date_naissance=date(2018, 6, 1), telephone="",
             situation_familiale="Enfant mineur en famille"),
    ], "Couple avec enfant(s)", animal="Oui", animaux={"Chien": 1})
    demande(test, 0, R.EN_ATTENTE, priorite="1", animal="Oui", animaux={"Chien": 1})
    db.add(Note(menage_id=test.id, auteur="Camille Martin", profil="Ecoutant", epinglee=True,
                texte="Famille connue du 115. Le chien est sociable ; privilégier une structure acceptant les animaux."))

    paul = menage([dict(nom="EXEMPLE", prenom="Paul", sexe="Homme", date_naissance=date(1958, 9, 30),
                        telephone="", duree_errance="Plus de 2 ans")], "Personne seule")
    d = demande(paul, 0, R.NON_POURVUE, priorite="4")
    for l in d.lignes:
        l.statut, l.refus_porteur, l.motif_code = R.LIGNE_NON_POURVUE, "115", "M03"

    menage([dict(nom="FICTIF", prenom="Nadia", sexe="Femme", date_naissance=date(2001, 11, 5),
                 telephone="0600000004")], "Personne seule")

    hotelier = menage([dict(nom="ESSAI", prenom="Karim", sexe="Homme", date_naissance=date(1979, 4, 21),
                            telephone="0600000005")], "Personne seule")
    d = demande(hotelier, 3, R.RENOUVELLEMENT, pourvue=True, priorite="2")
    gh = hotel.groupes[0]
    for l in d.lignes:
        l.statut, l.groupe_id, l.structure_id, l.participation = R.LIGNE_POURVUE, gh.id, hotel.id, 2
        l.date_entree, l.nuits, l.date_fin = j - timedelta(days=3), 2, j + timedelta(days=1)
        l.renouv_perm, l.nb_renouvellements = True, 1

    db.commit()
    db.close()


if __name__ == "__main__":
    if "--reset" in sys.argv and DB_PATH.exists():
        DB_PATH.unlink()
        regler_decalage(timedelta())
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        if db.query(Territoire).count():
            print("Base déjà remplie (utilisez --reset pour repartir de zéro).")
            sys.exit(0)
    remplir()
    print(f"Données fictives créées dans {DB_PATH}")
