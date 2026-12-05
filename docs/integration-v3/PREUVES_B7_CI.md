# B7 — audit du premier candidat, 01/12/2026

Référence cf44c3f24f4847ef5f46771c70688b89dcf915e4, CI 46616189700, PR #9 brouillon.
Neuf journaux examinés ; trois jobs success et six failure.

| Job | ID | Réussis/exécutés |
|---|---:|---:|
| Linux Python 3.10 |142533794322|675/678|
| Linux Python 3.11 |142533794207|675/678|
| Linux Python 3.13 |142533794117|675/678|
| Windows Python 3.10 |142533794192|676/679|
| Windows Python 3.11 |142533794101|676/679|
| Windows Python 3.13 |142533794291|676/679|
| P4 Linux |142533793723|35/35|
| P4 Windows |142533794182|39/39|
| UX Chromium B2-B7 |142533794206|success|

535+9+6+6+6+3+2+3+1+107/108 par environnement, 74 P4 : 4145 exécutées, 4127 réussies, 18 erreurs, zéro skip. FFmpeg et FFprobe réels sur les neuf jobs. Les trois historiques finance HTTP originaux réussissent x6 (18/18), y compris confirmation, réconciliation R05 et refus de recréation de ledger. Six recettes B7 contexte réussies, Chromium B2-B7 réussi, P4 Chromium empaquetés, Setup compte standard. Les quatre maintenance adaptées : un succès et trois erreurs par environnement. Trois cas capture échouent sur mc._open de la base commune (fichiers auxiliaires) : test_common_commands_route_and_preserve_receipts, test_incoming_creative_ledger_refused_in_fresh_profile, test_lost_ledger_inspection_only_and_recreated_db_refused. Aucun changement de compteurs ou contournement du veto. Reproduction indépendante sur SQLite fictif local : connexion writable WAL fermée -> studio.db seul ; ouverture mode=ro et SELECT puis fermeture -> studio.db-wal et studio.db-shm présents. Le précontrôle Creative hors ligne de B7 précède le vrai P0 et peut créer précisément les sidecars qu'il interdit. Le coordinateur P2 existant ouvre en immutable sous verrou exclusif, vérifie sidecars, P2, binding Cloud, R05 et intégrité. Correction ciblée : supprimer les deux prélectures redondantes avant capture/restore_missing, conserver le garde avant DB dans les autres commandes ; renforcer le cas maintenance existant avec refus pendant connexion DB active et absence de sidecars à la capture. Aucune suppression de WAL/SHM ni modification des barrières.

## Vérification indépendante des téléchargements (octets)

| ID | Nature | SHA-256 recalculé | Fichiers |
|---|---|---|---:|
|15470232295|Windows|d04f352b47a8639beed0a8d58adf4b61b884f1ef5b9b2ae06b540e03ccadbcb2|59|
|15469529769|Linux|c8ede865a6bf53aa9c577d6ccafd9f483c19e01a890c5315b102ada708e4c99c|100|
|15471765162|Setup|aa66e552424abfb912b4db265f2462a6c3a97bfcc6c279ee0d573b1839e20da5|5|
|15471330862|Payload|3aa7ca035004c8562cd9ee23015cbd9f1e8bc935be54abd78218796ee22bcff0|2|
|15471675284|Composition Windows|47ddb0ade1dc9a75c15b56b1beb299b7bf21371b93ca7669d5d3da50e855df8d|1|
|15469942122|Composition Linux|79d5242a0db74ed80c0e74a467928aac7384d44d7d4e248471277682cec32f3c|1|
|15471115998|UX|a7373726994e228de3726e0ac4f104555327ec275fb7564ddf2fc659975cad70|28|

Sept SHA-256 comparés aux métadonnées GitHub, CRC, noms uniques, chemins ZIP sûrs, absence de liens symboliques. 196 fichiers externes. 57+98 fichiers empaquetés : ensembles, tailles et SHA-256 des manifestes et composants file: SBOM identiques ; 452+479 composants, 49+62 relations dont toutes les références résolues ; 3+10 notices non vides et statut développement non commercial. Manifestes Windows 26c6b54a71bdd69c70a826876c226950b24f2e66b322e5ba49d0bf306e9963ba ; Linux 74f67836c0660291234a6c28f8291c7a8889976f8a9961319e57f517d3fb08ae ; SBOM Windows 1bf3da8fd19017a4e69cd73001224cf512853662d7a77fa3c60d032ec2db8478 ; Linux 5577ad563280144e0742f184933323f56673a095d21ed7f27bc82604749bf192. Payload interne 82d67998a486e18b71c89308d6de71fcdcd836bb9e580043adf2fc2898653be6, 59 fichiers (hors dossiers ZIP) identiques octet pour octet au paquet Windows. Setup 11581682 octets SHA-256 30431041ddb1b9b23ca00389cf93e0ae79e21f98449f6d0aa58b9ff426783d3d ; rapport ad77327b823f05b95ccbcb3f53cd75b1ad43293bf52fadee533efaf8a244755c, huit contrôles vrais et trois empreintes avant/après égales, 57 fichiers installés vérifiés dans rapport. Deux ICO reconstruites depuis RT_GROUP_ICON et RT_ICON, six résolutions, SHA-256 8f1d0fb4e02c6792675e773e157fc922f492b8f335e93e63182bb17d2dfef68c. Deux compositions identiques sémantiquement, host exact et distribution D 6af61d2a29a8a6649d5dba1e06d808fa3b84d5a0, commercial_release=false. 27 couples path/git_blob retrouvés sur l'arbre Git D non tronqué ; listes path/blob/sha256 identiques au ZIP B6 vérifié localement. Pas de nouveau téléchargement des 27 octets Git.

20 PNG décodés, médianes de cinq répétitions recalculées (historique/intégré ms) : objectives 2060.873/9.559, insights7 161.228/10.793, insights30 685.5/13.86, agents 425.022/40.858, missions 1120.999/91.735, commande 1113.884/112.713. Six égalités de réponses rapportées. Fixtures CI, pas de mesure PC. B7 : anonymous=401, cancel_unchanged=true, generic_api_called=false, opacity=75, start_ticks=480000, title_saved=true, undo_revision=6, revoked_context_refused=true, rights_granted=false, render_allowed=false. B2-B6 rapports présents. Aucun redémarrage indépendant des exécutables ni nouvelle installation Windows locale ; contrôle des archives, pas conformité licences.

Décision : B7 non qualifiée globalement ; finance HTTP et éditeur natif réussis dans cette CI, maintenance ouverte. A/B1-B6 références historiques maintenues, aucune clôture B. Correctif et B8 exigent qualification nouvelle complète.
