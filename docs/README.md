# Carte de la documentation

Mise à jour le 08/12/2026. Tout ce qui est listé ici est tenu à jour. Les comptes rendus de développement des phases et chantiers du 27/11 au 05/12 (anciens dossiers `socle/`, `business/`, `automation/`, `studio/`, `multimedia/` et `integration-v3/`) ont été retirés le 08/12/2026 : ils restent consultables dans l'historique Git.

## Pour utiliser l'application

| Document | Pour quoi faire |
|---|---|
| [../README.md](../README.md) | Présentation, installation, utilisation au quotidien |
| [ETAT.md](ETAT.md) | État du produit en une page : ce qui marche, ce qui est en démonstration |
| [VIDEO.md](VIDEO.md) | Studio vidéo : vidéos de l'agent, montage, chaînes, publication YouTube |
| [DEMONSTRATION.md](DEMONSTRATION.md) | Essayer l'application sur un profil fictif, sans toucher à ta vraie installation |

## Pour développer

| Document | Pour quoi faire |
|---|---|
| [FEUILLE_DE_ROUTE.md](FEUILLE_DE_ROUTE.md) | Lots à venir, dans l'ordre, avec leur critère de fin |
| [CONTINUITE.md](CONTINUITE.md) | Reprendre le développement : architecture, commandes de test, CI, journal des PR |
| [CONTRIBUTION.md](CONTRIBUTION.md) | Branches, PR, revue, CI |
| [DECISIONS.md](DECISIONS.md) | Registre des décisions (ADR-001 à ADR-023) |
| [CONCEPTION.md](CONCEPTION.md) | Vision, principes, agents, garde-fous, modèle de données |
| [STUDIO_AUTOMATIONS.md](STUDIO_AUTOMATIONS.md) | Lot 07B : contrat candidat v3 des enveloppes de clip, isolé |
| [STUDIO_NATIF_TIMELINE.md](STUDIO_NATIF_TIMELINE.md) | Lot 04A : édition locale et contrat de timeline |
| [STUDIO_NATIF_MULTIPISTE.md](STUDIO_NATIF_MULTIPISTE.md) | POC 02 : composition, mixage, worker et recette Windows |
| [STUDIO_NATIF_POC.md](STUDIO_NATIF_POC.md) | Première lecture native isolée : fixtures, timeline, mesures et lancement |
| [STUDIO_NATIF_AUDIT.md](STUDIO_NATIF_AUDIT.md) | Étude MLT/libopenshot/Qt6 et protocole POC Windows (sans bascule) |
| [MIGRATION_REACT_PARITE.md](MIGRATION_REACT_PARITE.md) | Audit initial de parité React, écarts par module et critères de bascule (branche de migration) |
| [API_MONTAGE.md](API_MONTAGE.md) | Routes du montage vidéo (`/api/studio-edit`), rendu automatique, envoi au Centre de décisions |
| [CONFORMITE.md](CONFORMITE.md) | Note de cadrage RGPD, facturation électronique et licences, à revérifier pour le lot 8 |
| [../CLAUDE.md](../CLAUDE.md) | Consignes de travail pour Claude |
| [../tests/modules/QUARANTAINE_MODULES.md](../tests/modules/QUARANTAINE_MODULES.md) | Tests des modules en quarantaine (cliquet) |

## Historique

| Document | Contenu |
|---|---|
| [historique/CONTINUITE_jusqu_au_03-12-2026.md](historique/CONTINUITE_jusqu_au_03-12-2026.md) | Journal de développement du 27/11 au 03/12/2026 (ses liens vers les dossiers retirés renvoient à l'historique Git) |
| [historique/command-hq-v2.md](historique/command-hq-v2.md) | Livraison de la refonte du tableau de bord (V2) |
