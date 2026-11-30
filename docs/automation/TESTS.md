# Tests phase B
Commande : python -m unittest discover -s tests -p test_automation.py -v
Tests : graphe et registre, cohérence IDs agents, rejet de champs/types/ports/cycles/limites, JSON strict, refus d'autorisation, création/versions/relecture/duplication, import/export désactivé et import inactif, garde SQLite, base étrangère, atomicité d'une modification invalide, concurrence de threads et de quatre processus réels.
Aucun réseau, secret, paiement, service externe, agent réel ou changement des tests préexistants. Bases temporaires. Le workflow Tests existant découvre automatiquement ces tests ; Chromium existant vérifie la non-régression V2 uniquement. Aucun écran Automation en phase B. CI de référence 46285646408 (7/7) ne valide pas les nouveaux commits. CI PR requise ; résultats consignés sur la PR et dans le journal après relevé.

Complément audit : fermeture explicite des connexions de fixtures Windows (les contextes sqlite3 ne ferment pas les connexions), test REPLACE avec recursive_triggers=OFF, migration v1 -> v2 sans perte, corruption tête/document, rejet des tuples Python et aller-retour export/import à la limite du document. Aucune assertion préexistante supprimée.

## Validation B
CI 46431155994 / a4abb19 : 7/7 jobs, 374 tests sur chacune des six suites Python (19 automation), Chromium réussi. Journaux des sept jobs vérifiés. B clôturée.
## Phase C
python -m unittest discover -s tests -p 'test_automation*.py' -v : fondations et 15 tests moteur, comprenant quatre processus concurrents, concurrence entre clés distinctes, corruption du lien de version et deux destructions de processus (avant/après commit). Les fixtures v1 et v2 sont reconstruites uniquement dans des bases temporaires ; aucune migration destructive en production. La nouvelle CI doit confirmer l'ensemble. Le smoke Chromium reste celui de V2 ; aucune UI Automation en C.

## Validation C
CI 46433392411 / 206a7eb : 7/7 jobs, 389 tests par suite Python (34 automation), Chromium réussi ; sept journaux vérifiés. C clôturée.
## Phase D
17 tests supplémentaires dans test_automation_governance.py : intersection des portées et cible agent, défaut/refus réel, validation exacte et séparée, anti-rejeu, expiration, révocation, migration v3, budgets globaux et workflow/run, concurrence threads/processus, changement jour/mois UTC, annulation et arrêt brutal après claim, réconciliation, immuabilité des enregistrements, intégration control.approval. 51 tests automation attendus au total, 406 tests par suite Python si tous découverts. Commande python -m unittest discover -s tests -p 'test_automation*.py' -v. Fixtures uniquement ; CI de tête requise.

## Validation D
CI 46436461598 / b56e1dd : 7/7 jobs, 406 tests par suite Python (51 automation dont 17 gouvernance), Chromium réussi. Sept journaux vérifiés. D clôturée.
## Phase E
8 tests HTTP réels sur port loopback dans test_automation_http.py : session/origine/CSRF, taille et JSON stricts, CAS concurrent, catalogue et historique, échange opt-in, simulations versionnées, refus des modes réels et des runs gouvernés, pagination. 59 tests automation attendus, 414 tests par suite Python si tous découverts. Chromium existant étendu : navigation Automation, création, ajout, erreur de graphe, connexion, déplacement pointeur/clavier, sauvegarde et version immuable, pause/reprise et sortie fictive, duplication ; capture automation-1440.png. La syntaxe du JS dédié a été vérifiée dans V8, sans exécution DOM locale. CI de tête obligatoire. Aucun appel fournisseur.

## Validation E
CI 46440046724 / 5ff0a92 : 7/7 jobs, 414 tests sur chaque suite Python (59 automation dont 8 HTTP), Chromium éditeur success. Sept journaux examinés. E clôturée.
## Phase F
9 nouveaux tests dans test_automation_supervision.py : journal persistant et immuable, rollback d'étape et événement, migration V4, CAS de commande entre quatre processus et quatre requêtes HTTP, pagination, filtres, comparaison, diagnostics sans exception brute, exclusions et contrôles de session. Les tests de migration antérieurs reconstruisent toujours les anciens schémas dans des bases temporaires ; ajout de la suppression des nouveaux triggers uniquement dans ces fixtures. Tests existants de contrôle HTTP adaptés au contrat CAS obligatoire, mêmes assertions de cycle de vie. 68 tests automation et 423 tests par suite Python attendus. Chromium couvre en plus ports directs, seconde simulation annulée, supervision, journal, filtres et comparaison ; capture automation-supervision-1440.png. Syntaxe JS vérifiée en V8, pas de test DOM local complet. CI requise.

## Validation F
CI 46442589071 / c241136 : 7/7 jobs, 423 tests par suite Python (68 automation dont 9 supervision), Chromium success, artefact 15391200313. Sept journaux examinés. F clôturée.
## Phase G
11 nouveaux tests dans test_automation_scheduler.py : DST Europe/Paris (heure inexistante/double), calendrier, absence de rattrapage, horloge reculée, révision immuable, événement dédupliqué/inactif/busy, refus mode réel et schémas inconnus, concurrence d'échéance par huit threads et quatre processus, événements entre quatre processus, arrêt forcé avant/après commit, migration V5, protections SQL et quatre requêtes HTTP concurrentes. Les fixtures de migration anciennes sont adaptées à V6 sans suppression d'assertions. 79 tests Automation, 434 tests par suite Python attendus. CI Windows installe tzdata==2025.2 (données IANA gratuites) pour tester Europe/Paris, Linux utilise les données système. Chromium étendu au planificateur fictif, création en pause, armement, injection/rejeu, pause/désactivation, calendrier, capture automation-scheduler-1440.png. Pas de test Python/DOM local complet ; syntaxe JS vérifiée en V8. CI de tête requise.

