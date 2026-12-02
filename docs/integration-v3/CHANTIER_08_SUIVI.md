# Suivi des 68 exigences — chantier 08

La définition complète de chaque exigence reste dans le cahier directeur V1.0, conservé sans modification. Ce tableau suit la mise en œuvre, jamais une validation présumée. Voir STABILISATION_08_00.md.

| ID | État |
|---|---|
| UX-001 | contre-essai propriétaire 11/11 déclaré OK le 02/12 ; 1920/1440/390 smokes requalifiés CI 46851869162 ; SHA/largeurs manuelles non précisés |
| UX-002 | suspendue — proposition et maquette conservées ; aucune refonte autorisée |
| UX-003 | à traiter dans la phase prévue |
| UX-004 | écart fonctionnel à reproduire ; correction minimale possible sans refonte, pas de suppression d'alerte réelle |
| UX-005 | refonte esthétique suspendue ; seules corrections indispensables à l'utilisation autorisées |
| UX-006 | à traiter dans la phase prévue |
| UX-007 | à traiter dans la phase prévue |
| UX-008 | à traiter dans la phase prévue |
| UX-009 | à traiter dans la phase prévue |
| UX-010 | à traiter dans la phase prévue |
| UX-011 | à traiter dans la phase prévue |
| UX-012 | à traiter dans la phase prévue |
| UX-013 | à traiter dans la phase prévue |
| UX-014 | à traiter dans la phase prévue |
| UX-015 | à traiter dans la phase prévue |
| UX-016 | à traiter dans la phase prévue |
| UX-017 | à traiter dans la phase prévue |
| UX-018 | à traiter dans la phase prévue |
| UX-019 | à traiter dans la phase prévue |
| UX-023 | à traiter dans la phase prévue |
| UX-024 | à traiter dans la phase prévue |
| UX-020 | à traiter dans la phase prévue |
| UX-021 | à traiter dans la phase prévue |
| UX-025 | à traiter dans la phase prévue |
| UX-026 | à traiter dans la phase prévue |
| UX-027 | à traiter dans la phase prévue |
| UX-028 | à traiter dans la phase prévue |
| UX-029 | à traiter dans la phase prévue |
| UX-032 | à traiter dans la phase prévue |
| UX-033 | à traiter dans la phase prévue |
| UX-034 | à traiter dans la phase prévue |
| UX-035 | à traiter dans la phase prévue |
| UX-036 | à traiter dans la phase prévue |
| UX-037 | à traiter dans la phase prévue |
| UX-038 | à traiter dans la phase prévue |
| UX-022 | à traiter dans la phase prévue |
| UX-030 | à traiter dans la phase prévue |
| UX-031 | à traiter dans la phase prévue |
| UX-039 | à traiter dans la phase prévue |
| UX-040 | à traiter dans la phase prévue |
| UX-041 | à traiter dans la phase prévue |
| UX-042 | à traiter dans la phase prévue |
| UX-043 | à traiter dans la phase prévue |
| UX-044 | à traiter dans la phase prévue |
| UX-045 | à traiter dans la phase prévue |
| UX-046 | à traiter dans la phase prévue |
| UX-047 | à traiter dans la phase prévue |
| UX-048 | à traiter dans la phase prévue |
| UX-049 | à traiter dans la phase prévue |
| S1 | qualifié dans son périmètre — CI 46761695351 et régression 46851869162 ×6 |
| S2 | qualifié — encadrement POST, limites natives conservées, régression 46851869162 ×6 |
| S3 | qualifié en loopback — session distincte, R05 et veto Creative, régression 46851869162 ×6 |
| S4 | qualifié dans les routes visées — régression 46851869162 ×6 |
| S5 | qualifié — Chromium B8/P4, empreintes des deux bundles S6 recalculées ; CSS inline conservé |
| S6 | qualifié — option A, 15/60/600 s entrée, inactivité 30 s ; 18/18 nouveaux tests, 6/6 anciens, banc binaire et B8/P4 réussis ; pas de garantie anti-saturation générale |
| S7 | qualifié — confinement et empreintes, symlink/jonction refusés, régression 46851869162 ×6 |
| A1 | revue progressive 493 écarts/120 rapprochements, contrats et arbitrage acquis ; CI 46860571930 ; pas d'équivalence métier intégrale |
| A2 | convention, décisions et diff style distinct documentés et qualifiés CI 46860571930 |
| A3 | 284 conditions inchangées, politiques et parité runtime qualifiées CI 46860571930 |
| A4 | 35 candidats revus, retrait Path isolé qualifié ; rapport final 34 candidats, 15 fonctions longues inchangées |
| D1 | README/CONTINUITE cohérents ; qualification CI 46860571930, valeurs privées non présumées |
| D2 | exception approuvée ; verrou source 1.65.3/3.5.6 qualifié sur Linux et Windows, pip check OK ; verrous P4/crypto préservés |
| D3 | validée — lecture propriétaire déclarée 3/3 le 02/12, PR #9 commentaire 7342925323 |
| D4 | convention française adoptée, commits style et CI distincts |
| C1 | 13 références accessibles, ascendance six pins, têtes sources confirmées intactes ; stratégie approuvée, aucun tag/règle |
| C2 | CI 46860571930 : 9/9 checkouts exacts, 4410/4410, zéro skip, 7 ZIP indépendants |
| C3 | 22/22 git check-ignore en CI, 0 sortie suivie, rapport final identique |
| C4 | qualifié — CI 46851869162 4410/4410, 9/9, zéro skip, 7 ZIP vérifiés ; UX-001 propriétaire 11/11 déclaré |

