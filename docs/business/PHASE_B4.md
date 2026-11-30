# B4 — Entreprises, fiches et recette des fondations CRM

Base e02b5ed : CI 46438929053 entièrement verte (6 x 395 tests et Chromium réel). Aucun changement externe, aucune fusion GitHub. Phase C conditionnée à la clôture B.

## Entreprises et profils

Migration additive dans la transaction CRM : type, secteur, site professionnel et adresse de l'entreprise ; profil contact (prénom, fonction, téléphone, site, secteur, adresse, responsable indicatif, notes, type, statut et préférence). Préférence non assimilée à consentement, responsable non assimilé à autorisation. Les champs sont bornés et traités comme texte non fiable. Sites HTTP(S) seulement, sans identifiants ; dans la démo, hôte .invalid obligatoire, aucun accès réseau.

Création et modification entreprise par révision, recherche, détection de doublons de nom NFKC/casefold/espaces (conservative, pas de fusion automatique d'entités juridiques), rattachement/détachement d'un contact, archivage si aucun contact actif, historique avant/après, conservation des liens historiques archivés. Déclencheurs SQLite protègent identités, archivage et rattachements actifs. Modification de nom d'un contact sans affiliation explicite conserve le lien. Fusion de profils différents non vides refusée pour résolution explicite ; les fiches sources ne sont jamais détruites.

Sales Center fictif : entreprises, profils détaillés, contacts archivés consultables, filtres type/statut/opposition/entreprise/archivage, recherche et tri. Liste bornée à 200 par état, 200 entreprises, pagination complète à développer. API authentifiée et protégée par les contrôles du serveur existant ; aucune route CRM réelle, aucune action externe. Les sites ne sont pas des liens actifs. Les champs de profil et l'affiliation ne sont pas encore transportés par le format d'échange CSV/XLSX historique (4 colonnes), qui reste compatible ; les exports ne constituent pas une sauvegarde exhaustive.

Tests entreprises, déduplication, révision, rattachement/archivage concurrent, profils, fusion, réouverture, API isolée et Chromium (cycle entreprise, filtre, historique, archivage et responsive). Nouvelles assertions, aucune suppression de recette.

## Matrice du cahier des charges (sections 6, 30, 32, 34, 36)

- Modèle, contacts et entreprises : implémentés en service local et UI démo ; validation de cette tête attendue.
- Recherche, filtres, tri, segmentation par tags : implémentés dans la vue bornée ; pagination serveur et tri global à compléter.
- Import/export CSV et Excel : profil 4 colonnes validé sur B3 ; extension à tous les champs, entreprises, associations, tags et export de droits RGPD à concevoir avec schéma versionné.
- Doublons, fusion, archivage, historique, opposition : B3 validé, B4 ajoute protection entreprise et profils ; nouvelle CI attendue.
- Historique des échanges et documents associés : rapprochement legacy et références à concevoir sans dupliquer inbox, fichiers ou preuves financières. Opportunités, commandes et factures relèvent des phases C/D/E.
- Base légale/consentement, droits RGPD et durée de conservation : préférence déclarative seulement, aucune autorisation de prospection ; registre de finalités/preuves, export et politique de conservation restent à documenter et implémenter avec le socle, sans effacement irréversible non autorisé.
- Démonstration : séparation du CRM confirmée sur B3, nouveaux parcours à valider. Cycle commercial complet relève des phases suivantes.
- R07/R09, restauration multi-dossiers offline et compatibilité multi-entreprises : intégration commune non certifiée. Aucune activation réelle.

Décision : phase B ouverte jusqu'à preuve des critères restants et CI B4 complète. Ne pas engager C tant que ces conditions ne sont pas satisfaites.

CI 46441210826 / 76c3385 : 7/7 réussis ; 402 tests par matrice, Chromium cycle entreprise sur ordinateur et rendu 768/375 sans débordement ; 10 captures/fichiers artefact 15389591496. B4 validé. Voir PHASE_B5.md pour les limites restantes.
