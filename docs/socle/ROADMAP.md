# Feuille de route
| Priorité | Lot | Critère de sortie |
|---|---|---|
| P0 | Confidentialité des journaux, sauvegarde/restauration | Tests de fuite, interruptions et intégrité |
| P1 | File de tâches, reprise, budgets, migrations | Concurrence, idempotence, plafonds et bases historiques testés |
| P2 | Contrats, configuration, modules, fournisseurs | Module fictif indépendant, compatibilité existante |
| P3 | Performance et UX | Mesures, parcours 375/768/1440 px |
| P4 | Distribution, démonstration, licences | Démarrage Windows/Linux sans GPU ni API payante |
| Sortie | Audit comparatif, PR non fusionnée | CI et risques résiduels documentés, validation PC distincte |

## Suivi de phase
P0 logiciel clos sur efca193 (CI 7/7, 400 tests par suite Python), recette matérielle séparée. P1 R03 engagé (acquisition, concurrence, récupération), CI à valider ; budgets et réconciliation restent dans les lots suivants.

R03 validé sur 1984a4c (7/7 CI, 407 tests par suite). R04 engagé : soldes transactionnels et Brave Search ; nouvelle CI nécessaire. R05 (réconciliation/expiration/retries) prochain chantier distinct.

R04 validé sur da76967 (7/7, 416 tests/suite). R05 engagé : registre et réconciliation, tests en attente ; quota et preuves de facturation externe à compléter. R07/R08/R09 non engagés.

R05 : quota et protection des réservations historiques implémentés, CI à valider avant R07. P0 logiciel reste clos.

R05 clôturé logiciel sur f59b278 (CI 7/7, 437 tests par suite). R07 engagé : autorisations structurelles, reçu de décision, reprise contrôlée et tests ; validation CI nécessaire. R08/R09 non engagés.

R07 : CI 0308bbd rouge sur une fixture d'identité incohérente (445/446 dans six suites), corrigée sans relâcher les droits ; circuit juridique durci et huit nouveaux tests. Attendre la nouvelle CI complète avant clôture R07 et engagement R08. R05 et P0 restent clos logiciellement.

R07 : CI 2223423 verte 7/7 (454 tests/suite). Défaut bloquant de correspondance matière/dossier identifié ; correction ciblée de transmission intégrale et snapshot, six tests supplémentaires. Clôture R07 et développement R08 conditionnés à CI nouvelle tête et absence de blocage. P0/R05 restent clos.

R07 : CI 1d17b03 rouge sur deux fixtures historiques ; corrections et trois contournements de transmission traités, deux tests ajoutés. Attendre la nouvelle CI complète avant clôture et R08. P0/R05 maintenus clos.

R07 : correction ciblée du test moteur sur c1b09e1, sans modification de code de production. Clôture R07 et engagement R08 conditionnés à CI verte de la tête suivante. P0/R05 restent clos logiciellement.

R07 clôturé logiciel sur 1f25126 (CI 7/7, 462 tests/suite). R08 engagé : acquisition, déduplication, récupération sans replay, contrôles et dix tests fictifs ; attendre CI de la nouvelle tête avant clôture R08. P0/R05 restent clos ; R09 non engagé.

R08 clôturé logiciel sur a8151a0 / CI 46440716029 : 7/7 jobs, 472 tests dans chacune des six suites Python, les dix tests R08 dans chaque suite, Chromium vert ; sept journaux récupérés et contrôlés. Limites GPU, descendants non coopératifs et vérification humaine maintenues. P0/R03/R04/R05/R07 restent clos sur leur périmètre.
R09 engagé : registre distinct par base, migration historique atomique et unique, refus versions inconnues, compatibilité sauvegardes et tests de concurrence/arrêt brutal fictifs. Clôture R09 conditionnée à la CI complète et à la revue des régressions.

R09 : CI 19b4c03 / 46444864763 terminée : Chromium vert, six suites de 481 tests (480 réussis, même échec test_chat.ChatTest.test_legacy_messages_grouped), sept journaux récupérés. Les neuf nouveaux tests R09, 21 tests de réconciliation financière et 40 tests sauvegarde passent dans chacune des six suites. Fixture chat historique corrigée avec vraie table pré-fils non versionnée, assertions conservées et seconde ouverture vérifiée. Le code courant chat.send lie déjà chaque message à son fil ; aucun retour aux migrations répétitives. Registre durci et quatre recettes ajoutées, 485 tests attendus ; nouvelle CI obligatoire. P2 reste conditionné à la clôture R09/P1.
