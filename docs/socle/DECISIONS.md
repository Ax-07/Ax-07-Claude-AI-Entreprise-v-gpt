# Registre des décisions
- ADR-001 (approuvé, 30/11/2026) : base V2 fa5af3acaec2b3f052a983c94bb463eaa9db0a3b, branche consolidation-socle-v3 ; aucun merge ComfyUI automatique.
- ADR-002 (direction approuvée) : Python/SQLite conservés, modularisation progressive, interface Command HQ préservée.
- ADR-003 (direction approuvée) : OpenAI prioritaire pour nouvelles installations, ElevenLabs voix privilégiée ; préserver configurations existantes.
- ADR-004 (direction approuvée) : IA locale optionnelle ; semi-autonomie cible avec validation humaine obligatoire. Implémentation détaillée à documenter et changements majeurs à autoriser.

- ADR-005 (P1, implémenté à valider) : CAS transactionnel SQLite sur état/tentative, barrière de cycle et d'exécution, récupération conservatrice des tâches interrompues. Pas de nouveau schéma ni de lease temporel ; priorité à l'absence de double exécution automatique, vérification humaine avant reprise d'une tâche interrompue.

- ADR-006 (P1 R04, à valider) : unifier les quatre soldes dans la transaction de réservation, micro-USD pour les comparaisons, plafonds de mission appliqués aux objectifs/commandes même sans PM ; garder les overrides de rôle et la désactivation explicite mission=0. R05 séparé pour la réconciliation des écarts et expirations.
