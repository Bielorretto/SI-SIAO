# Copie de test du SI SIAO — module 115

Reproduction locale du **SI SIAO** (Système d'information des Services intégrés d'accueil et
d'orientation), limitée au **volet 115 (hébergement d'urgence)**. Elle sert à tester des projets
qui interagissent avec le SI SIAO, en premier lieu **Miki**, l'assistant vocal du 115 (`../miki`),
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

Tests : `.venv/bin/pip install pytest httpx2` (une fois), puis `.venv/bin/python -m pytest tests`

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

## Mode MIKI (propre à la copie)

MIKI, l'assistant vocal de pré-accueil du 115, n'existe pas dans le SI SIAO officiel. La copie
lui ajoute une **file d'attente** sur l'accueil (écoutants, coordinateurs, administrateurs 115),
au-dessus des demandes du cycle : elle ne dépend pas du cycle.

- **Ordre** : les situations prioritaires (urgence vitale, grossesse, enfant mineur, handicap,
  « Autre » avec justification) passent devant, puis tout le reste. Dans chaque groupe, l'ordre
  est l'ancienneté depuis le **premier** appel ; les urgences vitales sont en tête. Rappeler ne
  fait jamais perdre sa place : un nouvel appel du même numéro complète le dossier.
- **Pré-dossier** (clic sur une ligne) : numéro à rappeler, identité déclarée (champs
  « à vérifier »), ménage, langue parlée / niveau de français / interprète, lieu, résumé et
  transcription, fiches proches déjà dans le SI SIAO, historique.
- **Prendre en charge** verrouille le dossier 30 min. **Injoignable** le remet dans la file
  avec son ancienneté (signalé à partir de 3 essais). **Clore** demande un motif. Le
  coordinateur peut corriger le classement (correction tracée).
- **Joint** : un clic ouvre un **appel sortant** et crée (ou complète) la fiche ménage et la
  demande 115, pré-remplies. L'écoutant vérifie et choisit la réponse sur l'écran habituel ;
  au premier « Enregistrer la demande », le dossier sort de la file. La qualification de l'appel
  est pré-remplie. MIKI ne fusionne jamais une fiche : l'écoutant choisit.
- MIKI enregistre ses propres appels (qualifiés, « Écoutant : MIKI (assistant vocal) ») :
  la trace existe dans le SI SIAO même si personne n'a encore rappelé.
- **Interrupteur « avant / après »** (en-tête, à côté de 115 / Insertion) : désactivé, la copie
  redevient le SI SIAO d'aujourd'hui (pas de file ni de bandeau, appels de MIKI masqués des
  tableaux de bord et des indicateurs, MIKI ne décroche plus). Rien n'est supprimé : en
  réactivant, tout réapparaît. Le réglage vaut pour tout le territoire.

Le code est dans `app/miki.py` (règles), `app/routes/miki.py` et les gabarits `_miki_file.html`
et `miki_dossier.html`. L'assistant vocal se branche par deux adresses : `POST /api/miki/appels`
(pré-dossier en fin d'appel, via `miki.enregistrer_appel()`) et `POST /api/miki/places` (places libres
compatibles pendant l'appel). Sans `MIKI_JETON`, seul ce poste peut les appeler ; avec, l'en-tête
`X-Miki-Jeton` doit avoir la même valeur. Les 7 pré-dossiers fictifs de démonstration sont créés par `python -m app.seed` (ajoutés
automatiquement à une base existante qui n'en a pas).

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
