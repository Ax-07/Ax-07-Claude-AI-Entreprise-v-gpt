# Inventaire initial
Socle : config, auth, db, runner, orchestrator, agents, approvals, llm, net, security, backup, audit, notify.
Métiers : commerce, prospects, offers, missions, legal, quality, reports, seo, vidéo, tts, medias, captures, youtube.
Frontend : outils/tableau/index_source.html (source), ai_studio/web/index.html (généré), carte SVG/JSON.
Expérimental : local_ai/local_ai_worker ; ComfyUI hors branche de consolidation.

## P2 — contrat initial
Socle : `provider_registry`, `module_contracts`, versionnement `config_version`. Module fictif `modules.demo` : manifeste demo_readonly v1, lecture list_tasks/budget_status avec ToolContext réel, sans base ni fournisseur propre. Aucun module métier existant déplacé ou importé dynamiquement. Intégration progressive des branches métier à coordonner.
