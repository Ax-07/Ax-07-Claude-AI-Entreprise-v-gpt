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
