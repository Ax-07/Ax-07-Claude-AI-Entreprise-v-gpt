# Journal
2026-11-30 : audit phase A accepté ; branche integration-business-management créée depuis fa5af3acaec2b3f052a983c94bb463eaa9db0a3b après revérification CI 46285646408. Aucun autre ref modifié, aucun appel métier externe. Documentation initiale ; développement B1 séparé.

2026-11-30 : B2 initial : garde transversal, CSV, tags, fusion, historique détaillé, démonstration isolée ; tests ajoutés. CI B1 partielle au début (Linux 3/3 et Chromium verts, Windows en cours), aucune activation externe.

CI B1 46431201610 terminée success : 7/7 jobs, 360 tests sur chacune des six matrices Python/OS, Chromium réussi. Revue B2 : correction du garde alias côté CRM, adaptation explicite du test STOP inconnu (nouveau comportement plus protecteur), tests complémentaires.

Revue finale B2 : refus des destinataires SMTP multiples/ambigus, garde des propositions de livraison, rattachement legacy tardif tracé ; nouveaux tests. La CI intermédiaire est supersédée par la tête finale.

B3 : migration atomique, graphe d'identités, admission SMTP sérialisée, garde restauration conservateur, preuve append-only, tests interprocessus. Aucun service réel activé.

B2 CI 46433569150 : 6 succès, Windows 3.11 annulé (12/12 tests CRM B2 déjà ok) par lancement B3. B3 XLSX sécurisé, UI Sales Center démo, tests API/Chromium, preuve opposition, restauration intégrale et corrections de revue. Pas de clôture B.

Recette B3 : CI 46436398549 six matrices 388 tests réussis, Chromium échec strict mode locator ambigu, corrigé sans réduire les assertions. Revue résiduelle : remplacement SQL des preuves, formules Unicode, coordonnées XLSX ; tests et parcours renforcés. Validation complète attendue.

Recette B3 : collisions d'identifiants legacy et alias durcies, préparation de restauration préservant staging antérieur, refus des sidecars non manifestés et contrôle tardif de preuves. Tests associés. Audit hors ligne, pas de clôture B tant que CI et critères non validés.

CI 46438242967 : Chromium progresse jusqu'au téléchargement ; lecture openpyxl du chemin sans extension corrigée par flux binaire. Journaux bruts isolés de la copie SQLite cohérente ; CSV malformé 400. Tests maintenus, phase B ouverte.

CI 46438929053 / e02b5ed : succès intégral 7/7, 395 tests par matrice, Chromium et artefact 15387552456. B4 : entreprises, profils, affiliations, historique, filtres et tri dans Sales Center démo ; tests service/API/Chromium et recette responsive ; matrice des critères restants dans PHASE_B4.md. Pas de clôture B ni lancement C.

B4 CI 46441210826 7/7, 402 tests par matrice, Chromium entreprise et responsive, 10 fichiers. B5 : pagination SQL, échanges v2, références, preuves déclaratives et revue, contrôles de restauration, API/UI et tests. Contrats R07 lus sur socle a8151a0 ; R09 non livré. Phase B ouverte, C non engagée.

B5 CI 46443489766 : 7/7 succès, 408 tests par matrice, Chromium intégral et 10 fichiers. B6 : édition paginée, V3 archives/STOP, rapprochement preuves après fusion, références à curseurs, revues de conservation et tests. Contrats R07/R09 revus en lecture seule au socle a8151a0 ; R09 non livré. Phase B ouverte, aucune C ni activation.

B6 CI 46445521761 : 6/7, six matrices 414/414 ; Chromium strict mode Nom/Prénom à page 2. B7 : sélecteur exact, dossier de droits paginé et export JSON, références sortantes/ventes, transitions de conservation et tests. R09 désormais documenté sur socle 85b2bf5 (lecture seule), intégration production distincte. B ouverte, C non engagée.

