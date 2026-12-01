# Phase B — fondations hors ligne

Nouveau paquet ai_studio.multimedia, sans changement aux routes, à la configuration,
aux agents, à la base métier ni au frontend. Bibliothèque Python uniquement.
Le chemin de base est fourni par un appelant local de confiance. SQLite user_version=2 (migration additive depuis v1),
BEGIN IMMEDIATE, synchronous FULL, transactions courtes et journal d'états append-only.
Ne pas ouvrir ce fichier via une route HTTP ; les données et le répertoire doivent être privés.
Pas de suppression de données ou de migration destructive. Version inconnue refusée.

## Contrats
Request : fournisseur, modèle, capacité, prompt, durée entière, ratio, ID opaque
de référence, scénario démo. Validation stricte et devis zéro micro-USD versionné.
Catalogue immuable ; Runway désactivé, paramètres et tarifs non vérifiés laissés inconnus.
Provider : diagnostic, modèles, soumission, suivi. BudgetPort/MediaPort sont des
interfaces provisoires, sans implémentation financière ni import concurrent au studio.
L'approbation démo lie le hash de la demande à une référence unique. Elle ne constitue
PAS une preuve d'identité du propriétaire : future intégration auth/approvals obligatoire.

## États et reprise
draft -> awaiting_approval -> ready -> submitting -> accepted -> running -> succeeded.
Échec/refus, annulation et uncertain sont distincts. La clé de requête est unique ;
une réutilisation avec un contenu différent est refusée. Acquisition atomique,
jeton de possession, une génération active maximum (y compris incertaine), CAS des polls.
Le réseau et le paiement ne sont pas implémentés. Après crash en submitting, aucun
rejeu ; recover_submission exige confirmation explicite ET acquisition du verrou OS
commun à la soumission complète (flock Linux, msvcrt Windows). Une tâche acceptée reprend par poll après redémarrage.
La résolution démo explicite ferme la tâche en failed, ne la renvoie jamais. Annulation
locale avant soumission seulement ; une annulation distante démo est un scénario.
Le statut n'est pas une progression en pourcentage.

## Exemple local sans réseau
    from pathlib import Path
    from ai_studio.multimedia.contracts import Request
    from ai_studio.multimedia.repository import Repository
    from ai_studio.multimedia.service import Service
    r = Repository(Path("data") / "multimedia" / "jobs.sqlite3")
    s = Service(r)
    j = s.create("demo-1", Request("demo", "demo-video", "text_to_video", "Scene fictive", 5, "16:9"))
    r.request_approval(j["id"])
    r.approve_demo(j["id"], j["request_hash"], "approval-1")
    s.submit_next()
    s.poll(j["id"])
    s.poll(j["id"])

Utiliser une nouvelle clé pour une nouvelle demande. Réexécuter uniquement les étapes
adaptées à l'état courant. Aucun secret ni SDK ni requête réseau. Les scénarios auth,
balance, limit, rate_limit, network, lost_response, slow, queued, failed, unknown,
cancel sont des fixtures déterministes. download_failure simule une coupure au premier transfert ; un second appel explicite
peut récupérer le résultat sans soumission. succeeded reste un état distant simulé,
indépendant du résultat vérifié localement. Aucune réservation réelle ni comptabilité parallèle.
Pas de webhooks, ni worker de fond, ni progression fictive, ni interface publique.

## Tests et limites
python -m unittest discover -s tests -p test_multimedia.py -v
Le workflow Tests existant découvre le module (push main seulement, PR toutes branches).
Recette Chromium existante : non-régression de V2 uniquement, aucun écran cloud.
À compléter : coordination avec le verrou de maintenance du socle, sauvegarde globale,
gestion des données sensibles (prompts), droits de référence, quotas communs de stockage,
erreurs normalisées plus complètes, import studio,
contrat financier réel et autorisation propriétaire. Ne pas utiliser en production.
Phase C : adaptateur Runway testé par transport simulé et jamais activé par défaut.

## Lot B2 — transfert local et reprise
Le verrou <base>.operation.lock est persistant et ne doit jamais être supprimé.
Le service tient ce verrou de l'acquisition SQLite jusqu'au retour de soumission ;
recover_submission refuse une opération active même avec confirmation. Un arrêt brutal
libère le verrou OS mais laisse submitting, sans rejeu. Les méthodes basses du dépôt
(claim/finish_submission/begin_media) sont internes : elles ne constituent pas une
frontière d'autorisation ; ne pas les appeler hors du service sauf tests.
Les anciennes versions ne coopèrent pas : arrêter tous les anciens processus avant migration.

Service.download(job_id) après succeeded : FFmpeg CPU produit un MP4 H.264 fictif
(2/5/10 s, petit format correspondant au ratio, sans son), transfert en flux local,
FFprobe avec protocole file et références externes désactivées, taille, durée, codec,
dimensions et SHA-256 contrôlés. Aucun prompt ni fichier de référence envoyé à FFmpeg.
Aucune URL, aucun transport réseau, aucun modèle IA. Métadonnées de résultat dans
media_attempts (downloading/failed/verified), trois tentatives maximum, fichier <=4 Mio,
quota physique dédié 128 Mio (sources/partiels inclus), chemins opaques générés localement.
Répertoire de stockage privé adjacent à la base ; ne pas exposer les chemins ou les tokens.
Les fichiers partiels et orphelins restent conservés ; après interruption, une nouvelle
tentative explicite est nécessaire. Le fichier vérifié n'est jamais écrasé et son hash
est revérifié à chaque récupération ; corruption => blocage. Pas de nettoyage automatique.
Pas de durabilité garantie après coupure électrique, ni sandbox OS FFprobe, ni intégration
à la médiathèque ou aux sauvegardes globales. Pas de téléchargement réseau sécurisé en B.
Les tests exigent FFmpeg/FFprobe avec libx264 (installés par la CI), sans génération payante.
Commande : python -m unittest discover -s tests -p "test_multimedia*.py" -v.

## Clôture logicielle — 2026-11-30
Commit f90e566, workflow 46426752284 : 7/7 jobs réussis, 378 tests par
configuration Python (23 cloud), trois Windows, trois Linux, Chromium.
Journaux des six jobs Python vérifiés : tous OK, notamment WinError 32 corrigé,
verrou interprocessus réel et MP4 réel. Clôture du périmètre hors ligne uniquement.
Les limites communes (sauvegarde, authentification, finance, isolation OS) restent ouvertes.
