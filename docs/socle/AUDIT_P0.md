# Audit de clôture P0 — 30/11/2026
Base : fa5af3a (V2). Branche consolidation-socle-v3, PR #3 brouillon vers V2. Aucun merge.
## Critères et preuves
| Risque | Preuves disponibles | Décision |
|---|---|---|
| R01 restauration | Verrous coopératifs DB, serveur, worker ; journal de reprise ; WAL non supprimé ; tests interruption et rollback | Provisoire : CI finale et test réel d'arrêt de processus sur copie nécessaires |
| R02 confidentialité | Métadonnées d'outils, erreurs LLM classifiées, sorties GPU minimisées, logs commerce/approbations réduits ; tests négatifs | Provisoire : historique inchangé, autres textes libres et résultats métier sensibles ; audit de données réel non autorisé |
| R06 sauvegarde | Publication récupérable ; v3 médias, vidéos, file/outputs ; inventaires SHA-256 et data_version | Provisoire : CI finale, volume et temps de capture non mesurés ; pas de snapshot atomique inter-fichiers |
## CI
672ebdc et 457932c : sept jobs verts. 10418b0 : six succès et un annulé. bda64d6 : régression constatée dans le test de notification (catégorie Accès refusé), correction fixe et test complémentaire. Résultat dernière tête à vérifier.
## Limites / décision de sortie
Ne pas déclarer P0 clos ni autoriser une fusion : CI Windows/Linux et Chromium sur dernière tête, test d'arrêt brutal sur copie, vérification manuelle de restauration, classification des autres logs libres. Coupure électrique non certifiée ; synchronisation durable des répertoires non démontrée. Les anciennes versions et accès non coopératifs doivent être arrêtés. Le contrôle de cohérence est optimiste, pas un snapshot global ; sauvegarde refusée pendant worker local actif ou file running non résolue. Les archives contiennent des données métier privées : stockage chiffré et accès restreint requis, pas de publication. Modèles et environnement GPU exclus ; chemins absolus média et restauration sur autre machine à traiter. Jobs queued restaurés sans lancement automatique ; vérifier avant prochaine génération.
Après CI et preuve complémentaire : bilan P0 puis P1 concurrence, budgets, migrations. Pas de note de maturité relevée sans validation.
