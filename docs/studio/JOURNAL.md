# Journal

2026-11-30 — phase B initiale : modèle v1, stockage dédié, historique, import local, API propriétaire et écran de gestion. La branche est isolée du socle P0 et de ComfyUI. Sauvegarde automatique = révisions SQLite ; sauvegarde globale et import/export portable restent à réaliser. Aucun modèle, service payant, fusion ou suppression de données existantes.

2026-11-30 — lot complémentaire : CI indépendante sur push studio, migration licences v2, verrou d'import, quarantaine non destructive et quota physique, archives portables et sauvegarde logique complète avec restauration dans un nouveau dossier. Le chevauchement avec V2 sur la ligne modal("Studio vidéo", ...) a été supprimé en déplaçant notre lien vers les onglets ; aucune fusion. Reste à vérifier la CI, les conflits effectifs, les conditions matérielles et l'intégration P0. Les sauvegardes globales et la planification ne sont pas modifiées.

2026-11-30 — diagnostic CI : deux fixtures SQLite laissaient leurs connexions ouvertes sous Windows. Fermeture explicite et ajout d'une recette complète avec médias synthétiques réels. Aucune modification du code métier ou des protections ; phase C conditionnée à la nouvelle validation.


2026-11-30 — phase B validée logiciel : 60500eb, 14/14 jobs, restauration réelle complète 12/12. Démarrage phase C1 : écran autonome, édition de pistes et clips, recherche/filtre, glisser-déposer, zoom, tête de lecture, inspecteur, sauvegarde transactionnelle. Moniteur de repérage seulement. Recette Chromium ajoutée. Aucune fusion ni modification du socle.


2026-11-30 — C1 validée : 5bc3cf3, 14/14 jobs. D1 : streaming local authentifié, HTTP Range, contrôle SHA-256, lecture native et horloge de projet. Tests HTTP et Chromium réels (WebM/WAV synthétiques). Pas de compositing ni rendu, aucun changement de socle. CI D1 à vérifier.


2026-11-30 — diagnostic D1 : Chromium réel réussi dans les deux workflows fa75031, régression Windows 3.13 du contrôle d'identité du fichier. Correction native par descripteur, tests de distinction de fichiers et renforcement de la recette synchronisation/persistance. Pas de contournement des vérifications. Phase E différée jusqu'à validation.


2026-11-30 — D1 validée : 1010928, 14/14 jobs. E1 engagé : moteur FFmpeg CPU modulaire, composition et mixage, file persistante, worker local explicite, progression et annulation, profils, validation FFprobe, tests et interface. Aucun changement des agents ou du socle, aucune fusion. Sauvegarde de la file et recette matérielle restent séparées.

2026-11-30 — E1 : CI e8e78c3, 8/14 jobs ; défaut d’arrêt Windows lors de l’annulation. Superviseur confiné par Job Object avant démarrage du descendant, arrêt confirmé avant nettoyage ; blocage si incertitude. Tests renforcés. Phase F non engagée avant validation.

2026-11-30 — E1 validée : 7b99408, 14/14 jobs, arrêt FFmpeg Windows 6/6. F1 engagé : format de document v2 rétrocompatible en lecture v1, effets audio/visuels, fondus, titres/sous-titres, inspecteur, rendu et tests. Test ciblé local FFmpeg réussi ; CI F1 à contrôler. Aucune fusion ni intervention sur le socle.

2026-11-30 — F1 : 13/14 jobs verts sur 9cf43e3, effets et archives 12/12, Chromium 2/2. Un défaut de nettoyage après annulation Windows 3.13 : cwd stable, vérification de suppression des temporaires, blocage explicite en cas d’échec ; nouveaux tests. G conditionnée à la CI verte.

2026-11-30 — F1 validée : 8895475, 14/14 jobs, annulation/nettoyage confirmés. G1 engagé : catalogue versionné, duplication, paramètres typés, création indépendante vérifiée, concurrence, tests API, rendu réel et Chromium. Pas de fusion ni modification du socle ; sauvegarde catalogue séparée des ZIP B. CI G1 à vérifier.

2026-11-30 — G1 validée : 73e8736, 14/14 jobs. G2 : archives du catalogue et portabilité complète d'un template, droits locaux non élevés, validation reconstruite et publication ZIP exclusive. Recettes ajoutées ; H conditionnée à la CI G2 verte.

2026-11-30 — G2 f427769 : 2/14 jobs verts ; deux erreurs de fixtures identiques dans les douze jobs Python, protections de destination et métadonnées correctement déclenchées. Correction des répertoires isolés et de la sonde vidéo fictive, tests négatifs conservés/renforcés. G2 et H conditionnées à la CI verte.

2026-11-30 — G complète validée : 6fcb583, 14/14 jobs, Unicode et rendus post-restauration/import confirmés. H1 engagé : analyse technique locale, interface fournisseur sans adaptateur réel, propositions figées, comparaison, approbation séparée, CAS et anti-rejeu transactionnel, tests de sécurité et Chromium. CI H1 à vérifier. Pas de fusion ni appel payant.

