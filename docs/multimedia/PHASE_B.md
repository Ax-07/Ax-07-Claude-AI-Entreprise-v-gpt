# Phase B — fondations hors ligne

Nouveau paquet ai_studio.multimedia, sans changement aux routes, à la configuration,
aux agents, à la base métier ni au frontend. Bibliothèque Python uniquement.
Le chemin de base est fourni par un appelant local de confiance. SQLite user_version=1,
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
rejeu ; recover_submission exige l'arrêt effectif des workers par l'opérateur (le
booléen n'est pas un verrou OS). Une tâche acceptée reprend par poll après redémarrage.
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
cancel sont des fixtures déterministes. download_failure est réservé au futur
pipeline de téléchargement (aucune simulation de téléchargement effective ici).
Le résultat succeeded désigne un état simulé, PAS un fichier vidéo disponible.
Les états de finance et de média seront séparés à leur intégration ; pas de deuxième
comptabilité. Aucune réservation réelle, aucune lecture de média ni FFprobe.
Pas de webhooks, ni worker de fond, ni progression fictive, ni interface publique.

## Tests et limites
python -m unittest discover -s tests -p test_multimedia.py -v
Le workflow Tests existant découvre le module (push main seulement, PR toutes branches).
Recette Chromium existante : non-régression de V2 uniquement, aucun écran cloud.
À compléter : verrou interprocessus/maintenance commun, sauvegarde globale,
gestion des données sensibles (prompts), droits de référence, quotas de stockage,
erreurs normalisées plus complètes, résultat média et scénario de téléchargement,
contrat financier réel et autorisation propriétaire. Ne pas utiliser en production.
Phase C : adaptateur Runway testé par transport simulé et jamais activé par défaut.
