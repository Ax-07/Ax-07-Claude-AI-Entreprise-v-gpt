# Audit CI B8 — premier candidat, 01/12/2026
Référence c797d71e0e327db8cf0b02a028d89daec761037d, CI 46621930498, PR #9 brouillon. Neuf journaux examinés ; deux jobs réussis, sept en échec.
| Job | ID | Résultat |
|---|---:|---|
| Linux Python 3.10 |142553640179|535 OK, 9 P2 dont 5 erreurs|
| Linux Python 3.11 |142553640372|535 OK, 9 P2 dont 5 erreurs|
| Linux Python 3.13 |142553640248|535 OK, 9 P2 dont 5 erreurs|
| Windows Python 3.10 |142553640100|535 OK, 9 P2 dont 5 erreurs|
| Windows Python 3.11 |142553640118|535 OK, 9 P2 dont 5 erreurs|
| Windows Python 3.13 |142553640101|535 OK, 9 P2 dont 5 erreurs|
| P4 Linux |142553640185|2+33 OK|
| P4 Windows |142553640154|2+37 OK|
| UX Chromium |142553639618|B2-B7 OK ; B8 erreur import uid|

3338 exécutions comptabilisées (535+9 x6 +74), 3308 réussies, 30 erreurs P2, zéro skip signalé parmi les tests exécutés, 813 exécutions attendues non atteintes sur le total de 4151. Chromium B8 non démarré ; distinct du décompte unittest. FFmpeg et FFprobe réels sur neuf jobs. Les cinq erreurs P2 répétées concernent test_billing_and_native_cloud_references_survive_roundtrip, test_divergence_and_wrong_manifest_refused, test_interprocess_crash_rolls_back_missing_stores, test_revoked_source_restores_only_restricted_history et test_roundtrip_actual_stores_and_common_receipt. Même ModuleNotFoundError dans _verify : import inconditionnel de creative_review_history dans le package Studio épinglé par recette_native_p2.mount (812958fb44689ad86e571c6076d87bfe0cc25128). Correctif : détection du préfixe KV historique depuis la base commune puis import uniquement en présence d'un dossier ; absence de module avec dossier = refus CoordinationError. Aucun changement de pin, de recette P2, de contrôle des dossiers B8 ni de verrou. Les 18 erreurs maintenance B7 ne sont PAS requalifiées : étape non atteinte. B8 Chromium ImportError uid depuis models ; fonction réelle définie dans repository et utilisée par B2/P2 ; corriger uniquement l'import. Aucune preuve de lecture B8 obtenue.

## Archives contrôlées indépendamment sur octets
| ID | SHA-256 recalculé | Fichiers |
|---|---|---:|
|15471959042|5e266da191385925c0ba5b1509f0e821c72dd8eb5cef8f4ccbd753a9a02e895b|61|
|15472873514|2c4c26619bd60aaf7248299e6d961927560563c64db10ef202c255c8df0971f4|102|
|15473631289|0dda41f57074f4f793b4bac85c1feea6669144ebea98fc67d17133f2e3209fac|5|
|15473790974|4ee2952dca199b37cf7be09817a9d4313cf222d53446938ada0d39f2246d31e9|2|
|15473651251|76086044e459840fd5abb2a2d9923822cf46ffc51aa2650ae6572b4c249c6fa6|1|
|15472958586|53d83dc42498bb460008c0b3008cb6811e1394571878390230e99713f5b7806b|1|
|15472673757|e3e36f862c9fa13249521cb73dd14fad18be75068866000dee990bf1a1750a42|28|

7 SHA égaux aux métadonnées GitHub, CRC, noms uniques, chemins ZIP et absence de symlinks contrôlés. 200 fichiers externes. Manifestes Windows 9e11b3302f9152c4a87e01eabe2d699141cbb4566ada59829bad6410e039d0c0 et Linux a9bfe794bb08d8384077438cd9c3bbb846271df3f813d3fed0377da1fa466857 : 59+100 fichiers, tailles et SHA exacts, ensembles file: SBOM identiques. SBOM 458+485 composants, 49+62 relations résolues, SHA 16e6d175b2bc473932b088dff1259434da07132548b3d519167bb4f6d763b36c et 9b7ee37f40df112fdb17c3076988e5760ee8ec59b1337c5fa0cae1e875f5772e. 3+10 notices non vides. Payload interne b89f35edb05988dae227815584eeade204130651d3c0fc280482d4556e528ebf, CRC et 61 fichiers identiques au paquet Windows (59 empaquetés + manifeste/SBOM). Setup 11591752 octets, SHA 9ef1467ec608d160d61a5bfba2740f588f33f07997d38a5b5ee08cdab17f93f5 ; rapport 70d77564cfe5253780650814302ef257485dcc93137d38fe40c12e79c5dd8cec ; huit contrôles vrais et trois empreintes avant/après égales. Deux ICO reconstruites manuellement depuis RT_GROUP_ICON et RT_ICON des PE, six résolutions, SHA 8f1d0fb4e02c6792675e773e157fc922f492b8f335e93e63182bb17d2dfef68c. Deux compositions identiques, 27 références identiques aux archives B7, pin D 6af61d2a29a8a6649d5dba1e06d808fa3b84d5a0, commercial_release=false. Pas de nouveau téléchargement des 27 blobs. 20 PNG décodés, médianes de cinq répétitions recalculées (ms avant/après) : objectifs 1158.976/5.712, insights7 89.96/6.129, insights30 385.836/7.915, agents 237.676/23.904, missions 626.205/52.303, commande 624.936/63.129 ; six égalités de réponse rapportées. Rapports B2-B7 présents ; b8-native-monitor.json absent. Aucun redémarrage indépendant des exécutables ni nouvelle installation Windows locale ; archives intègres ne valent pas qualification fonctionnelle ou juridique.

Décision : régression P2 à corriger avant extension des droits. Références historiques A/B1-B6 conservées sans prétendre que le candidat B8 les satisfait. Correctif B7 et B8 non qualifiés. B ouverte, C non engagée. Nouvelle CI intégrale à 4151 attendue, sans changement des nombres de tests.