CI B7 46447432495 : 7/7, 419 tests par matrice, Chromium intégral et 10 fichiers. Clôture logicielle B locale. Socle 500f2a4 R07/R09/P2 lu sans écriture. C engagé : pipeline, 12 étapes, opportunités, CAS, Kanban, rappels, prévision, références documentaires, tests API/interprocessus/Chromium. Nouvelle CI attendue. Aucune activation, fusion ou dépense.

CI C 46449968912 / 6a289ed : 7/7, six matrices 426 tests, Chromium intégral et artefact 15392832540 (13 fichiers). Aucun défaut bloquant B. Complément C : cohortes mensuelles, étapes/transition dédupliquées, prévisions par horizons disjoints et réconciliation centimes, UI et tests Python/API/Chromium. Nouvelle CI requise avant clôture C ; D non engagée.

C CI finale 46451794146 : 7/7 et sept journaux, 430 tests par matrice, Chromium intégral (13 fichiers). Clôture C locale. D : offres historiques référencées, versions tarifaires, devis figés et montants centimes, PDF par moteur isolé, acceptation simulée, conversion atomique idempotente et objectif paused, UI et tests. Contrats socle 6e69825 lus sans écriture. Aucun paiement, appel payant, activation réelle ni fusion. D ouverte.

D1 CI 46454806697 : 4/7, sept journaux, trois Linux 440/440 et Chromium (PDF réel, 15 fichiers), trois Windows 1 erreur encodage pdftotext. Correctif -enc UTF-8 strict. Compléments D : variantes/options/promotions, duplication, coûts/marges, opportunités, historique, versions de livrables texte et décisions qualité, UI et tests Python/API/Chromium. Nouvelle CI attendue, D ouverte, E non engagée. B/C non rouvertes, aucune activation réelle, fusion ou appel payant.

CI D finale 46457247851 : sept journaux, 7/7, 446 tests par matrice, PDF Windows UTF-8 confirmé, archive Chromium 15396223666 téléchargée et deux PDF relus. D clôturée logiciel local, B/C non rouvertes. Socle 57b09b0 R05/R07/R09/P2 lu sans écriture. E engagé : factures versionnées, acompte/solde/avoir, sales exact cents démo, intentions et événements fictifs, réconciliation, PDF et tests. Pas de transport, activation, paiement réel ni fusion.

E1 CI 46461618653 : sept journaux, 7/7, 455 tests par matrice, artefact 15397673321 SHA-256 vérifié, deux PDF E1 relus indépendamment. E2 développé : avoir après règlement, remboursement négatif dans sales démo existant, liens reçu/avoir et limites, événements désordonnés, historique paginé/exports CSV JSON, Origin exact, tests et Chromium. Socle 6e50a0a lu sans écriture. E ouverte en attente CI, F non engagée, B/C/D non rouvertes, aucune activation ni fusion.


## Clôture logicielle E — preuves finales
CI 46464408563 / 74ab7b468187671fae3a0ef519bedcd58be59634 : sept jobs et journaux, six matrices 459 tests OK sans skip (2754), Chromium réel avec remboursement et exports, artefact 15399429658. Qualification croisée native du même commit CRM par le socle 7e714b45ac0c1a68dae3f1456f0faa60b060e40e, CI 46468569586 : sept journaux, 530+9 tests par matrice, 3234 exécutions, 54 recettes natives, zéro skip, FFmpeg/FFprobe réels, Chromium. Les recettes test_billing_and_native_cloud_references_survive_roundtrip et test_legacy_and_native_receipt_tampering_refused valident le paiement 358, avoir/remboursement 120, net 238, reçus signés, rejeu, intégrité du commun, restauration des stores manquants et refus de l'archive altérée. P2 conserve le contrôle de restauration ; aucun coordinateur parallèle. E clôturée logiciel fictif local, B/C/D non rouvertes. Les limites de production et conformité réglementaire précédemment documentées demeurent. F engagé.

