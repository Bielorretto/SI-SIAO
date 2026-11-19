# Copie de test du SI SIAO — module 115

Reproduction locale du **SI SIAO** (Système d'information des Services intégrés d'accueil et
d'orientation), limitée au **volet 115 (hébergement d'urgence)**. Elle sert à tester des projets
qui interagissent avec le SI SIAO, en premier lieu **Miki**, l'assistant vocal du 115 (`../voix`),
sans toucher au vrai système ni à de vraies données.

> ⚠️ Copie **non officielle**, **données fictives uniquement**. L'en-tête bleu clair (comme
> l'environnement de formation officiel) la distingue du SI SIAO de production. Ne pas la mettre
> en ligne.

## Lancer

```bash
./lancer.sh            # http://localhost:8000
./lancer.sh --reset    # repart des données fictives d'origine
```

Connexion sans mot de passe : choisissez **Camille Martin** (Écoutant, Coordinateur 115,
Administrateur fonctionnel 115 — le profil se change dans l'en-tête) ou **Samir Benali**
(Gestionnaire de structure du CHU Les Tilleuls).

Tests : `.venv/bin/python -m pytest tests`

## Ce qui est reproduit

| Écran / règle | Source dans la base de connaissances |
|---|---|
| En-tête, menu, sélecteur de profil, bandeau 115 (Appel, Saisie indirecte, raccrocher) | Navigation sur la plateforme ; Notion d'appel et de cycle |
| Accueil : messages, tableaux de bord 115 par catégorie (50 plus récentes), export Excel | Tableaux de bord du 115 (colonnes et droits par profil) |
| Appel : prise d'appel, saisie indirecte, qualification (type d'appel, type de contact, motifs) | Notion d'appel et de cycle (capture « Appel ») |
| Recherche / création de personne (champs obligatoires, recherche phonétique, création = nouveau ménage) | Recherche ou création d'une fiche personne |
| Fiche ménage : onglets Ménage (vignettes, pictogrammes, contact principal, typologie, animaux, demandes du ménage), Identité, Situation (évaluation flash simplifiée), Notes, Suivi des modifications | Articles « Onglet … de la fiche ménage » |
| Demande 115 : synthèse, formulaire (source, priorité, animal, adresse…), bloc Réponse | Création d'une demande d'hébergement 115 |
| Boutons Delta, Fin PECA, Transfert, Créer une demande insertion, Orienter vers, Supprimer, Modifier la demande, En attente, Réponse négative, Orientation — avec leurs conditions d'activation par profil | Gestion d'une demande 115 : les actions disponibles |
| Fenêtre « Liste des groupes de places disponibles » (filtres, places libres, « V » = variables) | idem |
| Nuitées, renouvellement automatique / permanent | Gestion de la durée d'hébergement 115 |
| Cycle de 24 h (11 h) : clôture des demandes non traitées, renouvellements, départs automatiques | Notion d'appel et de cycle |
| Motifs de réponse négative (porteur 115 / Usager) et de fin de prise en charge | Référentiel motifs Dihal VF2 (version 20260819) |
| Gérer les structures : fiche, groupes de places (12 colonnes, validation « en jaune », fermeture de l'orientation), personnes orientées et Fin PECA | Accès à une structure ; Tableau des groupes de places ; Création d'un groupe de places |
| Indicateurs 115, extraction brute des demandes 115 (Excel) | Profils ; Réalisation d'une extraction |

**Outil propre à la copie** : *Administration > Paramètres du cycle* avance l'horloge jusqu'au
cycle suivant, pour tester un renouvellement ou une clôture sans attendre le lendemain.

## Ce qui n'est pas reproduit (ou l'est partiellement)

- Volet **Insertion**, **Delta** (Île-de-France), **demandes de prestation / maraude**, SMS,
  cohortes, fusion de doublons, évaluations approfondies, module Offre (entités, dispositifs).
- Carte Leaflet du formulaire de demande.
- Certaines listes ne sont pas publiées en entier dans la base de connaissances : elles sont
  marquées `[APPROX]` dans `app/referentiels.py` (types de contact, fin de la liste des motifs
  d'appel, typologies de ménage, types et catégories de place). À remplacer par les valeurs
  réelles dès qu'on les a (capture de la liste déroulante, par exemple).
- Le HTML (identifiants, classes) n'est **pas** celui du vrai SI SIAO : seuls l'apparence, les
  libellés et les règles de gestion sont reproduits.

## Organisation du code

```
app/
  referentiels.py   listes de valeurs (sources indiquées)
  models.py         ménage, personne, appel, demande 115, ligne de réponse, structure, groupe de places
  services.py       règles de gestion : cycle, actions du bloc Réponse, droits sur les boutons
  horloge.py        horloge décalable (tests du cycle)
  routes/           accueil & appels, ménages, demandes, structures
  templates/        écrans (DSFR + styles SI SIAO dans static/app.css)
  seed.py           données fictives
tests/              parcours complet écoutant / coordinateur / gestionnaire
```

Le design système de l’État (DSFR 1.13) est copié dans
`app/static/dsfr` : l'application fonctionne hors ligne. Seule la recherche d'adresse « Auto. »
interroge la Base Adresse Nationale (passer en « Manuel » pour l'éviter).
