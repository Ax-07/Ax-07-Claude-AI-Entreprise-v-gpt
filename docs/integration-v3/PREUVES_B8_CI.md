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
