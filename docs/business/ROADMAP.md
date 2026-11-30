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
