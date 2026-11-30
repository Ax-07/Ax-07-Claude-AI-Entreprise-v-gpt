# Journal de consolidation
## 2026-11-30 — Référentiel
V2 fa5af3acaec2b3f052a983c94bb463eaa9db0a3b, main 6feec258e2876d1e3eabeebb580834450e015350, ComfyUI 671a4a72f63cc19b89fcf8728d131a83a981c96b ; revérifiés avant création de la branche dédiée.
PR existantes #1 V2 vers main, #2 ComfyUI vers V2 : non fusionnées au diagnostic. CI de référence 46285646408 : 7 jobs réussis. Plan approuvé par le propriétaire. Aucun test payant, aucune modification des autres branches.
Notes provisoires : revue statique ciblée ; couverture, CVE, performance et validation matérielle non mesurées.

## Lot P0 — confidentialité, première correction
Minimisation des événements d'outils (runner et chat), suppression de la copie du message propriétaire dans events, filtrage avant troncature dans DB.log, réponse HTTP 500 générique. Catégories historiques d'audit conservées. Tests test_log_privacy.py ajoutés ; résultats CI à vérifier. Aucun effacement des journaux existants.

## Lot P0 — sauvegardes et restauration, première correction
CI PR #3, run 46403842032, tête 672ebdc : Linux 3.10/3.11/3.13 et Chromium réussis ; Windows en cours lors du contrôle initial. Aucun échec observé. Le nouveau push peut annuler les jobs restants (concurrency du workflow) ; validation sur la nouvelle tête obligatoire.
Remplacement local/externe : renommage de l'ancienne copie avant publication de la nouvelle, retour arrière sur exception, récupération d'une copie précédente vérifiée si cible absente. Verrou interprocessus des opérations de sauvegarde/restauration, refus des noms de chemin. Restauration : refus des sidecars SQLite y compris avec --forcer, copie préparée avant remplacement, archive datée unique. Six tests de régression ajoutés. Pas de restauration réelle. Réseau du conteneur indisponible pour git clone ; tests CI à vérifier.
Limites : verrou non partagé par le moteur/serveur/CLI ordinaires ; restauration multi-dossiers toujours non transactionnelle ; crash après publication pouvant laisser deux copies à examiner ; fsync et cohérence fichiers/SQLite, périmètre médias à traiter. R01/R06 restent ouverts.

Contrôle local isolé (SQLite, base temporaire) : une ouverture mode=ro d'une base WAL fermée recrée WAL/SHM. Correction : sonde immutable seulement après contrôle des sidecars, verrou stocké à côté du répertoire pour préserver le contrat de liste des sauvegardes. Septième test ajouté ; validation complète CI requise.

## Lot P0 — barrière de maintenance et reprise
Contrôle initial CI 46404871586 : Chromium et Linux 3.13 réussis, autres jobs en cours ; aucun échec observé. Barrière coopérative partagée par les connexions DB et le serveur, exclusive pour la restauration et récupération. Windows : emplacements de verrou indépendants ; Linux : flock. Restauration préparée en archive unique, journal persistant avant échange, retour arrière sur exception et commande recuperer-restauration après arrêt brutal simulé. Quatre tests ajoutés. Aucun appel payant ni restauration réelle. CI à vérifier. Limites : accès SQLite directs hors DB, anciens binaires et workers médias non coopératifs ; durabilité après coupure électrique non démontrée, opérations sur même volume requises. Ne pas supprimer le journal ou les archives manuellement.

Contrôle définitif de la CI 46404871586 (457932c) : 7/7 jobs réussis, Windows/Linux Python 3.10/3.11/3.13 et Chromium. CI 46405785663 (280aee9) : Chromium réussi, autres jobs en cours lors du contrôle. Deux tests complémentaires ajoutés : contention via sous-processus réel et reprise d'un rollback interrompu. La nouvelle tête doit passer la CI complète. Le journal fsync le fichier avant publication, mais la synchronisation durable des répertoires et les pannes électriques restent hors validation. La récupération suppose une archive intacte ; en cas d'ambiguïté, arrêt sans écrasement.
