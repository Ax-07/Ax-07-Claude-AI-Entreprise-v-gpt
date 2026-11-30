# Inventaire initial
Socle : config, auth, db, runner, orchestrator, agents, approvals, llm, net, security, backup, audit, notify.
Métiers : commerce, prospects, offers, missions, legal, quality, reports, seo, vidéo, tts, medias, captures, youtube.
Frontend : outils/tableau/index_source.html (source), ai_studio/web/index.html (généré), carte SVG/JSON.
Expérimental : local_ai/local_ai_worker ; ComfyUI hors branche de consolidation.

## P2 — contrat initial
Socle : `provider_registry`, `module_contracts`, versionnement `config_version`. Module fictif `modules.demo` : manifeste demo_readonly v1, lecture list_tasks/budget_status avec ToolContext réel, sans base ni fournisseur propre. Aucun module métier existant déplacé ou importé dynamiquement. Intégration progressive des branches métier à coordonner.

Extension P2 : module demo_write v2, non chargé automatiquement ; module_finance réservé à l'hôte, aucune méthode financière dans la façade agent. Revue en lecture seule : Automation 9debb13 (TaskPort/ApprovalPort/BudgetPort provisoires, simulation), CRM 9643a0a (R03/R05/R07/R09 et références Studio/Cloud), Cloud 6e2614b (FinanceAdapter et clé creative:r05, non-réutilisation globale à coordonner, aucun remplacement de ce namespace), Studio c985093 (base dédiée, CAS, session propriétaire, sauvegardes à coordonner). Aucune validation croisée d'exécution ni fusion. Distribution et ComfyUI restent à examiner.

Complément lecture seule : distribution 9dba46a (AUDIT_RUNTIME, runtime et droits de redistribution, recette client séparée), ComfyUI 671a4a7 (comfy_video, HTTP loopback strict, modèles/ports autorisés, pas de workflow/URL arbitraire). Aucun raccordement de ces branches, aucun changement de leurs fichiers. Pas de certification de compatibilité interbranches par exécution.

Lecture seule des têtes : Studio 95d118b (SQLite dédié, CAS, média), Cloud ffe1f1c (backup_bridge/finance_owner, namespace creative:r05, protocole distinct), Automation 14aa251 (ports provisoires, automation.db), CRM 3ec9379 (CRM et restore_guard), distribution e621860 (lanceur consultation seule), ComfyUI 671a4a7 (loopback strict). Pas de recette interbranches, ni fusion. La sauvegarde globale refuse désormais explicitement les stores dédiés non couverts : le bridge Cloud doit être coordonné avant adoption du nouveau contrat, aucun contournement implicite. Reste à traiter les références réelles, registres absents/rollback complet, port d'autorisation réelle et sauvegarde multi-store avec preuves.

Lecture seule des têtes : Automation 14aa251 (ports provisoires, automation.db), CRM 3ec9379 (restore_guard), Cloud ffe1f1c (backup_bridge appelle _make_backup avec proxy, doit être adapté à la barrière et au témoin ; aucun transport), Studio 51df2fe (CAS et archives dédiées), distribution 8c59d5e (consultation), ComfyUI 671a4a7 (loopback). Aucune recette croisée des vrais stores ; recette multibase indépendante seulement. P2 ouvert, P3 non engagé. Validation de nouvelle CI requise.