2026-11-30 — H1 clôturée : c985093, 14/14 jobs verts, quatorze journaux lus. H2 : analyse FFmpeg locale bornée, contrat de réorganisation/découpage, lecteurs isolés, audit v3 restaurable inerte, recettes réelles, sécurité et concurrence. Commandes FFmpeg ciblées validées localement ; CI H2 à confirmer. Aucune fusion, appel IA réel ou payant.

2026-11-30 — H2 95d118b : 12 jobs Python réussis dont deux non probants (FFmpeg absent, 28 skips), deux Chromium en échec sur sélecteur ambigu. 98e3e23 corrige la recette et rend l'outillage obligatoire, renforce droits et audit. b8bfb23 ajoute l'ajustement explicite H2 avec nouvelle proposition et révocation atomique de l'ancienne. H2 ouverte, I non engagée. Aucun appel payant ni fusion.

2026-11-30 — H clôturée sur 51df2fe, 14/14, 433/438 tests, FFmpeg/FFprobe 12/12 sans skip média, Chromium 2/2. I1 engagé : audit lecture seule socle 606904f, port P2 explicite, référence média et relecture informative, recette croisée isolée, refus sauvegarde globale non couverte, export Studio seul sous barrière. Aucun changement du socle, aucune fusion, migration réelle ni appel payé. CI I1 à valider ; adaptation coordonnée P0 et recette globale restantes.

2026-11-30 — I1 validée sur 383ddbd : 14/14, 433/438 Studio + 6 croisés par suite, aucun skip média, Chromium 2/2. Socle 57b09b0 audité lecture seule, nouveaux contrats de précontrôle et récupération 9/9 dans six suites, pin actualisé sans fusion. I2 f393e08 barrière P0 native ; ec0216a transfert v2/provenance/licences/ZIP v4 ; 67d4234 recettes croisées et arrêt brutal sur paire fictive. Vrai store non couvert : veto global préservé. I ouverte, aucune activation/migration réelle.

2026-11-30 — I2 11dd532 : 12/14 verts, 14 journaux lus, dix matrices croisées 18/18 sans skip média, deux Windows 3.10 annulés au nouveau push. CI groupée par SHA. Socle 6e50a0a réaudité, CI native Windows 12 erreurs inventaire Cloud, collision P0 avec Store I2 identifiée ; pin 57b09b0 maintenu. 0b2e6db mission, réconciliation restrictive, politique E1 ; d677628 recettes et composition éphémère ; 9bd4280 versions de droits E1 et CLI. I ouverte, aucune fusion, activation ou migration réelle.

### 30/11/2026 — réaudit et qualification native
CI 655089a : 14 journaux indisponibles (BlobNotFound), aucun succès nouveau attesté. Candidat socle 33071c8 relu ; corrections de composition P0, inventaire Cloud et couverture E1 dans les sources. Ajout de deux recettes de capture/restauration native Studio, dont arrêt brutal et preuve indépendante, sur candidat séparé. Pin stable conservé, aucune fusion, aucun déploiement, aucun appel payant, phase I ouverte.

### 30/11/2026 — droits à l'usage et composition multibase
33071c8 : 7/7 jobs, 42/42 recettes natives et 3180 tests socle, FFmpeg réel sans skip. 812958f : premier relevé 9/14 et 175/300 exécutions croisées, cinq logs encore indisponibles. Ajout des restrictions de commande/média sur les permissions P2 existantes, contrôle et réconciliation restrictive à l'usage H/E1, trois recettes ciblées et réexécution des neuf tests natifs du candidat 7e714b4 sur Studio courant et vrais namespaces métier. Pas de changement du pin de référence, aucun droit positif, aucune surveillance en arrière-plan, aucune fusion ni activation. Phase I ouverte en attente de CI.

### 30/11/2026 — validation 06dc764 et frontières Creative
14/14 jobs et journaux, 444/444 croisés, 108/108 multibase, FFmpeg réel et Chromium 2/2. Réaudit coordinateur P3 eb0ed97 et Cloud 36d85b3 : provenance Creative toujours non reconnue par le coordinateur. Précontrôle groupé propriétaire sans import ni droits, garde native préservée. Correctifs des deux défauts de provenance démontrés dans les sources et trois recettes nouvelles. 480 exécutions croisées attendues. Aucun autre chantier modifié, aucune activation, fusion ou migration réelle. I ouverte.

### 30/11/2026 — réaudit du blocage Creative
Socle 6c3fdf0 et Cloud c9fe1da relus sur leurs SHA exacts : _studio_sources reste socle_image/medias ; studio_source impose rights_granted=False et n'offre aucune autorisation de transfert. Les changements Cloud concernent la récupération, pas la provenance. 446b111 : deux Chromium réussis et journaux lus (15403313615, 15402384949) ; douze Python en cours au relevé, 480 croisées attendues non certifiées. Cloud c9fe1da / 46473245427 : Chromium 142040446939 échoue ligne 235, attente WAV après H.264 et PNG réussis ; cause inconnue, aucune intervention externe. Contrats nécessaires et critères de levée détaillés dans PHASE_I.md. Mise à jour strictement documentaire, aucune simulation du transfert, aucun changement de runtime, aucune fusion ou activation. Phase I ouverte.
