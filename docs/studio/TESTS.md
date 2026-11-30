# Validation phase B

python -m unittest discover -s tests -p "test_studio*.py" -v
python -m unittest discover -s tests -v
python outils/tableau/build.py
python -m outils.tableau.smoke_browser

Les tests de projet couvrent historique, duplication, conflit concurrent, révision invalide, arrêt de processus avant commit, version inconnue, reprise simulée d'un import, chemins et limites. Les tests FFprobe réels utilisent un WAV créé par la bibliothèque standard et un MP4 créé par FFmpeg CPU ; ils ne constituent pas un rendu de timeline. Les tests API utilisent le serveur local et les protections communes. Le parcours Chromium couvre création, sauvegarde automatique, annulation/rétablissement et réouverture. Aucun appel IA payant. Aucun essai GPU. Vérifier les sept jobs de CI avant validation ; distinguer les éventuels tests ignorés.

## Lot B complémentaire
test_studio_archive.py : round-trip portable, remappage, déduplication, restauration complète avec historique et médias non associés, conflit de licence, archive altérée ou traversante, entrée ZIP double/compressée, historique invalide, verrou concurrent, quarantaine, quota physique, migration v1→v2. Une recette supplémentaire utilise un WAV réel et FFprobe pour sauvegarde/restauration ; les autres tests d'archives simulent l'analyse de médias. Test API : licence avec contrôle optimiste et session. Aucun GPU ni API métier.
La CI s'exécute aussi sur push integration-studio-arrangement, même si la PR n'est pas fusionnable. Aucun test ignoré ne doit être compté comme réussi. Le résultat exact du dernier SHA doit être contrôlé avant recette.

## Diagnostic CI 243457b
Les workflows 46413111228 (push) et 46413122821 (PR) : chacun 5/7 jobs réussis. Les deux erreurs Windows 3.11/3.13 sont WinError 32 pendant TemporaryDirectory.cleanup dans test_migration_from_v1_is_additive et test_unknown_schema_refused. Le context manager sqlite3.Connection valide/annule une transaction mais ne ferme pas la connexion. Correctif : contextlib.closing autour des connexions directes des fixtures, assertions inchangées. Aucun contournement du nettoyage ou des tests. Les tests de restauration avec historique simulé et WAV réel ont réussi dans les journaux consultés. Nouveau test de restauration avec MP4 CPU, WAV, deux pistes, licence et rétablissement de l'historique. Valider le nouveau SHA avant phase C.


## Validation B et recette C1
60500eb : 14/14 jobs verts sur les workflows 46414862709 et 46414873189. Les journaux des douze jobs Python confirment test_real_complete_backup_restore_with_history_and_video, test_real_ffprobe_backup_and_restore, test_migration_from_v1_is_additive et test_unknown_schema_refused en ok. Phase B clôturée logiciel dans son périmètre, recette propriétaire et socle global séparés.

Le parcours Chromium existant appelle smoke_studio_timeline.check_timeline : création de pistes, recherche, glisser-déposer catalogue et clip, zoom, tête de lecture, scission, inspecteur, refus de durée hors source, insertion par bouton, verrou, undo/redo, réouverture et conflit concurrent. Médias synthétiques et probe simulée dans cette recette UX ; API, SQLite et navigateur réels. Captures bureau et mobile. Les tests FFmpeg/FFprobe réels restent ceux de la matrice Python. Ne pas déclarer la CI C1 verte avant résultats du SHA final.

Le parcours C1 couvre aussi le bouton plein écran, le filtre par type et le refus de chevauchement sur une piste.


## Validation C1 et D1
5bc3cf3 : 14/14 jobs verts (46421135683 et 46421146727), 374 tests push et 379 PR par environnement, restauration complète réelle 12/12. Chromium réussi dans les deux workflows, artefacts 15379131813 et 15379076500. C1 clôturée logiciel. Ajout du test HTTP Range test_studio_stream.py et du parcours réel smoke_studio_preview.py ; voir PHASE_D.md. Ne pas déclarer D1 validée avant la CI du SHA final.


## Diagnostic D1 fa75031
Les deux jobs Chromium réussissent (artefacts 15379913754 et 15378759934). Les journaux Windows Python 3.13 des deux workflows révèlent 9 assertions en échec dans test_full_and_ranges, test_invalid_ranges et test_concurrency_limit ; la lecture d'un média intact est refusée par le contrôle d'identité (400). Correctif natif Windows dans file_identity.py, maintien de tous les contrôles, tests supplémentaires et recette Chromium renforcée. Vérifier la matrice complète du correctif avant de commencer E.


