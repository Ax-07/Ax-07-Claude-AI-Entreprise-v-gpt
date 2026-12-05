# Qualification B3 — échec partiel (01/12/2026)
Candidat 855ebdb0990288359857533fdea2b0d612aa0440 / PR #9 brouillon / workflow 46605409250 : neuf jobs terminés, neuf journaux consultés, deux succès P4 et sept échecs (six matrices et UX).
| Job | ID | Résultat |
|---|---|---|
| UX Chromium | 142496812209 | B2 OK, B3 échec EvalError CSP |
| Linux P4 | 142496812485 | 2+33 OK, Chromium, 97 fichiers |
| Windows P4 | 142496812973 | 2+37 OK, Chromium, 56 fichiers, Setup compte standard |
| Linux 3.10 | 142496812650 | 629 exécutés, 21 erreurs historiques |
| Linux 3.11 | 142496814092 | mêmes compteurs |
| Linux 3.13 | 142496812600 | mêmes compteurs |
| Windows 3.10 | 142496812619 | mêmes compteurs |
| Windows 3.11 | 142496812574 | mêmes compteurs |
| Windows 3.13 | 142496812414 | mêmes compteurs |
Chaque matrice : 535+9+6+6+6+12+17+11+11+11+5, zéro skip, FFmpeg/FFprobe réels. 10 erreurs contracts_finance_backup (ancien bridge appelle backup._make_backup sans couverture native, refus P0), 11 erreurs test_studio_archive (fixture data_dir absent, coopération P0). Les six B3, 40 précédentes historiques et cinq effets réussissent, ainsi qu'une recette de maintenance du lot backup. Total 3848 exécutés, 3722 réussis, 126 erreurs. UX B3 : Playwright wait_for_function évalue une chaîne interdite par CSP script-src 'self', pas de preuve B3. Ne pas assouplir CSP, P0, ni supprimer les tests.
## Artefacts téléchargés et contrôlés indépendamment
| ID | Nature | SHA-256 recalculé |
|---|---|---|
|15464819715|Windows|39fd5c0ae26626240eb1fad391b7541b91fc9ec19697cc61c7c82727739a8949|
|15465572580|Linux|d4cff7b29178b1f4e27e835d7c8b354c7fed4b66b6c7d1b4eee41e6323d1c309|
|15465612628|Setup|272141e845a80124dc11c183e53acc7e6606d3182b9da9b0e075091997b62e86|
|15464809954|Payload|4c700eefec94ee42db4ae0198fc9a714df7f6efcad3f4252c7c99866a0aa1d04|
|15466635009|Composition Windows|2ceb0f7bb5ea4ca148d0039827e69280deca7b4754cc16fd318b4409a044e4d9|
|15465821848|Composition Linux|fd82f50f44412d95ad0798594dcfe7eef5ca4d0dcc94c6d4c400d37a43ea3a69|
|15464878988|UX (incomplet)|d915779976de9e10bfe0e4506b955a7d9feaa33dbf7e25d16a8ded492b7ef756|
Sept SHA/CRC, noms uniques et chemins ZIP sûrs, 189 fichiers hors payload interne. 153 fichiers empaquetés (56+97), tailles et hashes réels, ensembles file: exacts, 911 composants (442+469), références graphe 49+62, 11 notices vérifiées et statut non commercial. Manifeste Windows d150a833be0d28f8969df8c5c3d34615a9d6cc287aee80e205752f9f6bb7bfed ; SBOM e7419c862dea544049fe3c0ffe340f58997fbc731af86a248689aeb1c7053ef2 ; Linux 8e4b1ef438b04ccfdb53240f669139b7dd3839e838e0dce62b003278eaa16ce3 et d2dadae56908e1e3e3000dfe495c3b451cc15c2219fb15ff149febab2221459d. 27 entrées de composition identiques par groupes aux digests A sur octets Git ; pin D inchangé, pas de nouveau téléchargement des sources. ICO reconstruits depuis RT_GROUP_ICON/RT_ICON (six résolutions) SHA 8f1d0fb4e02c6792675e773e157fc922f492b8f335e93e63182bb17d2dfef68c chacun. Payload b1ab63738d58b3d9f62691089b308d5c4de5513d2e5d8a5af0d49bbf83266bad, 58 fichiers exactement identiques au paquet Windows. Setup 11539164 octets SHA fb1fe373581a020b4b50c9251148928259c7cff8e440ff4388e7dabb15233a39, rapport e401cc2be7df7298ba3bfb43cf2e643b942e947b3885b4cb60065c3422050838 ; huit contrôles vrais, trois hashes identiques, 56 fichiers installés. 20 PNG décodés, rapport B2 401/200/409 et deux flags faux. Absence de b3-owner-browser.json. Aucune réexécution locale des exécutables.
## Correctifs ciblés
Banc Chromium : assertions Playwright sur locators/états/propriété native d'image, sans wait_for_function ni bypass CSP ; vérifie explicitement la réponse revoke et l'état révoqué. Deux suites adaptées sous qualification/integration-v3/adapted/tests, les originaux et leurs SHA restent intacts. Finance : 11 cas via module_native_backup.capture/verify/restore_missing avec digest indépendant du manifeste retourné à la capture, confirmation explicite, simulations terminées avant capture, deuxième opération fictive pour tester retour arrière. Enveloppe legacy v1 reconstruite uniquement à partir de copie de bundle P2 vérifié, inspection et refus de restauration legacy conservés. Pas de nouveau coordinateur ni appel payant, pas de contournement du garde native_coverage. Studio : 11 cas historiques inchangés hors préparation du répertoire fixture existant et db_path canonique. Les 67 tests sont toujours obligatoires, 45 directs et 22 adaptés explicitement, pas 67 sources exactes inchangées. Candidat correctif non qualifié avant nouvelle CI.
