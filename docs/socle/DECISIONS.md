# Registre des décisions
- ADR-001 (approuvé, 30/11/2026) : base V2 fa5af3acaec2b3f052a983c94bb463eaa9db0a3b, branche consolidation-socle-v3 ; aucun merge ComfyUI automatique.
- ADR-002 (direction approuvée) : Python/SQLite conservés, modularisation progressive, interface Command HQ préservée.
- ADR-003 (direction approuvée) : OpenAI prioritaire pour nouvelles installations, ElevenLabs voix privilégiée ; préserver configurations existantes.
- ADR-004 (direction approuvée) : IA locale optionnelle ; semi-autonomie cible avec validation humaine obligatoire. Implémentation détaillée à documenter et changements majeurs à autoriser.

- ADR-005 (P1, implémenté à valider) : CAS transactionnel SQLite sur état/tentative, barrière de cycle et d'exécution, récupération conservatrice des tâches interrompues. Pas de nouveau schéma ni de lease temporel ; priorité à l'absence de double exécution automatique, vérification humaine avant reprise d'une tâche interrompue.

- ADR-006 (P1 R04, à valider) : unifier les quatre soldes dans la transaction de réservation, micro-USD pour les comparaisons, plafonds de mission appliqués aux objectifs/commandes même sans PM ; garder les overrides de rôle et la désactivation explicite mission=0. R05 séparé pour la réconciliation des écarts et expirations.

- ADR-007 (P1 R05, à valider) : registre additif des dépenses, conservation des réserves jusqu'à décision, transaction de règlement et reçu idempotent, verrou financier et réconciliation explicite ; refuser les replays ambigus plutôt que privilégier la disponibilité. Anciennes lignes non suivies gardent leur TTL pour compatibilité ; vérifier avant migration opérationnelle.

- Complément ADR-007 : supprimer le TTL destructeur, adopter les réservations héritées en incertitude et réserver simultanément le quota de recherches avec le montant. Quantité inconnue bloque les recherches ; réconciliation explicite. Nouvelle table additive, aucune transformation irréversible. Clé par fil de discussion pour opérations non résolues.

- ADR-008 (P1 R07, à valider) : droits contextuels uniquement restrictifs ; politique explicite des propositions sensibles ; autorisation humaine locale liée au contenu et à la clé dans la transition atomique ; exécution et reprise coopératives sérialisées. Colonne additive, anciennes demandes non rejouées sans preuve. Préférer une vérification humaine à une reprise ambiguë.

- Complément ADR-008 : imposer au point de décision/exécution une preuve de relecture du contenu courant lorsqu'elle est requise, rattacher l'avis à la tâche système juridique précise, invalider une modification et les relectures héritées non prouvées. Trois colonnes additives ; relecture indisponible conserve dérogation humaine explicite après le circuit, jamais avant. YouTube toujours relu. Notification et API alignées sans changement d'identité graphique.

- Complément ADR-008 : lier l'avis non seulement au digest du dossier, mais à la transmission intégrale de la représentation exacte par un outil réservé à la tâche, avec progression par essai. Utiliser le storyboard enregistré au rendu et l'HTML en base ; ne plus demander de relire une source de travail modifiable. Invalider les preuves antérieures pour les demandes ouvertes, refuser les avis favorables sur les sources non vérifiables. Preuve textuelle, pas certification juridique ou audiovisuelle ; procédure humaine existante conservée.

- Complément ADR-008 : préserver les résultats juridiques de la compression de l'historique, séparer les lots lecture et verdict, réinitialiser la progression à chaque acquisition plutôt que dépendre exclusivement du compteur d'essais réutilisable. Aucun changement de plafond ni de schéma supplémentaire.

- ADR-009 (P1 R08, à valider) : conserver SQLite et séparer verrous de superviseur et d'enfant ; acquérir transactionnellement avec jeton, démarrer une seule fois, persister le résultat côté enfant ; interrompre plutôt que rejouer une tâche ambiguë et exiger une vérification humaine avant de reprendre les autres. Déduplication des demandes actives et clé optionnelle persistante. Évolutions additives, maintien de la cohérence des sauvegardes. Aucun nouveau fournisseur ni architecture distribuée.

- ADR-010 (R09, validé par CI 46446074713) : registre de migrations et user_version par base, transaction atomique, pas de rejeu historique, réconciliation R05 séparée, archives pré-R09 non migrées avant premier accès compatible.
- ADR-011 (P2 premier lot, à valider) : configuration versionnée en mémoire sans réécriture, catalogue de fournisseurs explicite (priorité auto historique conservée), manifeste et composition locale de modules Python de confiance, services v1 de lecture via run_tool. Aucune découverte dynamique ni route de dispatch générique. Les opérations sensibles et la comptabilité restent aux services historiques ; activation réelle et intégrations métiers coordonnées séparément.

- ADR-012 (P2 v2, à valider) : conserver le manifeste v1 ; v2 ajoute uniquement les outils existants de mémoire, fichiers et proposition de décision avec contexte courant et arguments bornés. Port financier séparé du contexte agent ; namespace module:p2 à consommation unique dans la transaction R05. Le devis et le reçu restent au socle ; pas de transport ni de déduction d'autorisation propriétaire. Intégration future sous autorisation exacte, coordination maintenance/restauration et recettes croisées.

- Suivi ADR-011 : CI du premier lot P2 500f2a41 / 46447954339 : terminée, 7/7 jobs verts ; sept journaux récupérés, six suites de 494 tests chacune (2964 réussis), neuf tests P2, 21 R05, dix migrations R09 et 25 tests des suites approval_authorization/legal_authorization/legal_material par environnement ; Chromium vert. Aucune régression démontrée. Premier lot P2 validé logiciellement ; P0/P1 maintenus clos. Extension v2 publiée après fin de cette CI, 505 tests attendus par suite. P2 reste ouvert jusqu'à validation des extensions et des contrats manquants (autorisation exacte liée au reçu financier, intégration coordonnée des branches métiers et sauvegardes).

- ADR-013 (P2, à valider) : autorisation simulée exacte dans approvals, consommation atomique avec réserve R05, refus du dispatch générique et du rejeu, projection du reçu, barrière P0 et refus de restauration divergente. Pas de garantie de restauration multi-store ou d'autorisation réelle.

- ADR-014 (à valider) : témoin hors archive, scellement précommit conservateur, pas de réconciliation automatique du témoin. Adaptateur de sauvegarde P2 limité à une fixture explicite, journal P0 réutilisé. Interface propriétaire fictive distincte. Aucune activation.

- ADR-015 (à valider) : récupération du seul témoin absent depuis une copie terminale indépendante, sans remplacement ; précontrôles natifs en lecture seule, veto Cloud et preuves CRM préservées. Adaptateurs d'échange dédiés non raccordés.
