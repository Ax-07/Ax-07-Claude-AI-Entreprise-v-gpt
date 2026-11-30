# Roadmap
A audit/conception accepté ; B CRM (B1 stockage, contacts/entreprises, historique, opposition, projection legacy ; B2 import/export, tags, fusion, UI et intégration), C pipeline, D catalogue/devis/commandes PDF, E facturation/paiements simulés, F indicateurs, I support essentiel avant MVP, G marketing, H emails/social simulés, I support avancé, J e-commerce, K GPT/workflows, L intégration/audits.
Recette MVP : entreprise, prospect, qualification, opportunité, mouvement pipeline, sélection offre, devis PDF, acceptation simulée, commande, paiement simulé, mission, livrable vérifié, facture démo, livraison simulée, satisfaction, indicateurs, historique. Zéro réseau/clé/dépense. Chaque lot : tests, CI, commits, docs, PR brouillon, aucune fusion. Pas de lancement réel sans autorisation séparée.

État vérifié : B clôturée logiciel local au commit 9643a0a, CI 46447432495 verte 7/7. C engagé, voir PHASE_C.md ; recette C non encore certifiée. Prérequis production distincts dans PHASE_B7.md.

C : premier lot validé 7/7 (46449968912, 426 tests par matrice). Complément statistiques cohorte/horizon livré, validation attendue avant clôture C et démarrage D. B non rouverte.

C clôturée logiciel local : CI 46451794146 / 3ec9379, 7/7, 430 tests par matrice. D engagé : catalogue versionné, devis et PDF fictifs, conversion non payée et mission en pause ; recette D attendue, voir PHASE_D.md. E non engagée.

D : D1 recette partielle 4/7 (PDF Chromium réel et 440 tests Linux ; défaut encodage Windows corrigé), compléments fonctionnels et nouvelle CI à valider. E non engagée. B/C restent clôturées.

D clôturée logiciel local : CI 46457247851 / 7c8d514, 7/7, 446 tests par matrice, 2 PDF indépendamment vérifiés. E engagé : factures/acomptes/avoirs versionnés, règlements fictifs ancrés dans sales démo, événements fermés et réconciliation, voir PHASE_E.md. CI E à valider, F non engagée.

E1 validé sur CI 46461618653 / eac4156 (7/7, 455 tests par matrice, PDF indépendamment contrôlés). E compléments remboursements, avoirs après paiement, historique/export et permissions développés ; recette E2 requise. F non engagée.

E clôturée logiciel fictif local : CI 46464408563 (459 x6, 7/7) et qualification native du commit exact par CI socle 46468569586 (539 x6, 7/7). F engagé : indicateurs transversaux sur copie mémoire, rapprochement exact, API/UI et recettes, voir PHASE_F.md. F non clôturée.

F compléments : périodes comparables, cohortes, ventilation offres, estimations et couverture, coûts réalisés non disponibles, exports agrégés CSV/JSON et UI. Nouvelle CI requise, F ouverte.

Qualification F1 : CI 46472746961 / f4f2cc01db7cda2bd3fa601d1687cc083139f943, 7/7 jobs et sept journaux vérifiés, six suites de 463 tests (2778/2778, zéro skip signalé), 24/24 nouveaux tests F1, Chromium artefact 15402469830 (téléchargement indépendant non effectué). F1 validé, E et B/C/D non rouvertes. Compléments F v2 à qualifier. Socle PR #3 eb0ed97e61f369e052251844a392bccfc880554a relevé en lecture seule ; pas de modification des contrats P0/R05/R07/R09/P2.

Qualification F2 : CI 46474109499 / 069ee7a2f40e977f5b6d9b70e8757e388922f812 : 7/7 jobs et sept journaux consultés, six suites de 467 tests (2802), zéro skip signalé, Chromium réussi. Artefact 15403523717 téléchargé, 25 fichiers, 4810885 octets, CRC OK, SHA-256 recalculé 59fff808ec67c3d7800760fddd89b0af0cf9435004f9c550ce3d7f97850908b5 identique. CSV/JSON 247/247 valeurs exactes, 358 TTC = 328 + 30, brut 351 - remboursement 51 = net 300, avoirs 58, créance/restitution 0. Deux captures 1440x1000 ouvertes ; les tableaux inférieurs n'étaient pas visibles. F2 validé, F reste ouverte.

Compléments F3 : cohortes de commandes sur mois de création avec soldes actuels, échéancier disjoint des créances, qualité du dernier livrable via service natif (jamais satisfaction client), indisponibilité explicite CAC et satisfaction sans source qualifiée. Rapprochement cohortes/total et échéancier/solde. Rapport v3 additif, exports existants. Invalidation du panneau après changement de dates ou rechargement du tableau de facturation, refus d'affichage d'une réponse devenue obsolète. Captures ciblées de l'ensemble des indicateurs 375/768/1440, test absence de débordement mobile. Deux tests service, 469 tests obligatoires sans skip. E et B/C/D non rouvertes, aucune modification du socle. F non clôturée avant preuves de la nouvelle CI. Ordre officiel après F : I support essentiel avant MVP, puis G, pas G immédiatement.


Qualification F3 partielle : CI 46476390477 / 3e85de5, Chromium réussi ; archive 15404089780 téléchargée, 28 fichiers, 5572827 octets, CRC OK, SHA-256 recalculé 54b719b5a13a748ee44257c6715ee6a399b0443cb79d9f3a63b1d6314dafd2f4 identique ; 293/293 valeurs CSV/JSON. Cohorte 1 commande, 358 TTC, net 300, créance/restitution 0, qualité approuvée 1, satisfaction non disponible. Captures ciblées ouvertes : 1112x2692 (fenêtre 1440), 690x3295 (768), 329x4691 (375). Défaut démontré à 375 : fragmentation excessive des en-têtes, dates et montants dans tables à 7–8 colonnes malgré absence de débordement global. Correctif UI ciblé : lignes en cartes à libellés explicites jusqu'à 800 px, mêmes cellules et rôles de tableau, desktop inchangé ; recette Chromium vérifie 8 tables et largeur minimale de 90 px des deux zones de chaque cellule, visibilité et absence de débordement, captures complètes. Aucun changement de calcul, API, schéma ou permissions. F reste ouverte jusqu'à preuve CI et lecture visuelle ; I essentiel non engagé. 469 tests restent exigés sans exclusion.
