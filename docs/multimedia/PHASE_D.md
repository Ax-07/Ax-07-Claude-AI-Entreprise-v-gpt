# Phase D1 — Command HQ Creative (simulation locale)

C validée sur 2dfd98a / 46431084353 (7/7, 419 tests). Creative est un écran du
menu Command HQ, construit depuis index_source.html et index.html généré.
Routes /api/creative derrière session propriétaire, Host, X-AI-Studio et Origin
existants ; erreurs normalisées, aucune URL distante, clé, chemin ni token média
retourné. Aucun nouveau serveur, aucun appel réseau fournisseur.

GET /api/creative?offset=0 : catalogue par mode, état fournisseur, 50 tâches.
POST /api/creative/settings : uniquement preferred_provider (préférence dans KV
du socle, jamais une activation). Clé Runway : présence booléenne, aucune saisie,
lecture de valeur retournée, test réseau ou stockage de secret.
POST /api/creative/estimate : validation exacte des paramètres, prix indicatif,
version et montant payable zéro. POST /api/creative/jobs : clé d'idempotence,
création en attente de validation ; le hash lie la confirmation humaine au contenu.
POST /api/creative/jobs/{id}/approve : confirmed=true + hash exact.
Actions submit, poll, cancel, download, recover, resolve ; confirmation explicite
pour annulation et récupération. Soumission ciblée, n'acquiert jamais une autre
tâche ; une seule génération active/incertaine commune. Aucune soumission automatique.
Runway : fixtures reconstruites depuis SQLite (UUID local, état précédent), GET
simulé après 5 s minimum ; annulation reste incertaine jusqu'à résolution explicite.
Demo : annulation locale avant ou pendant état actif, sans effet externe.
Image vers vidéo : uniquement référence fictive intégrée, aucun upload réel.
Les simulations ne représentent pas une vidéo générée par IA ; FFmpeg CPU produit
une séquence bleue H.264. Runway utilise la politique de téléchargement C, sans DNS.
GET /api/creative/jobs/{id}/history : événements et tentatives ; preview : MP4
vérifié depuis les mêmes octets servis, SHA-256 et taille sous verrou. Auth obligatoire,
identifiant strict, aucun chemin libre, pas de fichier non vérifié, pas d'écrasement.
Aucun Range dans D1 (petits fichiers <=4 Mio), réponse complète ; codec navigateur
peut varier. Pas de worker automatique, de fonds réels, de clés modifiables ou de
référence privée, de médiathèque studio, ni de sauvegarde intégrée. Pas de phase E
avant validation de D. Tests API, Chromium sur base fictive, FFmpeg CPU.

Durcissement D1 : lecture JSON dédiée limitée à 16 Kio et délai de lecture socket,
Content-Length unique, refus Transfer-Encoding, MIME JSON, doublons, NaN et UTF-8
invalides. Tests API de refus et annulation incertaine Runway, tests responsive
Chromium 768/375 et messages de suivi. Le test du verrou HTTPS invoque réellement
la fonction originale (pas une exception inventée par le mock).

## D2 — audit UX et lecture vidéo
Le devis vérifié est invalidé dès modification des champs ; les contrôles sont
neutralisés pendant une requête et la réponse est liée à son instantané. Le lecteur
propose un lien de secours et un message explicite si le codec n'est pas disponible.
Les plages HTTP simples (206/416) sont servies uniquement à partir des octets déjà
vérifiés, après authentification, sans cache ni accès cross-origin. Les plages
multiples ou malformées sont refusées. Tests de décodage FFmpeg sans erreur, ranges,
corruption et authentification ; Chromium vérifie la lecture effective si le codec
est disponible (sinon fallback explicite et décodage par FFmpeg en CI Python).

Tests additionnels : appels HTTP concurrents (même clé et soumission ciblée, un
seul gagnant), arrêt puis réouverture du serveur HTTP sur le même répertoire,
persistance des préférences, validation, tâche, média et historique, absence de
nouveau POST simulé. Ce test redémarre le serveur dans le même processus, pas le système.

## D2 — correction du démarrage concurrent
CI 46435718636 / 2be3c85 : 1/7 vert (Chromium, décodage H.264 effectif),
six configurations Python : 430 tests, un échec identique chacune,
test_concurrent_requests_and_targeted_submit HTTP 401 pendant la création simultanée.
Le code historique auth.get_key publie via O_TRUNC après lecture absente ; plusieurs
premiers accès peuvent écraser la clé du propriétaire. Correction sur la branche cloud
uniquement : écrire et fsync un fichier privé temporaire, publier par lien dur atomique
sans remplacement, relire la clé gagnante. Aucun changement de cookie, Host, CSRF,
autorisation ou emplacement ; une clé existante n'est jamais écrasée. Clé endommagée
ou système sans liens durs : échec fermé ; intervention propriétaire nécessaire.
Les fichiers temporaires créés par l'appel sont retirés ; un arrêt brutal avant nettoyage
peut laisser un fichier temporaire privé, à contrôler en maintenance. Aucun ancien fichier
supprimé. Compatible NTFS et systèmes POSIX avec liens durs, pas de garantie FAT/exFAT.
Arrêter les anciens binaires avant exploitation concurrente. Le test HTTP original reste
inchangé ; cinq tests ajoutés (barrière de threads, processus distincts, conservation,
clé endommagée, refus en cas d'échec de publication). CI corrective à vérifier.
Signaler au chantier socle : même get_key historique constaté sur 1f251264, aucune écriture
sur cette branche. D non clôturée tant que la CI corrective n'est pas entièrement verte.

## Clôture logicielle D — 30 novembre 2026
35ce0e1 / 46438155354 : sept jobs verts, 435 tests par configuration Python.
Les six journaux confirment les cinq tests de publication de session et le test
HTTP concurrent original. Chromium confirme le décodage et la lecture H.264.
D1 et D2 clôturées en simulation ; E peut être développée. Pas d'activation réelle.
