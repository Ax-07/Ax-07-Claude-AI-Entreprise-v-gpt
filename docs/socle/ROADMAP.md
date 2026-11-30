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

CI 85b2bf5 / 46446074713 terminée en succès : 7/7 jobs, six suites de 485 tests chacune, Chromium vert ; sept journaux récupérés et contrôlés. Les dix tests de migrations, trois recettes R09 de sauvegarde/restauration, 21 tests R05 et 43 tests P0 par suite réussissent ; fixture chat historique corrigée. Aucun défaut bloquant R09 démontré après revue. R09 et P1 clôturés logiciellement, P0 et autres clôtures maintenus. Recette propriétaire sur données réelles distincte.
P2 premier lot : config_version=1 (ancien format 0 accepté et normalisé uniquement en mémoire, extension inconnue préservée, future version refusée avant chargement .env/création dossiers), registre fixe et immuable des fournisseurs, construction LLM via clients existants, choix voix/clé raccordés au registre ; aucun changement de priorité auto, modèles, tarifs, transports, réservations ni API. Brave référencé comme métadonnée, transport inchangé. Contrat de module v1 : manifeste versionné, validation stricte, identifiants uniques, registre local explicite, services de lecture fermés délégués à run_tool et contrôles R07, aucune mutation de REGISTRY/ROLES, module indépendant demo_readonly non chargé automatiquement. Neuf tests fictifs ajoutés (494 attendus par suite). P2 reste ouvert : validation CI et extension coordonnée aux autres capacités/modules métier nécessaires ; pas de sandbox pour code Python de confiance, pas de chargement dynamique, pas de déploiement.

P2 reste ouvert : extension v2 services de lecture/écriture/proposition, port financier hôte à usage unique sur R05, 11 tests nouveaux. Validation CI et autorisation financière exacte, coordination sauvegardes et recettes des modules métiers restent nécessaires.

CI du premier lot P2 500f2a41 / 46447954339 : terminée, 7/7 jobs verts ; sept journaux récupérés, six suites de 494 tests chacune (2964 réussis), neuf tests P2, 21 R05, dix migrations R09 et 25 tests des suites approval_authorization/legal_authorization/legal_material par environnement ; Chromium vert. Aucune régression démontrée. Premier lot P2 validé logiciellement ; P0/P1 maintenus clos. Extension v2 publiée après fin de cette CI, 505 tests attendus par suite. P2 reste ouvert jusqu'à validation des extensions et des contrats manquants (autorisation exacte liée au reçu financier, intégration coordonnée des branches métiers et sauvegardes).

## P2 — troisième lot
CI 46450096306 / 6e69825 : 7/7 jobs verts, sept journaux récupérés, six suites de 505 tests (3030 réussis), 20 tests P2, 21 R05, 10 R09, 25 tests des suites d'autorisations et relecture, 43 sauvegardes P0 par environnement. Chromium vert. Aucune régression démontrée. P2 v2 validé sur son périmètre, P0/P1 maintenus.
P2 troisième lot : action module_finance_simulation uniquement fictive, proposition hôte via approvals existantes ; GET/POST /api/module-finance/<id> sous session existante, POST exige Origin exact, X-AI-Studio et empreinte de la demande, décision approve/reject (révocation avant consommation). Pas de validation générique. Paramètres exacts : version, mode, module, opération, agent, tâche, tentative, commande, modèle fixe, micro-USD, quota zéro, échéance 15 min, ID opaque/révision/empreinte SHA-256 du contenu fictif. Relecture R07 et état courant vérifiés. BudgetGuard vérifie et consomme l'approbation dans la transaction R05 de réservation, lie result=R05:<id>, conserve le reçu unique ; aucun transport ni nouveau schéma. L'ancien port v2 demeure un port de recette de confiance sans autorisation réelle ; le modèle p2-simulation et le namespace module:p2:authorized exigent la nouvelle preuve. Protection des références fictives sans résolution de chemins ni droits médias réels. Coordination : module_access réutilise la barrière P0 ; sauvegarde/restauration globale refuse les stores dédiés connus non couverts, restauration refuse tout historique P2 différent ou non terminal, même --force. La sauvegarde reste possible pour diagnostic d'état non terminal. Pas de procédure de restauration coordonnée des stores dédiés implémentée, pas de protection si le registre courant entier a disparu, accès non coopératif hors garantie. Interface propriétaire API uniquement, pas d'écran ni activation réelle.
Lecture seule des têtes : Studio 95d118b (SQLite dédié, CAS, média), Cloud ffe1f1c (backup_bridge/finance_owner, namespace creative:r05, protocole distinct), Automation 14aa251 (ports provisoires, automation.db), CRM 3ec9379 (CRM et restore_guard), distribution e621860 (lanceur consultation seule), ComfyUI 671a4a7 (loopback strict). Pas de recette interbranches, ni fusion. La sauvegarde globale refuse désormais explicitement les stores dédiés non couverts : le bridge Cloud doit être coordonné avant adoption du nouveau contrat, aucun contournement implicite. Reste à traiter les références réelles, registres absents/rollback complet, port d'autorisation réelle et sauvegarde multi-store avec preuves.
8 nouveaux tests fictifs ; 513 attendus par environnement. P2 non clos, P3 non engagé. CI de la nouvelle tête requise.