F : premier lot indicateurs CRM/pipeline/devis/commandes et règlements, lecture d'un snapshot mémoire unique, réconciliation des projections E, regroupement des reçus par mois, UI Finance Center, tests et Chromium. 463 tests attendus par matrice. Nouvelle CI à constater ; aucun appel payant, fusion ni activation.

F compléments : rapport v2 périodes égales, rapprochement flux cumulés, cohortes devis/opportunités, ventilation par offre/frais, coûts/marges estimés et absence de coût réalisé imputable, exports et UI, 4 tests supplémentaires (467 attendus), Chromium enrichi. F ouverte. E non rouverte, aucun moteur parallèle ni activation.

Qualification F1 : CI 46472746961 / f4f2cc01db7cda2bd3fa601d1687cc083139f943, 7/7 jobs et sept journaux vérifiés, six suites de 463 tests (2778/2778, zéro skip signalé), 24/24 nouveaux tests F1, Chromium artefact 15402469830 (téléchargement indépendant non effectué). F1 validé, E et B/C/D non rouvertes. Compléments F v2 à qualifier. Socle PR #3 eb0ed97e61f369e052251844a392bccfc880554a relevé en lecture seule ; pas de modification des contrats P0/R05/R07/R09/P2.

Qualification F2 : CI 46474109499 / 069ee7a2f40e977f5b6d9b70e8757e388922f812 : 7/7 jobs et sept journaux consultés, six suites de 467 tests (2802), zéro skip signalé, Chromium réussi. Artefact 15403523717 téléchargé, 25 fichiers, 4810885 octets, CRC OK, SHA-256 recalculé 59fff808ec67c3d7800760fddd89b0af0cf9435004f9c550ce3d7f97850908b5 identique. CSV/JSON 247/247 valeurs exactes, 358 TTC = 328 + 30, brut 351 - remboursement 51 = net 300, avoirs 58, créance/restitution 0. Deux captures 1440x1000 ouvertes ; les tableaux inférieurs n'étaient pas visibles. F2 validé, F reste ouverte.

Compléments F3 : cohortes de commandes sur mois de création avec soldes actuels, échéancier disjoint des créances, qualité du dernier livrable via service natif (jamais satisfaction client), indisponibilité explicite CAC et satisfaction sans source qualifiée. Rapprochement cohortes/total et échéancier/solde. Rapport v3 additif, exports existants. Invalidation du panneau après changement de dates ou rechargement du tableau de facturation, refus d'affichage d'une réponse devenue obsolète. Captures ciblées de l'ensemble des indicateurs 375/768/1440, test absence de débordement mobile. Deux tests service, 469 tests obligatoires sans skip. E et B/C/D non rouvertes, aucune modification du socle. F non clôturée avant preuves de la nouvelle CI. Ordre officiel après F : I support essentiel avant MVP, puis G, pas G immédiatement.


Qualification F3 partielle : CI 46476390477 / 3e85de5, Chromium réussi ; archive 15404089780 téléchargée, 28 fichiers, 5572827 octets, CRC OK, SHA-256 recalculé 54b719b5a13a748ee44257c6715ee6a399b0443cb79d9f3a63b1d6314dafd2f4 identique ; 293/293 valeurs CSV/JSON. Cohorte 1 commande, 358 TTC, net 300, créance/restitution 0, qualité approuvée 1, satisfaction non disponible. Captures ciblées ouvertes : 1112x2692 (fenêtre 1440), 690x3295 (768), 329x4691 (375). Défaut démontré à 375 : fragmentation excessive des en-têtes, dates et montants dans tables à 7–8 colonnes malgré absence de débordement global. Correctif UI ciblé : lignes en cartes à libellés explicites jusqu'à 800 px, mêmes cellules et rôles de tableau, desktop inchangé ; recette Chromium vérifie 7 tables et largeur minimale de 90 px des deux zones de chaque cellule, visibilité et absence de débordement, captures complètes. Aucun changement de calcul, API, schéma ou permissions. F reste ouverte jusqu'à preuve CI et lecture visuelle ; I essentiel non engagé. 469 tests restent exigés sans exclusion.
