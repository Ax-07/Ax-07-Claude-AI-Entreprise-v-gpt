# Carte de la documentation

Mise à jour le 06/12/2026. Trois familles : ce qui est **à jour** (à suivre), la **référence technique** des modules (exacte sur le code, mais écrite pendant leur développement, donc parfois sur leur état « démonstration »), et l'**historique** (à lire pour comprendre une décision, jamais comme une procédure).

## À jour

| Document | Pour quoi faire |
|---|---|
| [../README.md](../README.md) | Présentation, installation, utilisation au quotidien |
| [ETAT.md](ETAT.md) | État du produit en une page : ce qui marche, ce qui est en démonstration |
| [FEUILLE_DE_ROUTE.md](FEUILLE_DE_ROUTE.md) | Lots à venir, dans l'ordre, avec leur critère de fin |
| [CONTINUITE.md](CONTINUITE.md) | Reprendre le développement : architecture, commandes de test, CI, journal des PR |
| [socle/DECISIONS.md](socle/DECISIONS.md) | Registre des décisions (ADR-001 à ADR-020) |
| [CONCEPTION.md](CONCEPTION.md) | Vision, principes, agents, garde-fous, modèle de données |
| [CONTRIBUTION.md](CONTRIBUTION.md) | Branches, PR, revue, CI |
| [VIDEO.md](VIDEO.md) | Studio vidéo : mise en route, chaînes, publication YouTube |
| [../CLAUDE.md](../CLAUDE.md) | Consignes de travail pour Claude |
| [../qualification/integration-v3/QUARANTAINE_MODULES.md](../qualification/integration-v3/QUARANTAINE_MODULES.md) | Tests des modules en quarantaine (cliquet) |

## Référence technique des modules

Le statut actuel de chaque module est celui de [ETAT.md](ETAT.md) ; ces dossiers décrivent leur conception et leurs contrats.

| Dossier | Contenu | Statut actuel |
|---|---|---|
| [business/](business/) | CRM, pipeline, catalogue, devis, facturation, indicateurs, marketing, support (phases A à I) | CRM, devis, factures (acomptes et solde), avoirs et recettes réels ; pipeline, support et marketing réels (lots 4 à 6) ; facturation de démonstration retirée (ADR-020) ; démonstration conservée pour le lanceur isolé |
| [automation/](automation/) | Automation Center : format de workflow, contrats, simulation (phases A à L) | Simulation seulement ; stockage adopté |
| [studio/](studio/) | Montage (`studio-edit`) : API, architecture, rendu FFmpeg (phases B à I) | Ouvert sur la vraie base ; rendu des exports manuel |
| [multimedia/](multimedia/) | Creative et fournisseurs vidéo, image, voix (phases A à H) | Port exposé ; Runway en sommeil |
| [socle/](socle/) | Architecture, contrats communs, modules, risques, phases P0 à P4 du socle | Référence ; `DECISIONS.md` est tenu à jour, les autres décrivent l'état au 30/11 |

## Historique

| Document | Contenu |
|---|---|
| [historique/CONTINUITE_jusqu_au_03-12-2026.md](historique/CONTINUITE_jusqu_au_03-12-2026.md) | Journal de développement du 27/11 au 03/12/2026 |
| [historique/command-hq-v2.md](historique/command-hq-v2.md) | Livraison de la refonte du tableau de bord (V2) |
| [integration-v3/](integration-v3/) | Chantiers 07 et 08 d'intégration des modules (01–05/12) : cahier des charges, preuves de CI, revues, recettes. `ETAT_DU_PROJET.md` y décrit l'état au 02/12. Fichiers vérifiés par `outils/audit_architecture_0801.py` : ne pas les déplacer. |
