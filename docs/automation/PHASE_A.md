# Phase A — audit et conception approuvés
Date : 2026-11-30. Dépôt de travail Ax-07/Ax-07-Claude-AI-Entreprise-v-gpt exclusivement.
Base imposée et revérifiée : fa5af3acaec2b3f052a983c94bb463eaa9db0a3b (V2), run 46285646408 : 7/7 jobs réussis (Windows/Linux Python 3.10, 3.11, 3.13, Chromium). Branche indépendante integration-automation-builder ; PR brouillon vers V2. Aucun merge, force push, appel payant ni modification des autres branches.

## État observé avant création
| Branche | Diagnostic | Revérification |
|---|---|---|
| main | 6feec25 | 6feec25 |
| refonte-ux-ui-v2 | fa5af3a | fa5af3a |
| integration-video-comfyui | 671a4a7 | 671a4a7 |
| consolidation-socle-v3 | f59b278 | 0308bbd |
| integration-studio-arrangement | 1010928 | e8e78c3 |
| integration-video-cloud | 98373ec | f90e566 |

PR #1 V2 -> main, #2 ComfyUI, #3 socle, #4 studio, #5 cloud -> V2 : ouvertes et brouillon au diagnostic. Comparaison à V2 au diagnostic : socle +18/0, ComfyUI +4/0, Studio +15/-1 (ancêtre 4c1aae3), cloud +1/0. CI socle f59b278 run 46424247433 et studio 1010928 runs 46425005729/46425015856 : 7/7 chacun ; cloud 98373ec run 46425604524 : 4/7 au relevé, 3 Windows en cours. Ces résultats ne certifient pas les nouvelles têtes. Aucun merge parallèle.
Les branches principales signalaient protected=false et la lecture des rulesets retournait []. Ne pas modifier les protections ici.

## Audit statique ciblé du code V2
- agents.py : Role, ROLES (14 agents, 4 divisions), outils communs et spécifiques, modèle default/strong, recherche web, max_steps et budget par tâche. Les consignes agent_rules ne sont pas des permissions.
- chat.py : PDG en chat synchrone, propose objectifs/missions et délègue. missions.py : suivi, chef de projet, résultat partiel et décision propriétaire.
- orchestrator.py Studio : sauvegarde, commerce, réconciliation, relances, revues, contrôle financier, notifications ; _cycle sélectionne les tâches prioritaires et appelle runner.run_task. runner construit le contexte et boucle réflexion/outils/résultat avec limites et BudgetGuard.
- tools/__init__.py : REGISTRY, ToolContext, allowed_tools, run_tool, alias, marqueur sensitive, données externes tainted. Ne jamais appeler Tool.func directement depuis un workflow.
- db.py : SQLite objectives/tasks/memory/costs/budget_reservations/approvals/events/kv/activities ; mémoire partagée et individuelle, confiance propriétaire/agent/external. next_tasks puis set_task sur V2 ne constituent pas une acquisition atomique.
- llm.py : clients Anthropic/OpenAI, BudgetGuard, réserve avant appel ; TTL historique et erreurs de transport ne garantissent pas la réconciliation. approvals.py : décisions et exécution externe, état incertain, réconciliation spécifique. sensitive seul ne garantit pas une autorisation structurelle.
- Automatisations codées : revues objectifs, sécurité/finance quotidiennes, vidéo programmée, relance J+7, suivi après livraison, rapport mensuel, audit RH hebdomadaire, sauvegarde quotidienne, surveillance mail, notifications et réconciliation.
- server.py et frontend HTML/JS : API propriétaire et ville interactive. Réutiliser auth, contrôles d'origine et sessions ; éviter modifications partagées avant raccordement.
Le moteur existant gère tâches et délégation, pas un DAG typé avec versions immuables, dépendances déterministes et reprise par étape. Automation coordonne ces services ; aucun deuxième moteur d'agents, de mémoire, de médias ou de comptabilité.

## Architecture / décisions
Bibliothèque Python native ai_studio/automation, stockage SQLite isolé de développement sous chemin de confiance, modèle JSON strict, registre fermé, validation, versionnement et ports provisoires. UI future HTML/JS/SVG, bâtiment Automation Center : bibliothèque à gauche, graphe central, inspecteur à droite, barre de sauvegarde/test, historique et résultats en bas. Onglets exécutions, planificateur, agents, équipes, connecteurs, budgets. Thème sombre néon ; paramètres avancés repliables.
Niveaux 1 manuel, 2 assistant, 3 semi-autonome (cible), 4 autonomie encadrée. Intersection des politiques entreprise/activité/équipe/agent/workflow/action, refus par défaut ; aucune règle locale ne peut élever les droits. Les actions critiques exigent toujours la validation. En B les niveaux sont uniquement des demandes déclaratives ; aucun moteur ni activation.
Limites proposées : 50 blocs, 100 étapes, une exécution et une étape simultanées, 900 s de temps actif, zéro retry, pas de cycle ni sous-workflow récursif, budget de simulation zéro. Échéance de validation distincte. Planification future sans rattrapage automatique par défaut.
Risques : double acquisition, budget concurrent, réponse perdue, validation rejouée, injection de prompt, import non fiable, boucle/délégation, fuite de données, SSRF, fichiers, XSS/CSRF, isolement multi-entreprises. Validation structurelle n'est pas autorisation. Voir CONTRATS.md.

## Inspiration / licences (étude préliminaire, aucune copie)
n8n : graphe et connecteurs, Sustainable Use License restrictions commerciales ; Make/Zapier/Power Automate : services propriétaires, scénarios, déclencheurs et gouvernance. Node-RED : événements (Apache-2.0) ; LangGraph : état (MIT) ; Flowise : graphe IA (Apache-2.0 pour le dépôt principal historique) ; Dify : Apache-2.0 modifiée avec conditions ; CrewAI : équipes (MIT). Références à revérifier sur les versions exactes avant réutilisation : https://docs.n8n.io/sustainable-use-license/ ; https://github.com/node-red/node-red ; https://github.com/langchain-ai/langgraph ; https://github.com/FlowiseAI/Flowise ; https://github.com/langgenius/dify ; https://github.com/crewAIInc/crewAI.
Aucune dépendance d'exécution nouvelle en B, bibliothèque standard Python et SQLite. Playwright existant pour future UI. React Flow/Cytoscape.js (MIT) options ultérieures non retenues. Pas de LICENSE/COPYING/NOTICE à la racine V2 lors du relevé : clarifier droits de redistribution, versions et dépendances avant commercialisation. Pas de certification juridique.

## Limites de l'audit
Inspection statique ciblée, pas de revue exhaustive, pas de test matériel, audit CVE, mesure de performance ni validation réelle fournisseur. CI de référence vérifiée job par job, pas tous les logs. Base stable pour développement hors ligne, pas pour opérations sensibles. Les contrats des chantiers sont des instantanés, pas des garanties de compatibilité future.