**08.00 clôturée le 02/12/2026** sur la référence code `3f3c23ac11dd981fbd033bc2eb49eb347eb5add8` (CI 46851869162). Les 59 autres lignes sont inchangées. Cahier directeur V1.0 préservé. 08.01 non engagée ; recette manuelle complète et exploitation commerciale non validées. Voir STABILISATION_08_00.md pour les limites et preuves. Le commit documentaire de clôture n'est pas le SHA testé.

**08.01 engagée le 02/12/2026** : voir ARCHITECTURE_08_01.md et ETAT_DU_PROJET.md. 08.00 reste clôturée, 08.02 non engagée. Nouvelle CI et arbitrages humains nécessaires avant clôture.

Deuxième intervention 08.01 (02/12/2026) : CI 46858046839, 4410/4410, 9/9, zéro skip, 7 ZIP vérifiés ; décisions A1/D2/C1 approuvées sans fusion/tags/règles. Nouveau verrou source candidat et diff style isolé ; voir REVUE_08_01.md. Ne pas clôturer avant qualification et lecture D3. 08.00 préservée, 08.02 non engagée.

Qualification finale technique 08.01 (02/12/2026) : référence 037082f519eb0f941b20627fa42b33f7874cac9d, CI 46860571930, 4410/4410, 9/9, zéro skip, sept ZIP indépendants, verrou Linux/Windows réussi. **08.01 ouverte uniquement pour le contrôle de lecture D3**, non présumé. Les 57 autres exigences restent inchangées par cette mise à jour ; 08.00 préservée, 08.02 non engagée. Voir REVUE_08_01.md. Nouvelle tête documentaire distincte du SHA testé.

**08.01 clôturée le 02/12/2026** : onze exigences satisfaites ; CI technique 46860571930 (4410/4410, 7 ZIP indépendants) et CI documentaire 46863558100 (4410/4410, neuf journaux, sans nouvelle vérification indépendante des ZIP), D3 déclaré 3/3. Décision consignée PR #9. Référence PC 3f3c23a inchangée.

**08.02 engagée en préparation le 02/12/2026** : périmètre UX-002/004/005, [plan et maquette](DESIGN_SYSTEM_08_02.md), aucune refonte runtime avant approbation de la direction graphique. 08.00 et 08.01 clôturées, 08.03 non engagée.

**Orientation opérationnelle du 02/12/2026** : 08.02 graphique suspendue, références préservées, les autres exigences restent ouvertes selon leur état. Voir [ORIENTATION_OPERATIONNELLE.md](ORIENTATION_OPERATIONNELLE.md). Les 68 exigences ne sont ni supprimées ni déclarées réalisées par cette décision.
