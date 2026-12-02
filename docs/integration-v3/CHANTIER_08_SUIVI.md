# Suivi des 68 exigences — chantier 08

La définition complète de chaque exigence reste dans le cahier directeur V1.0, conservé sans modification. Ce tableau suit la mise en œuvre, jamais une validation présumée. Voir STABILISATION_08_00.md.

| ID | État |
|---|---|
| UX-001 | contre-essai propriétaire 11/11 déclaré OK le 02/12 ; 1920/1440/390 smokes requalifiés CI 46851869162 ; SHA/largeurs manuelles non précisés |
| UX-002 | à traiter dans la phase prévue |
| UX-003 | à traiter dans la phase prévue |
| UX-004 | à traiter dans la phase prévue |
| UX-005 | à traiter dans la phase prévue |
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
| A1 | orientations approuvées ; 493 écarts, 120 rapprochements, sous-diffs post-lot6 et contrats revus ; pas d'équivalence métier intégrale |
| A2 | convention et décisions documentées, A1/D2/C1 approuvés ; diff style distinct et qualification candidate requise |
| A3 | 284 conditions, carte politiques et comparaisons server ; parité runtime sur premier lot, CI 46858046839 qualifiée |
| A4 | 35 candidats et 15 fonctions revus ; un import standard retiré dans diff isolé ; qualification requise |
| D1 | README/CONTINUITE cohérents ; revue documentaire et CI 46858046839 réussies |
| D2 | exception approuvée, verrou source 1.65.3/3.5.6 et hashes officiels candidat ; CI résolution et requalification requises |
| D3 | page publiée et contrôle de lecture interne ; lecture non spécialiste humaine restante |
| D4 | convention française adoptée, commits style et CI distincts |
| C1 | 13 références accessibles, ascendance six pins, stratégie approuvée ; aucune création de tag/règle |
| C2 | 9/9 checkouts exacts, 4410/4410, 7 ZIP indépendants c0c8632 ; requalification du nouveau SHA requise |
| C3 | 22/22 git check-ignore en CI, 0 sortie suivie ; preuves du premier lot acquises |
| C4 | qualifié — CI 46851869162 4410/4410, 9/9, zéro skip, 7 ZIP vérifiés ; UX-001 propriétaire 11/11 déclaré |

**08.00 clôturée le 02/12/2026** sur la référence code `3f3c23ac11dd981fbd033bc2eb49eb347eb5add8` (CI 46851869162). Les 59 autres lignes sont inchangées. Cahier directeur V1.0 préservé. 08.01 non engagée ; recette manuelle complète et exploitation commerciale non validées. Voir STABILISATION_08_00.md pour les limites et preuves. Le commit documentaire de clôture n'est pas le SHA testé.

**08.01 engagée le 02/12/2026** : voir ARCHITECTURE_08_01.md et ETAT_DU_PROJET.md. 08.00 reste clôturée, 08.02 non engagée. Nouvelle CI et arbitrages humains nécessaires avant clôture.

Deuxième intervention 08.01 (02/12/2026) : CI 46858046839, 4410/4410, 9/9, zéro skip, 7 ZIP vérifiés ; décisions A1/D2/C1 approuvées sans fusion/tags/règles. Nouveau verrou source candidat et diff style isolé ; voir REVUE_08_01.md. Ne pas clôturer avant qualification et lecture D3. 08.00 préservée, 08.02 non engagée.