## Validation D1 et tests E1
1010928 : 14/14 jobs verts, workflows 46425005729 et 46425015856. 383 tests push / 388 PR par environnement, correction Windows 3.13 confirmée, Range, identité, restauration réelle et Chromium synchronisé réussis. E1 ajoute test_studio_render.py (tests transactionnels et FFmpeg réel), test_studio_render_api.py, et la recette Chromium de file/export réel. Aucun GPU, tests synthétiques CPU, résultats du SHA final à vérifier.


## Diagnostic E1 e8e78c3
46427629655 et 46427638374 : 8/14 jobs verts, six échecs Windows (392 tests push, 397 PR, une erreur chacun), tous sur test_real_cancellation_does_not_publish au nettoyage WinError 32. Les 12 jobs Python réussissent composition réelle, mixage, audio embarqué, masquage, intégrité, persistance, API et publication. Annulation réelle : 6/12 (Linux). Chromium 2/2 (artefacts 15383995014 et 15384060022). Correctif cycle de vie Windows par Job Object et test de descendants, voir PHASE_E.md. Nouveau test Windows spécifique ignoré uniquement sur Linux. Aucun changement de critères de succès.

## Validation E1 et tests F1
7b99408 : 14/14 jobs verts (46429517788 et 46429529710), 394 tests push et 399 PR par environnement ; test Windows spécifique ignoré sur Linux seulement. Annulation réelle 12/12, descendants Windows 6/6, blocage si arrêt non confirmé 12/12, composition/mixage 12/12, Chromium 2/2. F1 ajoute test_studio_effects.py, recette archive v2 et extension Chromium avec export réel. Voir PHASE_F.md. Tests de graphe FFmpeg ciblés locaux réussis ; suite complète du nouveau SHA à vérifier.


## Diagnostic F1 9cf43e3
46432105111 et 46432116691 : 13/14 jobs verts (400 tests push, 405 PR par environnement, un skip Windows spécifique sur Linux). Tous les tests F1 réussissent dans les douze jobs Python ; Chromium 2/2 (artefacts 15384984157, 15384464959). Un échec PR Windows 3.13 : dossier inputs-* présent après annulation. Correctif cwd stable et nettoyage bloquant, attente bornée et vérification d'absence, tests supplémentaires de refus d'état terminal et de partage transitoire. Aucun affaiblissement du test réel. Voir PHASE_F.md.

## Validation F1 et tests G1
8895475 : 14/14 jobs verts (46436256918, 46436272582), 402 tests push/407 PR par environnement, annulation et nettoyage 12/12, descendants Windows 6/6, blocage 12/12, Chromium 2/2. F1 clôturée logiciel. G1 : test_studio_templates.py, test_studio_templates_api.py et smoke_studio_templates.py (vrai export, médias synthétiques). CI du SHA final à vérifier, voir PHASE_G.md.

## Validation G1 et recette G2
73e8736 : 14/14 jobs verts, 409 tests push/414 PR, rendu réel, concurrence, droits et Chromium confirmés. G2 : test_studio_template_archives.py (restauration toutes versions et historique, portabilité/déduplication, licences locales, faux manifeste rehashé, corruption, verrou, v1, rendu FFmpeg après import/restauration). Suite G2 à vérifier avant clôture G.

G2 : ajout de cas de clés JSON dupliquées (manifeste et payload) et de portabilité d'un template valide de 48 clips avec libellés Unicode longs.

## Diagnostic G2 f427769
46442373495 et 46442383807 : Chromium 2/2 ; Python 0/12 avec deux erreurs de fixtures identiques (416 tests push, 421 PR par environnement). Restauration réelle G2 refusée avant encodage car destination imbriquée dans data_dir ; import Unicode refusé car simulacre de sonde incohérent vidéo/audio. Cinq autres tests G2 et sept tests G1 réussis 12/12, anciennes restaurations réelles réussies. Correctif limité aux fixtures et assertions négatives/positives ; protections inchangées. Voir PHASE_G.md.

## Validation G et recettes H1
6fcb583 : 14/14 jobs verts ; 416 tests push/421 PR, sept recettes G2 12/12, Chromium 2/2, dernier job Windows 141937113671 OK. H1 : test_studio_arrangement.py, test_studio_arrangement_api.py, smoke_studio_arrangement.py (concurrence spawn, rollback, anti-rejeu, droits, backup des révisions, vrai navigateur et export synthétique). CI H1 à contrôler ; clonage local indisponible (DNS). Voir PHASE_H.md.

## Validation H1 et recettes H2
c985093 : 14/14 jobs verts, 425 tests push/430 PR, neuf tests H1 12/12, Chromium 2/2. Dernier job 141949253164 : OK. H2 ajoute test_studio_arrangement_h2.py, audit API et smoke_studio_arrangement_h2.py : analyse réelle, opérations, concurrence, audit et restauration v3, décodage vidéo avant/après, rendu réel. Contrôle ciblé local positif (scène à 1 s, crête 3000, RMS 1500, silence 1–2 s), suite intégrale non exécutée localement (DNS). CI du nouveau SHA à contrôler. Voir PHASE_H.md.

