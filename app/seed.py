"""Jeu de données fictif.  Usage : python -m app.seed [--reset]

Tous les noms, adresses et numéros sont inventés.
"""

import sys
from datetime import date, timedelta

from .db import DB_PATH, Base, SessionLocal, engine
from . import referentiels as R
from . import services as S
from .horloge import aujourdhui, jour_cycle, maintenant, regler_decalage
from .models import (Demande, DossierMiki, GroupePlaces, LigneReponse, Menage, Message, Note,
                     Structure, Territoire, Utilisateur)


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
    db.flush()
    ecoutants(db, t)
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

    dossiers_miki(db, t)
    db.commit()
    db.close()


ECOUTANTS = [("Léa", "Dupont"), ("Thomas", "Leroy"), ("Nora", "Belkacem")]


def ecoutants(db, t) -> int:
    """Comptes écoutants fictifs supplémentaires (profil Écoutant seul), ajoutés s'ils manquent."""
    n = 0
    for prenom, nom in ECOUTANTS:
        if not db.query(Utilisateur).filter_by(prenom=prenom, nom=nom, territoire_id=t.id).count():
            db.add(Utilisateur(prenom=prenom, nom=nom, territoire_id=t.id, profils=[R.ECOUTANT]))
            n += 1
    db.flush()
    return n