## Validation G
CI 46445261514 / 8729cbd : 7/7 jobs, six suites de 434 tests dont 79 automation (11 scheduler), Chromium success (artefact 15391098111). Sept journaux examinés. G clôturée.
## Phase H
9 nouveaux tests dans test_automation_directory.py : registre fermé et références, historique SQL immuable et CAS, intersection et refus par défaut, limites d'autonomie, chaque portée D, invalidation des approbations par révision H, concurrence entre quatre processus, migration V6, sécurité et concurrence HTTP. Les anciennes fixtures de migration sont adaptées à V7 sans suppression d'assertions. 88 tests Automation et 443 tests par suite Python attendus. Chromium étendu à l'annuaire : profils, équipe, membres, affectations, versions, refus d'une évaluation sans politique fictive, capture automation-directory-1440.png. Syntaxe JS contrôlée en V8 ; pas d'exécution locale complète Python/DOM. CI de tête requise.

## Correction H
Deux nouveaux tests dans test_automation_http.py : répétition de refus exacts 401/403 avec corps JSON borné sans effet et contrôle de la consommation brute (longueur unique, transfert interdit, plafond, délai, corps déjà lu). 90 tests Automation et 445 tests par environnement Python attendus. La CI 46447871372 ne permet pas la clôture H ; nouvelle CI requise.

## Validation corrective H
CI 46449489386 / 4d91bac : sept jobs verts et sept journaux consultés ; 445 tests recensés par environnement, 90 Automation réussis chacun, 12 tests vidéo ignorés sur Windows 3.10 faute de FFmpeg. Les deux tests correctifs et le test planificateur précédemment défaillant passent sur chaque OS/Python ; Chromium artefact 15393561951. H clôturée dans son périmètre Automation.
## Phase I
8 tests supplémentaires dans test_automation_business_exchange.py, six adaptateurs, protection des références/versions, refus par défaut, exclusion des fixtures D, concurrence quatre processus et quatre requêtes HTTP, immuabilité SQL, rollback, migration V7 et redémarrage. Chromium étendu à la soumission et au rejeu du reçu mission, détail et capture automation-exchanges-1440.png. 98 tests Automation, 453 tests recensés par suite Python attendus. Les fixtures de migration historiques retirent V8 uniquement sur bases temporaires. Syntaxe JS contrôlée en V8 ; CI complète requise. L'absence de FFmpeg Windows 3.10 de la CI H doit être signalée et vérifiée au nouveau relevé ; aucune modification vidéo non démontrée.

## Validation I
CI 46452099013 / 14aa251 : 7/7 jobs et sept journaux examinés ; six suites de 453 tests OK, 98 Automation et 8 I réussis chacune. FFmpeg/FFprobe présents sur Windows 3.10/3.11/3.13 ; aucune exclusion FFmpeg sous Windows 3.10. Chromium success artefact 15393024854. I clôturée dans son périmètre fictif.
## Phase J
10 nouveaux tests dans test_automation_design.py : recettes déterministes, révisions et refus, comparaison et CAS de la cible, mise en page, champs protégés, injections et JSON/permissions inventées, quatre processus concurrents, deux propositions concurrentes sur même base, migration V8 et rollback/immutabilité, API propriétaire et quatre confirmations HTTP concurrentes. Fixtures de migration historiques retirent V9 sur bases temporaires uniquement. Chromium étendu à la création, révision, avant/après, confirmation, refus et injection ; capture automation-design-1440.png. 108 Automation et 463 tests recensés par environnement attendus. Syntaxe JS contrôlée en V8 ; pas d'exécution locale complète Python ou DOM. CI requise.

## Validation J
CI 46454881461 / 7b7f161 : 7/7 jobs et sept journaux examinés. Six suites de 463 tests recensés, 108 Automation et 10 J réussis chacune. Windows 3.11 : 12 tests vidéo ignorés faute de FFmpeg/FFprobe ; aucun Automation ignoré. Chromium success artefact 15395503052. J clôturée dans son périmètre fictif.
## Phase K
12 nouveaux tests dans test_automation_library.py : quatre recettes, aperçu et instanciation exacte, versions/duplication, CAS et concurrence, rejet de paramètres/permissions/modes, import/export strict, quatre processus concurrents sur l'instance, rollback/migration/immutabilité, quatre connecteurs, références incompatibles, rejeu concurrent, sécurité HTTP et concurrence. Chromium étendu aux révisions/duplication, aperçu/confirmation/rejeu du template, refus d'export par défaut et catalogue/confirmation/rejeu connecteur. Captures automation-library-1440.png, automation-connectors-1440.png attendues. 120 Automation et 475 tests recensés par environnement attendus. Fixtures historiques retirent V10 uniquement sur DB temporaires. Syntaxe JS contrôlée en V8, aucune suite Python/DOM complète exécutée localement ; CI requise. Vérifier la disponibilité FFmpeg et signaler toute exclusion vidéo.
