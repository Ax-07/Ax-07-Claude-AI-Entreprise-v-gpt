# Contrats communs (état initial)
Conserver les routes /api existantes, les états de tâches et validations, le registre REGISTRY/ToolContext et le format de configuration.
Cibles à spécifier avant implémentation : acquisition atomique, autorisation d'action sensible, réservation/réconciliation financière, adaptateur fournisseur, manifeste de module, migration versionnée.
Toute rupture de contrat doit être signalée aux branches métiers ; pas de migration irréversible sans accord.

## Contrat P1 — tâches (R03)
La lecture next_tasks est une proposition, non une réservation. DB.claim_task(id, expected_attempts) acquiert atomiquement une tâche pending, incrémente attempts, renvoie la ligne fraîche après commit au seul gagnant, sinon None. run_task conserve ses statuts existants et peut renvoyer skipped (aucun appel IA, aucun effet métier, ne pas compter en ran). Un cycle concurrent est ignoré avec busy=true. Récupération exclusive : running orphelin -> blocked avec instruction de vérification, puis relance explicite par le propriétaire ; pas de rejeu automatique après arrêt brutal. Les erreurs API/budgets déjà gérées conservent leur sémantique existante. Le contrat ne garantit pas l'idempotence externe ni la coordination avec d'anciens binaires. Fichiers de verrou persistants à ne pas supprimer en exploitation. Aucun changement de schéma.