## Consolidation H2
95d118b : 14 jobs terminés, 12 succès Python (10 probants pour H2 réel, 2 avec 28 skips FFmpeg), 2 échecs Chromium sur sélecteur ambigu. 428 tests push/433 PR ; 14 journaux lus. Correctif 98e3e23 : sélecteurs directs, CI outillage obligatoire avec rejet des skips médias, tests du garde CI, révocation H2 et audit restauré. b8bfb23 : ajustement propriétaire, rejet atomique, nouvelle approbation, concurrence avec application, API et Chromium. Nouvelle CI intégrale requise ; pas de clôture H2 ni phase I anticipée.

## H clôturée et I1
51df2fe : 14/14 jobs, 433/438 tests, 12/12 FFmpeg/FFprobe sans skip média, six H2 et neuf H1 12/12, Chromium 2/2, quatorze journaux lus. I1 : ci_studio_socle.py et recette_studio_socle.py, tests réels isolés sur socle 606904f avec relecture HTTP, permissions, R05 fictif, média, barrière/ZIP/audit, deux classes de tests propriétaire du socle. Nouvelle CI obligatoire ; pas d'exécution croisée locale (DNS). Voir PHASE_I.md.

## I1 validée / I2 publiée
383ddbd : 14/14, 433/438 tests Studio, six croisés x12, quatorze journaux lus, FFmpeg/FFprobe 12/12 sans skip média, Chromium 2/2. Socle 57b09b0 CI 46457166446 : 7/7, neuf coordination x6 ; Windows 3.10 a 12 skips anciens médias (ne vaut pas validation vidéo). I2 pin actualisé pour ces contrats, garde Studio maintenu. Recette croisée 18 attendus par environnement : transfert PNG réel, provenance/versions/ABA H, ZIP v4 inerte, barrière native, inspect_profile, arrêt brutal P0 sur paire de fixtures avec payload ZIP Studio et récupération ; neuf nouveaux tests du socle non modifiés. CI finale à vérifier. Voir PHASE_I.md.

## Consolidation I2
11dd532 : 14 journaux lus, 12/14 verts, dix suites Studio+18 croisés intégraux sans skip média, deux Windows 3.10 annulés après nouveau push (branche 433 OK + 7 recettes propres, PR interrompue en vidéo), Chromium 2/2. Aucune assertion échouée démontrée ; I2 non clôturée. CI groupée par SHA sans annulation de SHA précédent. Candidat 6e50a0a : CI 46460715905 4/7, quatre recettes natives 3/6, douze erreurs Windows PermissionError inventaire Cloud. Pin 57b09b0 conservé. Nouvelle CI : 22 tests croisés référence + 1 refus candidat par suite, Chromium autonome et composé, CLI, mission, révocation source et E1, vrai rendu et résidus. Voir PHASE_I.md.

### Recette candidate native additionnelle
Deux tests NativeCandidateRoundtrip sur 33071c8, exécutés dans chacune des six matrices Python (push et PR) en plus des 22 tests de référence et du refus historique. Rendu réel, empreinte du manifeste, droits versionnés, historique E1, refus d'écrasement et récupération P0 v2 après arrêt de processus. 25 tests croisés par suite attendus, sans skip média ; résultats à constater. Les 14 jobs précédents restent obligatoires et ne sont pas annulés par changement de SHA.

### Qualification étendue de I
Trois recettes supplémentaires : commande/média hors périmètre, refus H avec révocation persistée sans réconciliation explicite, révocation après un vrai FFmpeg et avant publication. Les anciens tests de mission exigent maintenant une liaison média explicite. Le candidat multibase 7e714b4 exécute les neuf tests natifs d'origine (seul montage des imports adapté à la copie de test), sur les trois vrais stores et le CRM. Total attendu par suite : 25 référence + 1 refus + 2 Studio natif + 9 multibase = 37, 444 sur les deux matrices. Aucun skip média accepté. Résultats à constater.

### Qualification des derniers refus
06dc764 : 14/14, 444/444 croisés et 108/108 multibase, zéro skip média. Deux nouvelles recettes de régression (licence locale préexistante, historique v4 réactivé) et une recette groupe Cloud MP4/PNG/WAV sous le socle P2 7e714b4 et Cloud 36d85b3. 27 référence + 1 refus + 2 Studio natif + 9 multibase historiques + 1 Cloud = 40 par suite, 480 attendues. Le nouveau port ne transfère aucun média ; tests de mission, preuve, absence de mutation et refus du transfert. CI obligatoire.
