# État du projet — Command HQ V3

## Où en sommes-nous ?
La stabilisation technique 08.00 est terminée. La version de code de référence est **3f3c23ac11dd981fbd033bc2eb49eb347eb5add8**. [Qualification](https://github.com/Ax-07/Ax-07-Claude-AI-Entreprise-v-gpt/actions/runs/46851869162) : 9 jobs, 4 410 tests, 7 archives vérifiées, zéro skip. Le propriétaire a déclaré 11/11 contrôles de la carte réussis ; le SHA exécuté et les largeurs manuelles n'ont pas été précisés séparément. La phase 08.01 (organisation du code, documentation, dépendances et tests) est clôturée : qualification technique sur 037082f et lecture propriétaire 3/3. 08.02 graphique est suspendue par la nouvelle décision de direction. La [priorité opérationnelle](ORIENTATION_OPERATIONNELLE.md) est le profil de travail, les agents, les missions, les livrables et la persistance.

## Ce qui fonctionne dans le profil fictif
Cockpit et navigation, 14 rôles déclarés, missions, données locales, Studio ordinaire et aperçu Creative autorisé, CRM/commerce, Automation simulée, Marketing G4 par preuves natives, distribution de développement en lecture seule. Les tests démontrent des parcours précis, pas une entreprise autonome ni des droits commerciaux. Les 65 contrôles manuels n'ont pas tous été effectués.

## Comment essayer
[Guide Windows et VS Code](RECETTE_LOCALE.md). Utiliser un dossier et un profil fictifs neufs, Python 3.11, dépendances verrouillées et FFmpeg/FFprobe. Lancer uniquement outils.demo_locale. Conserver le dossier PC actuel ; si une nouvelle recette est demandée, suivre le guide épinglé à la référence 08.00. Ne jamais copier les clés, la configuration ou les documents réels. Le lien d'accès local est personnel et à usage unique.

## Ce qui reste à faire
- 08.01 : terminée, validation de lecture obtenue.
- 08.02 : [maquette et design system](DESIGN_SYSTEM_08_02.md) conservés, travaux graphiques suspendus.
- 08.03 à 08.09 : repriorisation par parcours opérationnels ; pas de refonte générale ni de nouvelle édition. Prévol local candidat, sans effet réel.
- Validation humaine de l'ensemble des interfaces ; prérequis opérationnels, licences, droits, sécurité et commercialisation distincts. Pas d'installateur final avant validation.

## Risques et décisions du propriétaire
Les délais de réception S6 réduisent le risque de connexions lentes sans garantie contre tout processus local hostile ; les limites d'import sont documentées. Les preuves P4 ne sont pas une certification juridique ni une construction reproductible octet à octet. Le propriétaire a approuvé la séparation des dépendances, la conservation de l'historique de la PR #9 et des branches sources. Le verrou navigateur source est qualifié sur Linux et Windows. Aucun tag ni règle n'est autorisé actuellement. Pas de fusion, activation, dépense, envoi, publication, migration/restauration réelle ni rendu Creative réservé.

## Où vérifier
[Matrice 68 exigences](CHANTIER_08_SUIVI.md) · [cahier directeur V1.0](CHANTIER_08_CAHIER_DES_CHARGES.md) · [preuves 08.00](STABILISATION_08_00.md) · [architecture 08.01](ARCHITECTURE_08_01.md) · [parcours manuel](PARCOURS_MANUEL_WINDOWS.md) · [PR #9](https://github.com/Ax-07/Ax-07-Claude-AI-Entreprise-v-gpt/pull/9).

Glossaire : SHA = identifiant exact d'une version Git ; CI = tests automatiques sur GitHub ; PR = proposition de changements non fusionnée ; artefact = fichier produit par la CI ; SBOM = inventaire des composants ; profil fictif = données jetables sans effets réels ; P4 = distribution de développement, pas un installateur final.

### Avancement du 02/12 (08.01)
La référence technique 08.01 est `037082f519eb0f941b20627fa42b33f7874cac9d` : [CI 46860571930](https://github.com/Ax-07/Ax-07-Claude-AI-Entreprise-v-gpt/actions/runs/46860571930), neuf jobs, 4 410 tests réussis, sept archives vérifiées indépendamment. Le moteur n'a pas changé depuis 08.00. Pour le PC, utiliser la version indiquée tout en haut, 3f3c23a, et non le SHA des preuves d'architecture. Les preuves techniques sont dans [REVUE_08_01.md](REVUE_08_01.md). 

### Vérification de lecture (D3)
Le propriétaire a confirmé le 02/12 la compréhension des trois points (version PC, lanceur et données fictives, restrictions) : 3/3 déclarés. [Preuve dans la PR #9](https://github.com/Ax-07/Ax-07-Claude-AI-Entreprise-v-gpt/pull/9#issuecomment-7342925323). 08.01 clôturée. Ce résultat ne valide pas les 65 contrôles manuels.

### Direction MVP
[Ordre de livraison et audit du socle](MVP_SOCLE.md) : socle prioritaire, Studio puis gestion commerciale ; ComfyUI abandonné comme exigence MVP, autres modules à réévaluer, installateur Windows en tout dernier. Prévol et cycle de vie CLI candidats, aucune qualification du nouveau SHA présumée. Référence PC inchangée.