## Qualification intégrale du correctif — 01/12/2026
CI [46623465788](https://github.com/Ax-07/Ax-07-Claude-AI-Entreprise-v-gpt/actions/runs/46623465788), commit `38beca9272bc34b6c17de3d2f83e6e4f3dea1a5d`, PR #9 brouillon. Neuf journaux, neuf jobs success.
| Job | ID | Tests |
|---|---:|---:|
| Linux 3.10 |142558950329|679/679|
| Linux 3.11 |142558950346|679/679|
| Linux 3.13 |142558950142|679/679|
| Windows 3.10 |142558950324|680/680|
| Windows 3.11 |142558950498|680/680|
| Windows 3.13 |142558950265|680/680|
| P4 Linux |142558949957|35/35|
| P4 Windows |142558950325|39/39|
| UX Chromium |142558950375|B2-B8 OK|

535+9+6+6+6+3+2+3+1+1+107/108 par environnement, 74 P4 : 4151/4151, zéro skip, zéro erreur/échec unittest. FFmpeg/FFprobe réels dans neuf journaux (Linux 8.0.1 matrices/UX et 6.1.1 P4 ; Windows 9.1). 54 P2 réussies ; 24/24 maintenance adaptées dont 18/18 anciennes erreurs : test_common_commands_route_and_preserve_receipts, test_incoming_creative_ledger_refused_in_fresh_profile, test_lost_ledger_inspection_only_and_recreated_db_refused, chaque cas 6/6. Recette renforcée : absence de sidecars avant/après capture, connexion commune active refusée, refus de restauration ; aucun nettoyage forcé de sidecar. Comparatif cf44c3f... -> 38beca9272bc34b6c17de3d2f83e6e4f3dea1a5d conserve les recettes et ajoute seulement B8/Chromium au workflow. B8 conserve les métadonnées et recontrôle les octets représentés, CAS, retrait, refus de dossier ancien et bundle multibase. P4 véritables exécutables et Chromium empaquetés, Setup compte standard. B8 Chromium JSON : audio_decoded/image_decoded/range_verified/cancel_no_read/document_unchanged/revoked_monitor_closed=true ; generic_api_called/rights_granted/render_allowed=false.

| ID archive | SHA-256 recalculé | Fichiers |
|---|---|---:|
|15474910123|a1f1a2a1ced3c846df30e435e6cb05e093ac12812465f6cc3ec05f71061aaa3a|61|
|15472528625|667db5203aabe1c2f59f3be8d0ec2970ec86382130092997f9f6311beb15b668|102|
|15472548905|610181cfb6dc3ab7e26f7cc89c319e7c536daae3d04266eec286b4d21f41a8fc|5|
|15474795961|95dc0cffdff75e127bb21d486a42592015016185289d667c302776dc1f9c38bb|2|
|15473542303|edeeb81837d244db3f45293dc0cf5a303d3f5d7a661fca082645fc27e5991013|1|
|15474940233|86f101895b34615b97a6fe1a5002443844b17c9ff8435be423ae274458cda337|1|
|15472979841|15c1c94fd625ff726b1fa0ba3fd8d38b5b25e45156476670783a837f62d3d074|29|

7 ZIP : 201 fichiers, SHA égaux aux métadonnées GitHub, CRC, noms uniques, chemins sûrs, absence de symlinks. Manifestes Windows/Linux 66f61d731a1b3d104d6bb469e48fb6712ee6d762de38c52cf61a7e228cf65d11 / d2fb8a0ec2c85da3ca11030267a15fb5af99fb5079f72a46a0d250d9cee2b651. 59+100 fichiers empaquetés, tailles et SHA exacts, composants file: SBOM concordants ; 458+485 composants et 49+62 relations référentielles ; 3+10 notices non vides. SBOM 49a5b22fc7219a0cb119c81d76af9f6bbfb9d1505da1c7de3931e8364bd8af3c / 5cefd3799df874d4b3ef34b7eabcae7abac8d22f9df2896f246ba172c754ba96. Payload intérieur acf767b07eb92aeb856cabfd22324cb2b762bb2be3a50efe39331ad5ee3e3141, 61 fichiers identiques au paquet Windows (9 répertoires ZIP exclus). Setup 11595956 octets SHA 11a1a21bcae13efe12b7778b59a06a64432ffd713dbdcd4e1b487b3e67967423 ; rapport e1ef0abdc0718362e92845a17cfb4a1b0151f248bdc23fa483bdee3195a320f5, huit contrôles et trois empreintes avant/après égales. Deux ICO reconstruites directement depuis ressources PE RT_GROUP_ICON et RT_ICON, six images chacune, SHA 8f1d0fb4e02c6792675e773e157fc922f492b8f335e93e63182bb17d2dfef68c. Deux compositions sémantiquement identiques (LF/CRLF), host exact, pin D 6af61d2a29a8a6649d5dba1e06d808fa3b84d5a0, commercial_release=false. 27 couples path/blob comparés à l'arbre Git D non tronqué ; les 27 fichiers individuellement récupérés en base64, SHA-256 recalculés et concordants. 20 PNG décodés. Les binaires ne sont pas redémarrés localement, pas de réinstallation indépendante Windows ; les preuves des actions réalisées restent celles de la CI.

Décision : correctifs P2 et maintenance B7 qualifiés, B7/B8 techniques qualifiés dans le périmètre de la référence. Rendu Creative toujours interdit, aucun droit positif. Conservation durable des pièces originales et autorité distincte encore ouvertes. Aucune clôture B.


## Qualification du témoin B8 — CI 46626367459, 01/12/2026
Commit 382b4600d1ec18e063dac5a8c1bb98f95d730a0d, PR #9 brouillon. Neuf journaux : neuf jobs success, 4151/4151, zéro skip, zéro erreur/échec unittest. 
| Job | ID | Tests |
|---|---:|---:|
| Linux 3.10 |142569051733|679|
| Linux 3.11 |142569051608|679|
| Linux 3.13 |142569051666|679|
| Windows 3.10 |142569051451|680|
| Windows 3.11 |142569051772|680|
| Windows 3.13 |142569051632|680|
| P4 Linux |142569051495|35|
| P4 Windows |142569051338|39|
| UX Chromium |142569050913|B2-B8 OK|

FFmpeg/FFprobe réels x9, P4 Chromium et Setup compte standard réussis. 54 P2, 24 maintenance et 6 B8 renforcées réussies : rejeu chaîne antérieure, suppression et retour après retrait refusés, pas de régression des historiques sans dossier. Le témoin P2 ne protège pas contre la suppression simultanée base/témoin par le même compte OS.

| Archive | SHA-256 recalculé | Fichiers |
|---|---|---:|
|15476880342|4355eeb5b2f8862ef5e13cf094f7948b053624df8f6ccc7723a3a0aaba55b179|61|
|15476745150|de6975ec44ea7cb4f8e13411da79f604514935592c2757a802ca4dc0b776ef1a|102|
|15476325037|05d8a83a0d51a05ca73e3b611979d8a7575c126b7fd912e83cc84d9f5bca2fc6|1|
|15475901713|717309c13876b429390d996731c14f04b0f30ba3079bd9f0c7cd7b327cf52d1a|2|
|15474863889|bde0c93863b00d9dcc1d17b879e219b037c9ea5fcbcd886c0331d5080622c764|5|
|15474679151|a2058b177d260444c9c3556c0f5eecbd54ef2a0718ef8e1cd23a2f63d3ec93d7|29|
|15474079215|c368de0e97479193e95876df9af243caa5100c27760a482e4b156165cb7ab9f2|1|

7 SHA égaux à GitHub, CRC, noms uniques, chemins ZIP et absence symlinks. 201 fichiers externes ; 59+100 empaquetés, manifestes tailles/SHA et file: SBOM concordants, 458+485 composants, 49+62 relations résolues, 3+10 notices non vides. Manifestes Windows/Linux 172569f9067489a8127e4e6ced3d0710f156814c7d15f34b9199382daf6605ba / f545f68619ba610faec3d44055b45d6990c5c4cafc656974988eca69f170a0c8 ; SBOM d81c1c8aca89042414cc3a7ca093ae171e4c0c40c6072c299a7ba97038473927 / e0eefbd687c0d5591e5b2beeeec3ecfc3d8b860719b638a7d2e5e0cc64315923. Payload interne 03f4beec0091218ea5442244d97e4e54155ab77edf6f2872258d9644c0d348d4 : 61 fichiers identiques au paquet Windows. Setup 11592798 octets, SHA f7caf89dfaa23f42b02fdbefb9505434fc5aef5c7cd25a8c791a6767cf63161c, rapport a84022a94402729bd87f9bd3ff3aaf49482f3b18b7edf2b5d9b7cfce3297011f, 8 contrôles vrais et 3 empreintes avant/après égales. Deux ICO reconstruites RT_GROUP_ICON/RT_ICON, 370070 octets chacune, 6 images, SHA 8f1d0fb4e02c6792675e773e157fc922f492b8f335e93e63182bb17d2dfef68c. Deux compositions identiques sémantiquement, host exact, pin D 6af61d2a29a8a6649d5dba1e06d808fa3b84d5a0, commercial_release=false ; les 27 références path/blob/sha256 correspondent au lot précédent et les 27 couples path/blob à l'arbre D non tronqué. Pas de nouveau téléchargement individuel de tous les blobs. 20 PNG décodés, médianes de cinq répétitions recalculées : objectifs 1096.933/5.6, insights7 85.845/5.997, insights30 366.694/7.795, agents 224.583/23.622, missions 596.075/55.826, commande 591.82/67.366 ms, six égalités de réponses rapportées. B8 JSON : audio/image décodés, plages, annulation et fermeture après révocation vrais, document inchangé, aucun appel générique, render_allowed=false, rights_granted=false. Pas de redémarrage local des binaires ni réinstallation indépendante Windows. Ancrage qualifié sur cette référence ; phase B ouverte.


## Correctif du premier candidat chiffré — 01/12/2026
CI 46629754226 / a2b8a7c0932dc9a0fa99eede9a0fa72c520142c3 : failure à la création du workflow, zéro job (événement push, nom .github/workflows/tests.yml). Reproduction indépendante avec parseur YAML : le scalaire simple contenant --only-binary=:all: suivi d'une espace produit ScannerError mapping values are not allowed here. Correction minimale : même commande sous scalaire bloc run: |, analyse du fragment réussie, mêmes arguments, même verrou hashé, mêmes tests, aucun changement runtime ou de pin. Aucun test de cette CI n'est qualifié. Nouvelle CI intégrale PR obligatoire : 4151, neuf journaux, sept archives, zéro skip, FFmpeg/FFprobe, Chromium. B ouverte ; rendu interdit ; C non engagée.


## Qualification du coffre chiffré — CI 46630111942, 01/12/2026
Commit d8d539cda2eda33962c9d6523ba1987efe90d3d6, PR #9 brouillon. Neuf journaux, neuf jobs success, 4151/4151, zéro skip, zéro erreur/échec unittest.
| Job | ID | Tests |
|---|---:|---:|
| Linux 3.10 |142582092498|679|
| Linux 3.11 |142582092439|679|
| Linux 3.13 |142582092506|679|
| Windows 3.10 |142582092459|680|
| Windows 3.11 |142582092569|680|
| Windows 3.13 |142582092411|680|
| P4 Linux |142582092612|35|
| P4 Windows |142582092420|39|
| UX Chromium |142582092003|B2-B8 OK|

FFmpeg/FFprobe réels x9, P4 Chromium et Setup compte standard réussis. Six installations hashées cryptography 50.0.2 (cffi 2.0.0, pycparser 2.23, typing-extensions 4.15.0 pour Python 3.10) et six B8 réelles : écriture ciphertext, clé séparée, refus mauvaise/absente, échéance, substitution, modification, orphelin et inventaire du bundle. ACL native Windows et permissions POSIX effectivement appelées ; contrôle négatif ACL direct du coffre à renforcer. P2 54/54 et maintenance 24/24. Aucun droit de rendu.

| Archive | SHA-256 recalculé | Fichiers |
|---|---|---:|
|15479607527|81bba23127c8cea7500734993eebd970dc62e1771df3a0e495fbc0713cfd4bec|102|
|15478876959|6fc80de816bdbdbe7351e70fb362f52c4c3e6907662744eadbcd114743c8ec02|61|
|15478407194|3b5f888704a13e67948a93d2b800cfb2fb4df9f98188c8aa5a113f4c4d48b54a|1|
|15478372914|87f81e068d16a8950504d631fd5f0c48905bfc9e156eb33e43196abf13aaf689|1|
|15478337225|6634f8b4b49db82bda2f91d5021fb970d840215ff321a25edfdfd3af9b45a8d5|2|
|15478228083|eceda04153dd380c78b200a3dc3384ae318c5b6dca37911d42fc323768f885d9|5|
|15477363654|803ccfa97963647f3926864334fcad4fbc919e012afab0ed043dd86c5b2e5c0c|29|

Contrôle indépendant en Python des sept ZIP : SHA égaux aux métadonnées, CRC, noms uniques, chemins ZIP et absence symlinks. 201 fichiers externes ; 59+100 empaquetés, manifestes tailles/SHA et file: SBOM concordants, 459+486 composants, 49+62 relations résolues, 3+10 notices non vides. Manifestes Windows/Linux 2ee34e0d73b10b13bb9a522c2df31159d1a80378965cac11e352c1ec32b6522e / f179c628c2e9cb1d9b86925d0561b56cadaddfc10ff3f09b8e6ba2de8822670c ; SBOM 2252fe27ef2f2e4fb9704f3f4f6d585106d135e1276c848765959f44c2f4d9e1 / 83d9e4d444bc6faecb9bc1699e253b62f89c31fa726a9083262b14db2a77f3f5. Payload b19c67fece120d2a5808389a8e2fbb17d83d57e5ea8df0dfe8f26ae411ecb60e : 61 fichiers identiques au paquet Windows. Setup 11605827 octets, SHA b23ae53555ea532ba31eb8a6f4749b6ba89f261675e10848a73125e4697e64ec, rapport 39ececad37b8e543539231293f18f149bea573907561ca5779995e8e8a175797, huit contrôles et trois empreintes avant/après égales. Deux ICO reconstruites manuellement RT_GROUP_ICON/RT_ICON, six images, 370070 octets chacune, SHA 8f1d0fb4e02c6792675e773e157fc922f492b8f335e93e63182bb17d2dfef68c. Deux compositions identiques sémantiquement, host exact, pin D 6af61d2a29a8a6649d5dba1e06d808fa3b84d5a0, commercial_release=false ; les 27 références path/blob/sha256 correspondent au lot précédent et les 27 couples path/blob à l'arbre D non tronqué ; pas de nouveau téléchargement individuel de tous les blobs. 20 PNG décodés, médianes de cinq répétitions recalculées : objectifs 1097.981/5.695, insights7 85.47/6.002, insights30 367.176/7.951, agents 226.202/24.328, missions 594.466/59.515, commande 591.618/74.834 ms, six égalités de réponses rapportées. B8 JSON : audio/image décodés, plages, annulation et fermeture après révocation vrais, document inchangé, aucun appel générique, render_allowed=false, rights_granted=false. Pas de redémarrage local des binaires ni réinstallation indépendante Windows. Coffre chiffré qualifié sur fixtures de cette référence, pas de cycle de clés ou crypto empaquetée qualifiés. B ouverte.


## Qualification enveloppes et paquet natif — CI 46633197604 (01/12/2026)
Commit f1353f23647d4905339ebc8d3b4062397f9b0a92, PR #9 brouillon. Neuf journaux, neuf jobs success, 4151/4151, zéro skip, zéro erreur/échec unittest.
| Job | ID | Tests |
|---|---:|---:|
| Linux 3.10 |142592974277|679|
| Linux 3.11 |142592974238|679|
| Linux 3.13 |142592974204|679|
| Windows 3.10 |142592974466|680|
| Windows 3.11 |142592974230|680|
| Windows 3.13 |142592974428|680|
| P4 Linux |142592974549|35|
| P4 Windows |142592973482|39|
| UX Chromium |142592974122|B2-B8 OK|

FFmpeg/FFprobe réels x9, Chromium B2-B8 et P4, Setup standard. Six recettes B8 avec cryptography 50.0.2 (install hashée) : CHQCR1 et CHQCR2, AES-KW/GCM, récupération, rotation versionnée sans prolongation, refus de clés anciennes sur nouveau reçu et ACL négatives réelles (chmod Linux, icacls Windows). Deux auto-tests par vrai exécutable P4 : creative_crypto 50.0.2, creative_openssl OpenSSL 4.0.3 29 Sep 2026. Aucune preuve de destruction des clés.

| Archive | SHA-256 recalculé | Fichiers |
|---|---|---:|
|15479717279|a81569bb8c082e1c8080e5a5c3f5e13e8f84804803f21ebc29cbb42abb11e98d|80|
|15480576439|54d4243d6ce9933f9bebdfab783135d6a36d1ec9364b5d15a8231cc99d0747da|123|
|15480067083|440dbe9bae415f3452c81a7432a2b0e6eb73bdc5edc811056a04f727c06a5ad2|5|
|15480356545|fb0a40db2caab0dd487c61507b3bba5d995b0407c3d0e36f9b1d38ccca2e2420|2|
|15479892162|7c47de9874f2b4bfccc9617c1ea78fddfc8450f7957409442a8c55b88a421b0c|1|
|15480966448|e49ce3a8b4c9ce94ad6afdac6409ded21d4ecdb6ce94a0d5422fb66bcc8a9f6c|1|
|15479722151|6e8f61c38376a87c1b7175423932da73e49e9819ee0d970c8d50bd9f0ffc0af8|29|

Python indépendant : 241 fichiers externes, 7 SHA/CRC, noms et liens ZIP, 78+121 fichiers empaquetés tailles/SHA et file: SBOM concordants ; 531+558 composants, 55+66 entrées de relations résolues, 8+16 notices déclarées et empreintes exactes. OpenSSL notice blob 49cc83d2ee29d13453188217f0e4edd70c7f842f et SBOM amont OpenSSL 4.0.3 sur les deux plateformes. Manifestes Windows/Linux 4adcc95b83f53f7931f49da5610571bc9a6c9a33ba1d376d81a07f974b1715b1 / 6db78210dfabdd093c8d134e19b93d3a205d6c2b9d1239ceed10a1575ff757fc ; SBOM b5882edcba9409835cbf515be6b431e13ba1494233a705587f4660bd4996853a / 1cc5441ad392b5fa1f7b5f3eb1c8c069e6f84d6c73d60118251e0e66b545e855. Payload 407ef7e78bce710683308ec97c770e07650292c4144f7bd2fb12245d139fcdac : 80 fichiers identiques au paquet Windows. Setup 14193204 octets SHA 3626dea195ab0e96ed66911cf045d113968ec2988363a4207bf8b415cb4a70d5, rapport ca72030613de0c73d19dfdf8d2b10700195b965c651d7e82df8f77398c3963ef, 78 installés vérifiés, huit contrôles et trois empreintes avant/après égales. Deux ICO reconstruites RT_GROUP_ICON/RT_ICON, six images, 370070 octets, SHA 8f1d0fb4e02c6792675e773e157fc922f492b8f335e93e63182bb17d2dfef68c. Compositions v2 identiques : 27 références de base égales au lot précédent et path/blob à arbre Git D ; limite outil sur tentative de retéléchargement individuel des 27. Deux adoptions exactes et verrou retrouvés sur source F et hôte avec SHA recalculés (eb49de96288d272907f1b2d6641e771f07a5f5559b44eec364f58d193d3a34bc, 7d5450cb2d142651b8afa315b5f238efc805dad827d91ba367d8516bc9d49e7a, b2b184e7ba7d755c5329dc35b86d3e4b24db4ff86a720f19b3584eab9587e330). Deux dérivations recalculées depuis les préimages et substitutions exactes, SHA 648f2d7df402f5a34386561e27240eeeb2ddca9e459a4e78e3fb95756fc28245 et 07d67d092cbdf02f82b5761d0f6b70ebb506920c1784f021f70aedc4540fde28. 20 PNG décodés, médianes SQL recalculées 2323.524/9.427, 191.422/12.142, 824.216/15.36, 488.376/40.829, 1191.749/87.778, 1171.972/104.33 ms. B8 JSON sans droit ni rendu, aucun appel générique. Pas de redémarrage local ni réinstallation indépendante Windows. Référence technique qualifiée avec limites ci-dessous, B ouverte.


## Qualification restrictions B8 — CI 46639848555 (01/12/2026)
Commit 777b49cba0daf1da8cd20fa5b66a57040bb7225d, PR #9 brouillon. Neuf journaux, 9/9 success, 4151/4151, zéro skip, zéro erreur/échec unittest.
| Job | ID | Tests |
|---|---:|---:|
| Linux 3.10 |142615827704|679|
| Linux 3.11 |142615827927|679|
| Linux 3.13 |142615828036|679|
| Windows 3.10 |142615828204|680|
| Windows 3.11 |142615828106|680|
| Windows 3.13 |142615828082|680|
| P4 Linux |142615827870|35|
| P4 Windows |142615827341|39|
| UX Chromium |142615827778|B2-B8 OK|

FFmpeg/FFprobe réels x9, Chromium B2-B8 et P4, Setup standard. Six B8 avec cryptography 50.0.2 : AES-KW/GCM, CHQCR1/CHQCR2, récupération, rotation, refus anciennes clés de toutes les générations du dossier, contournement remember, confirmation, demande après retrait et échéance, CAS, gel prioritaire, refus rejeu P2, octets conservés. Deux auto-tests par vrai exécutable P4 : creative_crypto 50.0.2, creative_openssl OpenSSL 4.0.3 29 Sep 2026.

| Archive | SHA-256 recalculé | Fichiers |
|---|---|---:|
|15483967822|fbfaeb9dff2381ecd843b04e7a548ae2229fae17033fcce8e5a6947ac004f096|80|
|15486050536|8a3e32cb75eba8bbda3450add41b2c5145fe2368121fdc56c3166aa498d925a3|123|
|15484920875|af4308583559a4d7b142c0b824ed9f760196119e75be637bbf6663b363b723fb|5|
|15485886001|82246f3e7b0a75aa55101a4550f5c3552bb9632743aab78abe29239aa1d2498b|2|
|15485646145|85bc1aab69f46f038471c7b40fdb748ba6bbd752b9938b27c87fb1b5bb25ad6a|1|
|15486190426|25f05a6e726f589f90d98a02794333dcb10bdcc5c390eb7061d7b13894b82453|1|
|15484307673|edb0daaa1e209723d1386ca461e5d12f6352fa88d8f853cf360d98b2fdfcea98|29|

Python indépendant : 241 fichiers, SHA/CRC, chemins et liens ZIP, 78+121 fichiers empaquetés tailles/SHA et file: SBOM concordants ; 531+558 composants, 55+66 entrées de relations, 8+16 notices vérifiées. Manifestes Windows/Linux a0f821492975b530e96335c0b84c6ece1e794549bc2b3e4b24eaf4773135c925 / bf724fa273f1047bbdeaf683a5360803c51eb75ef95eb7ed686bc54b1a273658 ; SBOM d1ec83c2aef3de1490ee2633747cce9a2270ec9797bf3c46e5688f6f21d61158 / fe0bf7921403534487905e0727fb8b5d6d0459c4191449b11a8215afcfee8b21. Payload c62d35ff4f8d1e26055e23a0280a466e12aff08a03a294d0b27ce8a224c48ef1, 80 fichiers identiques au paquet Windows. Setup 14198396 octets SHA 6fd35b38f124d2e280b0408590f4d57cafe05636ebef74ff027981895df58d6f, rapport 4d6a424225b6f02663a1a5ebbbf9381433bf69f474777300979692dd2ad84b9f, 78 installés vérifiés, huit contrôles et trois empreintes avant/après égales. Deux ICO reconstruites RT_GROUP_ICON/RT_ICON, six images, 370070 octets, SHA 8f1d0fb4e02c6792675e773e157fc922f492b8f335e93e63182bb17d2dfef68c. Compositions v2 identiques, 27 références de base + quatre surcharges + verrou identiques aux compositions précédentes de 46633197604 (sources recalculées lors de la qualification précédente). Pas de nouveau téléchargement individuel de tous les blobs. OpenSSL notice source exacte, composants SBOM et versions runtime concordants. 20 PNG décodés, médianes SQL recalculées 2312.678/9.372, 190.991/12.185, 821.655/15.305, 480.785/39.967, 1185.406/84.885, 1181.689/106.61 ms. B8 JSON sans droit ni rendu, aucun appel générique. Pas de redémarrage local ni réinstallation indépendante Windows. Restrictions qualifiées sur fixtures ; aucune destruction ni qualification de KEK externes. B ouverte.


## CI 46641864470 — référence non qualifiée (01/12/2026)
Commit 0475638364ae1a530f59cc95e7be49af4cccfc54, PR #9 brouillon. Neuf journaux complets : trois jobs réussis (P4 Windows/Linux, UX Chromium), six matrices en échec au socle.
| Job | ID | Résultat |
|---|---:|---|
| Linux 3.10 |142622815580|534/535|
| Linux 3.11 |142622815568|534/535|
| Linux 3.13 |142622815409|534/535|
| Windows 3.10 |142622815369|534/535|
| Windows 3.11 |142622815615|534/535|
| Windows 3.13 |142622815499|534/535|
| P4 Linux |142622815376|35/35|
| P4 Windows |142622815495|39/39|
| UX Chromium |142622815024|B2-B8 OK|

3284 exécutions, 3278 succès, 6 échecs (même test), zéro skip signalé ; 867 exécutions non atteintes. FFmpeg/FFprobe réels x9, 2 auto-tests crypto P4 sur chaque exécutable (cryptography 50.0.2 / OpenSSL 4.0.3 29 Sep 2026), Chromium B2-B8/P4 et Setup standard. Aucune recette B8 Python atteinte. Échec test_local_queue_active_or_missing_output_refuses_backup : premier refus file active laisse studio.db dans le temporaire avant création de pieces_validees.zip ; seconde tentative attend Production IA locale mais reçoit Copie Creative protégée ou indéterminée. Pas de modification du test historique.

| Archive | SHA-256 recalculé | Fichiers |
|---|---|---:|
|15485012482|6f05eeeb991f34b14731f7d1d9853521259d6b33bd59f5fbd964eb5f0cd85734|80|
|15486038193|db870d108e2ce97f167e6940ad7802f852a7a105d835d27321dedbae045cb034|123|
|15486117387|51c753edaf7ce7605b8000619865540c31794def69687ff5f9d95c56c0e08b92|5|
|15486043516|dc51804796a3e7cdfab24157ee521fbcec870f515e226224ad1fcd27e43cd50b|2|
|15484763605|3aaa369293e93a905087b054652838f9cf1a49c2fe999583a01ebdb6b9dcb14b|1|
|15484812591|a9575262e10fa576ffb5b77195e57da94129543c91ecb975c71d69532a04a786|1|
|15485683305|410eb303c1175481b2133030c3f0a3bc8562e335a9d02c9a7a3d5475e460e994|29|

Python indépendant : 241 fichiers, SHA/CRC, chemins et liens ZIP, 78+121 fichiers empaquetés tailles/SHA et file: SBOM concordants ; 531+558 composants, 55+66 entrées de relations, 8+16 notices vérifiées. Manifestes Windows/Linux a11089720ae6ed68625d07c5992a0bfdc0a1dfdacd190f39062b4536c4d30dd0 / d298a1dddf06148fe72118377399db984e425e5a038d6f123eb0cf4b6368ee50 ; SBOM 291e0eff584b99bd755c5e46a09cf3afe1371307c05814e6fa089e4d3c857881 / 67cb03e1850cf288206dbf0447cda61d81192378eccdd044c88a972891a8915d. Payload dbb7c6ca85c9d4d3e59cbb3eb9c9945074b7a4893ce1afb34ec24b5dd66c4fdf, 80 fichiers identiques au paquet Windows. Setup 14200198 octets SHA 87097b03cf8da7ca0a9524f54eb2ffab99ec6ecaa8504a670d6ea0f692341cf5, rapport 8fb81c84c8fb6eefc734786bf6527ee189fd77f197607b2fd11399aafa5c6114, 78 installés vérifiés, huit contrôles et trois empreintes avant/après égales. Deux ICO reconstruites RT_GROUP_ICON/RT_ICON, six images, 370070 octets, SHA 8f1d0fb4e02c6792675e773e157fc922f492b8f335e93e63182bb17d2dfef68c. Compositions v2 identiques, 27 références de base + quatre surcharges + verrou identiques aux compositions précédentes vérifiées sur sources. Pas de nouveau téléchargement individuel de tous les blobs. OpenSSL notice source exacte, composants SBOM et versions runtime concordants. 20 PNG décodés, médianes SQL recalculées 1810.526/8.52, 147.369/9.82, 635.472/12.918, 374.782/37.369, 972.66/71.239, 981.143/92.532 ms. B8 JSON sans droit ni rendu, aucun appel générique. Pas de redémarrage local ni réinstallation indépendante Windows. Intégrité des artefacts confirmée, référence fonctionnelle non qualifiée.


## Qualification correctif sauvegarde et récupération — CI 46643035870 (01/12/2026)
Commit bcd6661eaa54c06899b55f36adbd581100c1a392, PR #9 brouillon. Neuf journaux, 9/9 success, 4151/4151, zéro skip, zéro erreur/échec unittest.
| Job | ID | Tests |
|---|---:|---:|
| Linux 3.10 |142626883818|679|
| Linux 3.11 |142626883647|679|
| Linux 3.13 |142626883657|679|
| Windows 3.10 |142626883788|680|
| Windows 3.11 |142626883663|680|
| Windows 3.13 |142626883805|680|
| P4 Linux |142626883535|35|
| P4 Windows |142626883486|39|
| UX Chromium |142626882968|B2-B8 OK|

FFmpeg/FFprobe réels x9, Chromium B2-B8 et P4, Setup standard. Six anciens échecs test_local_queue_active_or_missing_output_refuses_backup résolus, test historique intact (comparatif Git). Six B8 avec cryptography 50.0.2 réussies : récupération du vrai bundle P2 sans réinjection, refus, protection des copies locales/externes simulées/temporaires, classification SQLite immutable, sidecar fictif conservé, compatibilité historique. Deux auto-tests par vrai exécutable P4 : creative_crypto 50.0.2, creative_openssl OpenSSL 4.0.3 29 Sep 2026.

| Archive | SHA-256 recalculé | Fichiers |
|---|---|---:|
|15485904504|dc94bcfb6a64479a20f8c8986da5759d44497e515653a7c84d91059c12d77044|80|
|15484984812|3d41f4f3fd94e42a9484260fc7274f1ba082f4c8d959cc6dd33d03e6cc063d65|123|
|15484904824|fa46e5d3a6cb4b979c5f24828f3a7fb584ba1ea12fb0372dccfb2c4e77b2fc38|5|
|15485518393|27a404e9ade53f843a66a3771d7b6707e8ecd2067ae4a7b465754216b7891d36|2|
|15485684735|dd7adae2a7e20cf15908c5f91b689ee8c1dfbc100211a7253d67fc7e7eb145c3|1|
|15485439419|6f9b4b66ddd001862ee41df9b8c8cbddb24ad66e60adc9244e7878cc32276882|1|
|15485944462|eedfda429f318b5ef0efa949988d15a420c18cdfaa98b81c2445b5e488fe1b2d|29|

Python indépendant : 241 fichiers, SHA/CRC, chemins et liens ZIP, 78+121 fichiers empaquetés tailles/SHA et file: SBOM concordants ; 531+558 composants, 55+66 entrées de relations, 8+16 notices vérifiées. Manifestes Windows/Linux 038dec3f30030784072d459c120c8d5325769004d2bfc88c8374fc4d04777ffa / c2ac7b01a07ce2ec5b8508bd05fe2d6dac3fd3c0942b8bffdfb25670a0e45d04 ; SBOM 387f0f0ae7b3b15312d045013bd7bade7385004a08d21c677103211cce09aaf5 / b092cb3f3bb5ddc614b0593eac12e82378aebfcc2e2f5e52f2aa4f2bb4882c63. Payload 10a397ae9108ff801987cfa4b8c7906a9496f7fcc947f05d7c62f9c779c9dca2, 80 fichiers identiques au paquet Windows. Setup 14202088 octets SHA de3ebf0b48ea9f2b583b183662ad25b75029c45ba27eaa61b38eee14c624feaa, rapport c7917cc78be08f4e1dd9de15d964a4c06572d1589a6b9a6e183c2db39b0e59c8, 78 installés vérifiés, huit contrôles et trois empreintes avant/après égales. Deux ICO reconstruites RT_GROUP_ICON/RT_ICON, six images, 370070 octets, SHA 8f1d0fb4e02c6792675e773e157fc922f492b8f335e93e63182bb17d2dfef68c. Compositions v2 identiques, 27 références de base + quatre surcharges + verrou identiques aux compositions précédentes vérifiées sur sources. Pas de nouveau téléchargement individuel de tous les blobs. OpenSSL notice source exacte, composants SBOM et versions runtime concordants. 20 PNG décodés, médianes SQL recalculées 1792.81/8.474, 142.092/9.567, 608.626/12.448, 369.97/37.131, 939.402/73.46, 936.281/86.937 ms. B8 JSON sans droit ni rendu, aucun appel générique. Pas de redémarrage local ni réinstallation indépendante Windows. Protection des copies et récupération diagnostique qualifiées sur fixtures ; aucune preuve de gestion durable des KEK externes ou d'effacement. B ouverte.


## Qualification inventaire B8 — CI 46645033459 (01/12/2026)
Commit 864e2d114c42d6e0e850c7cccfcbc88be1bdbca1, PR #9 brouillon. Neuf journaux, 9/9 success, 4151/4151, zéro skip, zéro erreur/échec unittest.
| Job | ID | Tests |
|---|---:|---:|
| Linux 3.10 |142633911943|679|
| Linux 3.11 |142633912072|679|
| Linux 3.13 |142633912021|679|
| Windows 3.10 |142633912054|680|
| Windows 3.11 |142633912114|680|
| Windows 3.13 |142633912254|680|
| P4 Linux |142633912196|35|
| P4 Windows |142633912299|39|
| UX Chromium |142633911512|B2-B8 OK|

FFmpeg/FFprobe réels x9, Chromium B2-B8 et P4, Setup standard. Six B8 avec cryptography 50.0.2 réussies : inventaire des cinq périmètres, octets chiffrés et reçus, copie temporaire, destination absente, refus confirmation, préservation des copies contrôlées et veto. Six tests historiques de sauvegarde réussis. Les limites extrêmes et ZIP malformés n'étaient pas exercés par la recette de cette référence. Deux auto-tests par vrai exécutable P4 : creative_crypto 50.0.2, creative_openssl OpenSSL 4.0.3 29 Sep 2026.

| Archive | SHA-256 recalculé | Fichiers |
|---|---|---:|
|15485679835|7757f7ea6c574700c93d8cb9ffc08b55e2357c6bb720e3c3417f725314d7cd39|80|
|15487231961|bf1435efc5cf15ba6333f00a76c3058f1652e0fef07114937cbc049e4dcf92f7|123|
|15487212275|f376119320497c3c5cd6c2fccbf4c7e55e23e0ddd458bd75ad642bb650dca700|5|
|15487887015|1ef8787e71421bc88dcd725cfb0d658f230d1b93ed2374338addd7bb85d51604|2|
|15487562206|e93041b24f2002926968676c3271f079419dc449d9b997c13c2f36abdf742be9|1|
|15487611815|db36329478d172b9d596b018444b2237d8eeeae835a84a1b0d10fb2f9bc3e2ce|1|
|15487576854|f2d7a3f271bab5457dee77175373cc95f60a105608b6e9a5e9926c416ebd869e|29|

Python indépendant : 241 fichiers, SHA/CRC, chemins et liens ZIP, 78+121 fichiers empaquetés tailles/SHA et file: SBOM concordants ; 531+558 composants, 55+66 entrées de relations, 8+16 notices vérifiées. Manifestes Windows/Linux 31e3fc901bafaf6178f333fc8b43b5bc7424b5b93260f9d8b8ccb0e7ff7ed56e / bbebeecc30826aaef29426620b8f74817e2afdca4ac3e1c9d4894d2ca60ed258 ; SBOM 53903be9007fa293a0c06dcd9dab49af960108781f63df3f9e0964291eb594d6 / da8b1d3eacf58cd35d870f61b2e96c54aeefa6f1577d4781671f29ed53ec074c. Payload 3646315950d86a8ecf0ba5e35d694d047cdb40ad62303e04e510a03f8e493746, 80 fichiers identiques au paquet Windows. Setup 14209448 octets SHA 3126d639e0f72a9adee6a2b14f12f1c89abb9ef8a5f3161c4fb47b18dda76780, rapport 933c320948bb2f36e037f4d0d4b4d62c87e768f133797866bf40a0da333a5499, 78 installés vérifiés, huit contrôles et trois empreintes avant/après égales. Deux ICO reconstruites RT_GROUP_ICON/RT_ICON, six images, 370070 octets, SHA 8f1d0fb4e02c6792675e773e157fc922f492b8f335e93e63182bb17d2dfef68c. Compositions v2 identiques, 27 références de base + quatre surcharges + verrou identiques aux compositions précédentes vérifiées sur sources. Pas de nouveau téléchargement individuel de tous les blobs dans le relevé initial. OpenSSL notice source exacte, composants SBOM et versions runtime concordants. 20 PNG décodés, médianes SQL recalculées 1958.333/9.468, 154.534/10.365, 649.803/13.38, 395.435/39.421, 1028.953/82.388, 1071.309/115.188 ms. B8 JSON sans droit ni rendu, aucun appel générique. Pas de redémarrage local ni réinstallation indépendante Windows. Inventaire de référence qualifié sur fixtures dans le périmètre des assertions ; aucune preuve d'exhaustivité, de gestion durable des KEK externes ou d'effacement. B ouverte.


## Qualification récupération externe et séparation inter-dossiers — CI 46647606987 (01/12/2026)
Commit e7aeceb48abe2386775ce10fe4e917b49774c79f, PR #9 brouillon. Neuf journaux, 9/9 success, 4151/4151, zéro skip, zéro erreur/échec unittest.
| Job | ID | Tests |
|---|---:|---:|
| Linux 3.10 |142642968532|679|
| Linux 3.11 |142642968632|679|
| Linux 3.13 |142642968754|679|
| Windows 3.10 |142642968661|680|
| Windows 3.11 |142642968525|680|
| Windows 3.13 |142642968764|680|
| P4 Linux |142642968291|35|
| P4 Windows |142642968475|39|
| UX Chromium |142642967938|B2-B8 OK|

FFmpeg/FFprobe réels x9, Chromium B2-B8 et P4, Setup standard. Six B8 avec cryptography 50.0.2 réussies : précontrôle ZIP 8193 membres et répertoire central >8 Mio, faux ciphertext, SQLite illisible, récupération du vrai bundle externe sur destination simulée avec fichier live indisponible, refus clé/empreinte/nom/copie partielle/destination, aucune réinjection, conservation des copies, refus des clés historiques des deux dossiers draft/standard du même profil commun lors de remember et rotate, retrait et veto. Six tests historiques de sauvegarde réussis. Deux auto-tests par vrai exécutable P4 : creative_crypto 50.0.2, creative_openssl OpenSSL 4.0.3 29 Sep 2026.

| Archive | SHA-256 recalculé | Fichiers |
|---|---|---:|
|15489260179|d1acdc4892c33d7369f88212be8fd8090f02991021f757ea6150c995a2a2fe39|80|
|15487139969|7869dce1c8f37552d0781bddd0c08092a9fb2f0656719402ccb0c61ef5ad195f|123|
|15487539940|8a0c63986b4f2dfaab332ae13ae05c7b4ff3452dc2b6263c46f096d6262cb2eb|5|
|15488042142|02f483c98dd6c7ff5a40fa3f18054a45918d49b082a067441b52a0ac3222b1f9|2|
|15488262042|87d4e348a28cfba0fddbec98317c4f6f061334725c7ba1dc98c30e5621ab3042|1|
|15489305087|6fec8bd1423b05f1e73cf71874c1b3652d67d68f013bdaf71d57ec512c310af6|1|
|15487764595|2352792a77e4ce74fff28ffa49a5e285909a31bbdf1c63e1f00dfa524b30838f|29|

Python indépendant : 241 fichiers, SHA/CRC, chemins et liens ZIP, 78+121 fichiers empaquetés tailles/SHA et file: SBOM concordants ; 531+558 composants, 55+66 entrées de relations, 8+16 notices vérifiées. Manifestes Windows/Linux 158390ac71cf1c0a760bfff88d098d650ddfe59f115685c8d1d7cddc18de454a / cda5054caf965bd1f0dc530aef27f2202cb718327d05effa29d6986fa816ab19 ; SBOM d7d3c468cac6af7689218c648f86d5a64142d5d1927da0a463638f057bf2fdc4 / 3a7acaf94230426a895a884a34df1b46b2876eaf94a46d2c94d2465cadef509e. Payload b7832a1ceebe06ead59a3da9595dafc9445a974f097c8297adc4312e042cafa3, 80 fichiers identiques au paquet Windows. Setup 14213866 octets SHA 6c3513cedd6e0190dc1c6b745508fb8b0229e0e5bb31b3db95b99e5cd778161b, rapport c7ed0102a91eca02078db1dc728356dafaf5127337d406360d548897ab62ab84, 78 installés vérifiés, huit contrôles et trois empreintes avant/après égales. Deux ICO reconstruites RT_GROUP_ICON/RT_ICON, six images, 370070 octets, SHA 8f1d0fb4e02c6792675e773e157fc922f492b8f335e93e63182bb17d2dfef68c. Compositions v2 identiques, 27 références de base + quatre surcharges + verrou identiques aux compositions précédentes vérifiées sur sources. OpenSSL notice source exacte, composants SBOM et versions runtime concordants. 20 PNG décodés, médianes SQL recalculées 2320.639/9.305, 183.997/12.214, 776.206/14.748, 474.373/39.542, 1151.663/80.763, 1148.523/96.551 ms. B8 JSON sans droit ni rendu, aucun appel générique. Pas de redémarrage local ni réinstallation indépendante Windows. Pas de preuve d'indépendance physique/humaine ou de destruction. Référence qualifiée dans les assertions exécutées ; B ouverte.


## Qualification protection des bundles P2 et garde ZIP mutualisée — CI 46650594946 (01/12/2026)
Commit 26b8f1e3fbd3fcf004e4bf56e1407fd2a1b06da9, PR #9 brouillon. Neuf journaux complets, 9/9 success, 4151/4151, zéro skip, zéro erreur/échec unittest.
| Job | ID | Tests |
|---|---:|---:|
| Linux 3.10 |142653401330|679|
| Linux 3.11 |142653401073|679|
| Linux 3.13 |142653401565|679|
| Windows 3.10 |142653402171|680|
| Windows 3.11 |142653401160|680|
| Windows 3.13 |142653400935|680|
| P4 Linux |142653401066|35|
| P4 Windows |142653400968|39|
| UX Chromium |142653400590|B2-B8 OK|

FFmpeg/FFprobe réels x9, Chromium B2-B8 et P4, Setup standard. Six B8 avec cryptography 50.0.2 réussies : vrais bundles fictifs, protection de common et manifest.json, refus purge/remplacement/publication/écrasement du temporaire, conservation des empreintes, inventaire local/externe, ZIP 8193 membres refusé avant allocation via inventaire et garde, historique préservé. Six tests historiques de sauvegarde réussis. Deux auto-tests par vrai exécutable P4 : creative_crypto 50.0.2, creative_openssl OpenSSL 4.0.3 29 Sep 2026.

| Archive | SHA-256 recalculé | Fichiers |
|---|---|---:|
|15489678262|27baffa381e7e963b857de66ab81721c7910ec2c141cd33506c4f8797d2a6843|80|
|15489213331|a6d8e27c25a9ac1815275eeb6798ff6fc6cef101add6de604877e52b5d35b25b|123|
|15489958243|cbf116a52e9054df0d979939184261d70ef77e06f223536eb3e40ad8b424345d|5|
|15489288698|8e155088221ef1f834f67dced99f73be92619d37a00bcb3dff5a989bf99c7587|2|
|15489978308|d9716c7f4ddd823b43a3f48579a2de0068da1c0e154e49d49091d6e778cfd6c6|1|
|15489338365|a0e24e3bf62fda81333cc2567d9a27f4775008a86c320635a9128b944578f615|1|
|15489308508|18016b26927355a95310df0c02adb32ca26eecae5a2be7a6f07f9bc828ebd134|29|

Python indépendant : 241 fichiers, SHA/CRC, chemins et liens ZIP, 78+121 fichiers empaquetés tailles/SHA et file: SBOM concordants ; 531+558 composants, 55+66 entrées de relations, 8+16 notices vérifiées. Manifestes Windows/Linux ee5a591811fa2ca05cb8fdd031d9b0b64412a2b751597e49c9404222f1909e7d / f1dc387cb24221a0a66554a0ec53bcb2bef224f1965958db19c5f9ec78cbef0f ; SBOM fd1bbf97bf7d5bcd7e6c5f4a1cec8cb21ebf5361641019c31dd445343b9ee544 / e23dd1ccad265733cf81b6993001064237a9b1b90c4fdc44a6ad2b3f28b15823. Payload 95ead99c5483298cc258deb802784b24578ec7aa2a86740ef48c80ad79f2268d, 80 fichiers identiques au paquet Windows. Setup 14215464 octets SHA 0f41181a9728e56105fecfca933f25ea1596dddfe79f41b7afe6ee7bc17940b2, rapport ed36bd3f768b389457b2e9e970d201cd109cd679dfabf18d934547086a540818, 78 installés vérifiés, huit contrôles et trois empreintes avant/après égales. Deux ICO reconstruites RT_GROUP_ICON/RT_ICON, six images, 370070 octets, SHA 8f1d0fb4e02c6792675e773e157fc922f492b8f335e93e63182bb17d2dfef68c. Compositions v2 identiques, 27 références de base + quatre surcharges + verrou identiques aux compositions précédentes. Nouveau téléchargement individuel des 27 blobs base64 par lots 14+13 sur D 6af61d2a29a8a6649d5dba1e06d808fa3b84d5a0 : 27 SHA-256 recalculés concordants avec les rapports. Deux adoptions et verrou retrouvés sur source F b6f1ce19a0cf5430aeca8cfd004669819b310cca et hôte avec SHA recalculés (eb49de96288d272907f1b2d6641e771f07a5f5559b44eec364f58d193d3a34bc, 7d5450cb2d142651b8afa315b5f238efc805dad827d91ba367d8516bc9d49e7a, b2b184e7ba7d755c5329dc35b86d3e4b24db4ff86a720f19b3584eab9587e330). Deux dérivations recalculées depuis les préimages et substitutions du script exact du commit qualifié, SHA 648f2d7df402f5a34386561e27240eeeb2ddca9e459a4e78e3fb95756fc28245 et 07d67d092cbdf02f82b5761d0f6b70ebb506920c1784f021f70aedc4540fde28. OpenSSL notice source exacte, composants SBOM et versions runtime concordants. 20 PNG décodés, médianes SQL recalculées 1709.223/6.972, 140.373/9.161, 603.139/11.356, 353.25/29.571, 871.059/61.904, 874.155/76.321 ms. B8 JSON sans droit ni rendu, aucun appel générique. Pas de redémarrage local ni réinstallation indépendante Windows. Coûts Actions non vérifiés. Référence technique qualifiée dans les assertions exécutées, aucune preuve de gouvernance ni destruction réelle ; B ouverte.
