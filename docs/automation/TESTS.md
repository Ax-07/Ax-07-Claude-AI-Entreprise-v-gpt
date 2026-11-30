# Tests phase B
Commande : python -m unittest discover -s tests -p test_automation.py -v
Tests : graphe et registre, cohérence IDs agents, rejet de champs/types/ports/cycles/limites, JSON strict, refus d'autorisation, création/versions/relecture/duplication, import/export désactivé et import inactif, garde SQLite, base étrangère, atomicité d'une modification invalide, concurrence de threads et de quatre processus réels.
Aucun réseau, secret, paiement, service externe, agent réel ou changement des tests préexistants. Bases temporaires. Le workflow Tests existant découvre automatiquement ces tests ; Chromium existant vérifie la non-régression V2 uniquement. Aucun écran Automation en phase B. CI de référence 46285646408 (7/7) ne valide pas les nouveaux commits. CI PR requise ; résultats consignés sur la PR et dans le journal après relevé.

Complément audit : fermeture explicite des connexions de fixtures Windows (les contextes sqlite3 ne ferment pas les connexions), test REPLACE avec recursive_triggers=OFF, migration v1 -> v2 sans perte, corruption tête/document, rejet des tuples Python et aller-retour export/import à la limite du document. Aucune assertion préexistante supprimée.
