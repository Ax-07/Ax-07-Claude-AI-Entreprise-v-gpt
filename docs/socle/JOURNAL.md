# Journal de consolidation
## 2026-11-30 — Référentiel
V2 fa5af3acaec2b3f052a983c94bb463eaa9db0a3b, main 6feec258e2876d1e3eabeebb580834450e015350, ComfyUI 671a4a72f63cc19b89fcf8728d131a83a981c96b ; revérifiés avant création de la branche dédiée.
PR existantes #1 V2 vers main, #2 ComfyUI vers V2 : non fusionnées au diagnostic. CI de référence 46285646408 : 7 jobs réussis. Plan approuvé par le propriétaire. Aucun test payant, aucune modification des autres branches.
Notes provisoires : revue statique ciblée ; couverture, CVE, performance et validation matérielle non mesurées.

## Lot P0 — confidentialité, première correction
Minimisation des événements d'outils (runner et chat), suppression de la copie du message propriétaire dans events, filtrage avant troncature dans DB.log, réponse HTTP 500 générique. Catégories historiques d'audit conservées. Tests test_log_privacy.py ajoutés ; résultats CI à vérifier. Aucun effacement des journaux existants.