def dossiers_miki(db, t):
    """Pré-dossiers fictifs de la file d'attente MIKI (assistant vocal du 115).

    Ils passent par la même fonction que les vrais appels (miki.enregistrer_appel), puis on
    vieillit le premier appel pour illustrer l'ancienneté. Noms et numéros inventés.
    """
    from . import miki as M

    now, j = maintenant(), aujourdhui()
    il_y_a = lambda **kw: now - timedelta(**kw)
    ne_le = lambda annees, jours=0: (j - timedelta(days=round(365.25 * annees) + jours)).isoformat()

    def dossier(premier, dernier, nb_appels, essais=0, **donnees):
        d = M.enregistrer_appel(db, t.id, donnees, quand=dernier, forcer=True)
        d.premier_appel, d.nb_appels, d.essais = premier, nb_appels, essais
        d.dernier_essai = dernier + timedelta(minutes=30) if essais else None
        d.historique = [
            {"date": premier.strftime("%d/%m/%Y %H:%M"), "auteur": "MIKI (assistant vocal)",
             "texte": "Premier appel : pré-dossier créé"}]
        if nb_appels > 1:
            d.historique = d.historique + [
                {"date": dernier.strftime("%d/%m/%Y %H:%M"), "auteur": "MIKI (assistant vocal)",
                 "texte": f"Appel n° {nb_appels} : dossier complété, ancienneté conservée"}]
        if essais:
            d.historique = d.historique + [
                {"date": d.dernier_essai.strftime("%d/%m/%Y %H:%M"), "auteur": "Camille Martin",
                 "texte": f"Injoignable (essai n° {essais}) : le dossier reste dans la file avec son ancienneté"}]
        return d

    dossier(il_y_a(minutes=40), il_y_a(minutes=40), 1,
            telephone="0600000101", source="Usager", langue="Français", niveau_francais="Courant",
            personnes=[dict(nom="MODELE", prenom="Inès", sexe="Femme", date_naissance=ne_le(34, 20))],
            adresse="Rue de l'Exemple", ville="Saint-Denis", code_postal="93200", animal="Non",
            urgence_vitale=True,
            urgence_detail="Violences en cours au moment de l'appel : transférée au 17 pendant l'appel.",
            resume="A quitté le domicile conjugal ce soir après des violences. Transférée au 17 "
                   "pendant l'appel. Demande une mise à l'abri pour la nuit.",
            transcription="MIKI : 115, bonsoir, je suis MIKI, l'assistant du 115. Êtes-vous en sécurité ?\n"
                          "Appelante : Non… il est encore là, dehors.\n"
                          "MIKI : Je vous mets tout de suite en relation avec la police, restez en ligne.")
    dossier(il_y_a(days=2, hours=4), il_y_a(hours=1, minutes=10), 5,
            telephone="06 00 00 01 02", source="Usager", langue="Français", niveau_francais="Courant",
            personnes=[dict(nom="DEMO", prenom="Sarah", sexe="Femme", date_naissance="1995-03-12",
                            enceinte=True, date_terme=(j + timedelta(days=30)).isoformat()),
                       dict(nom="DEMO", prenom="Noé", sexe="Homme", date_naissance=ne_le(2, 95))],
            a_verifier=["nom"], adresse="Gare du Nord", ville="Paris", code_postal="75010", animal="Non",
            resume="Enceinte de 8 mois avec son fils de 2 ans. Dort dans le hall de la gare depuis "
                   "trois nuits. Nom épelé avec difficulté.",
            transcription="MIKI : Pouvez-vous épeler votre nom ?\nAppelante : D… E… M… O.\n"
                          "MIKI : Où allez-vous dormir ce soir ?\nAppelante : À la gare, encore.")
    dossier(il_y_a(days=1, hours=2), il_y_a(hours=5), 3,
            telephone="0600000104", source="Usager", langue="Anglais", niveau_francais="Quelques mots",
            personnes=[dict(nom="EXEMPLE", prenom="Fatou", sexe="Femme", date_naissance="1990-02-17"),
                       dict(nom="EXEMPLE", prenom="Moussa", sexe="Homme", date_naissance="1986-10-03"),
                       dict(nom="EXEMPLE", prenom="Awa", sexe="Femme", date_naissance=ne_le(8, 40)),
                       dict(nom="EXEMPLE", prenom="Ibrahim", sexe="Homme", date_naissance=ne_le(5, 10)),
                       dict(nom="EXEMPLE", prenom="Mariam", sexe="Femme", date_naissance=ne_le(1, 60))],
            adresse="Square Imaginaire", ville="Paris", code_postal="75019", animal="Non",
            resume="Famille de cinq personnes dont trois enfants. Hébergée chez un compatriote "
                   "jusqu'à hier. Le père parle anglais.")
    dossier(il_y_a(hours=6), il_y_a(hours=6), 1,
            telephone="0600000103", source="Usager", langue="Arabe", niveau_francais="Quelques mots",
            interprete=True,
            personnes=[dict(nom="SPECIMEN", prenom="Marc", sexe="Homme", annee_naissance=j.year - 55,
                            pmr=True, handicap="fauteuil roulant")],
            a_verifier=["nom", "date_naissance"], adresse="Porte de la Chapelle", ville="Paris",
            code_postal="75018", animal="Non",
            resume="En fauteuil roulant, à la rue depuis une semaine après une expulsion. Ne "
                   "connaît que son année de naissance.")
    dossier(il_y_a(hours=3), il_y_a(minutes=50), 2,
            telephone="0600000105", source="Tiers", langue="Dari", niveau_francais="Aucun",
            interprete=True,
            personnes=[dict(nom="PROTO", prenom="Ahmed", sexe="Homme", date_naissance=ne_le(67, 100))],
            adresse="Gare de l'Est", ville="Paris", code_postal="75010", animal="Non",
            autre_vulnerabilite="Sortie d'hospitalisation hier, traitement en cours",
            resume="Appel passé par un passant qui traduit. Sorti de l'hôpital hier, traitement "
                   "en cours.")
    dossier(il_y_a(days=5, hours=1), il_y_a(hours=20), 9, essais=1,
            telephone="0600000106", source="Usager", langue="Français", niveau_francais="Courant",
            personnes=[dict(nom="FICTIF", prenom="Jean", sexe="Homme", date_naissance="1974-06-21")],
            adresse="Place de la République", ville="Paris", code_postal="75011", animal="Oui",
            animaux={"Chien": 1},
            resume="Seul avec son chien. À la rue depuis un mois.")
    dossier(il_y_a(days=3, hours=5), il_y_a(hours=2), 7,
            telephone="0600000107", source="Usager", langue="Français", niveau_francais="Courant",
            personnes=[dict(nom="EXEMPLE", prenom="Paul", sexe="Homme", date_naissance="1958-09-30")],
            adresse="Parking Imaginaire", ville="Paris", code_postal="75012", animal="Non",
            resume="Connu du 115. Dort dans un parking. Rappelle chaque jour.")


if __name__ == "__main__":
    if "--reset" in sys.argv and DB_PATH.exists():
        DB_PATH.unlink()
        regler_decalage(timedelta())
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        if db.query(Territoire).count():
            t = db.query(Territoire).first()
            if ecoutants(db, t):  # base créée avant l'ajout des comptes écoutants
                db.commit()
                print("Comptes écoutants fictifs ajoutés.")
            if not db.query(DossierMiki).count():  # base créée avant le mode MIKI
                dossiers_miki(db, t)
                db.commit()
                print("Pré-dossiers MIKI fictifs ajoutés à la file d'attente.")
            print("Base déjà remplie (utilisez --reset pour repartir de zéro).")
            sys.exit(0)
    remplir()
    print(f"Données fictives créées dans {DB_PATH}")
