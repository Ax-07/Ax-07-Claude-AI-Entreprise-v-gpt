# État du projet — Command HQ V3

## Où en sommes-nous ?
La stabilisation technique 08.00 est terminée. La version de code de référence est **3f3c23ac11dd981fbd033bc2eb49eb347eb5add8**. [Qualification](https://github.com/Ax-07/Ax-07-Claude-AI-Entreprise-v-gpt/actions/runs/46851869162) : 9 jobs, 4 410 tests, 7 archives vérifiées, zéro skip. Le propriétaire a déclaré 11/11 contrôles de la carte réussis ; le SHA exécuté et les largeurs manuelles n'ont pas été précisés séparément. La phase 08.01 (organisation du code, documentation, dépendances et tests) est en cours ; la refonte graphique 08.02 n'a pas démarré.

## Ce qui fonctionne dans le profil fictif
Cockpit et navigation, 14 rôles déclarés, missions, données locales, Studio ordinaire et aperçu Creative autorisé, CRM/commerce, Automation simulée, Marketing G4 par preuves natives, distribution de développement en lecture seule. Les tests démontrent des parcours précis, pas une entreprise autonome ni des droits commerciaux. Les 65 contrôles manuels n'ont pas tous été effectués.

## Comment essayer
[Guide Windows et VS Code](RECETTE_LOCALE.md). Utiliser un dossier et un profil fictifs neufs, Python 3.11, dépendances verrouillées et FFmpeg/FFprobe. Lancer uniquement outils.demo_locale. Ne pas utiliser le nouveau code 08.01 avant qualification. Ne jamais copier les clés, la configuration ou les documents réels. Le lien d'accès local est personnel et à usage unique.

## Ce qui reste à faire
- 08.01 : revue du code par domaines, documentation, verrou navigateur source, décisions d'intégration et de conservation des références, qualification.
- 08.02 à 08.09 : design system, cockpit, ventes, gestion, Studio/Creative, Automation, ressources/infrastructure, qualification finale.
- Validation humaine de l'ensemble des interfaces ; prérequis opérationnels, licences, droits, sécurité et commercialisation distincts. Pas d'installateur final avant validation.

## Risques et décisions du propriétaire
Les délais de réception S6 réduisent le risque de connexions lentes sans garantie contre tout processus local hostile ; les limites d'import sont documentées. Les preuves P4 ne sont pas une certification juridique ni une construction reproductible octet à octet. Le propriétaire a approuvé la séparation des dépendances, la conservation de l'historique de la PR #9 et des branches sources. Le verrou navigateur source est candidat et doit être qualifié. Aucun tag ni règle n'est autorisé actuellement. Pas de fusion, activation, dépense, envoi, publication, migration/restauration réelle ni rendu Creative réservé.

## Où vérifier
[Matrice 68 exigences](CHANTIER_08_SUIVI.md) · [cahier directeur V1.0](CHANTIER_08_CAHIER_DES_CHARGES.md) · [preuves 08.00](STABILISATION_08_00.md) · [architecture 08.01](ARCHITECTURE_08_01.md) · [parcours manuel](PARCOURS_MANUEL_WINDOWS.md) · [PR #9](https://github.com/Ax-07/Ax-07-Claude-AI-Entreprise-v-gpt/pull/9).

Glossaire : SHA = identifiant exact d'une version Git ; CI = tests automatiques sur GitHub ; PR = proposition de changements non fusionnée ; artefact = fichier produit par la CI ; SBOM = inventaire des composants ; profil fictif = données jetables sans effets réels ; P4 = distribution de développement, pas un installateur final.

### Avancement du 02/12 (08.01)
Premier lot c0c86329aaad64a4ec5c5143927bec9c6157b461 : CI 46858046839, 4410 tests, neuf jobs, sept archives indépendamment vérifiées. Le code à utiliser pour une recette PC reste 3f3c23a. Les trois orientations sont approuvées ; la nouvelle CI du verrou navigateur source et du petit nettoyage P4 reste à qualifier. Lire [revue 08.01](REVUE_08_01.md). Ne pas passer à 08.02. Pour vérifier la lisibilité : identifier la version de recette, le lanceur fictif et les actions interdites ; aucun test manuel supplémentaire présumé.
