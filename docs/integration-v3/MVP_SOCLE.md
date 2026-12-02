# Direction — périmètre et ordre de livraison MVP (02/12/2026)

Décision propriétaire : socle d'abord, Studio multimédia ensuite, gestion commerciale ensuite ; réévaluation des autres modules seulement après usage. Vidéo ComfyUI n'est plus d'actualité : aucun développement supplémentaire ni prérequis MVP, conserver branche et code historiques ; une API vidéo en ligne sera sélectionnée ultérieurement, sans bloquer le Studio. Automation et Distribution : conserver les mécanismes natifs et les régressions existantes, ne pas poursuivre leurs extensions non nécessaires. Refonte/design et éditions sectorielles suspendus. **Installateur Windows : ultime étape, après finalisation et validation complète de l'application, y compris design lorsque repris.** Aucun développement supplémentaire de packaging ; conserver les recettes P4 et leurs protections, sans les confondre avec l'installateur final.

## Socle : périmètre de la prochaine livraison

- Configuration de l'entreprise, fournisseurs et modèles, clés privées, budgets.
- Agents, direction, conversations persistantes, missions, délégation, livrables et validation.
- Démarrage/arrêt fiables, erreurs, données, permissions, sauvegardes et récupération natives.
- Préparation de la mise à jour VS Code existante : .env, config.json et data/ ignorés par Git dans la branche candidate ; vérifier aussi les fichiers suivis et les exclusions de la copie propriétaire avant toute mise à jour. Pas de copie automatique, migration réelle ou écrasement du profil. Préserver P0/R05/R07/R09/P2 et sidecars.
- Une fois le socle qualifié et le parcours propriétaire validé, préparer une intégration stable dans main sans fusionner les branches métier individuellement. La PR #9 cible refonte-ux-ui-v2 ; étudier l'ascendance et les conflits avec main, proposer une référence vérifiée. Aucune fusion sans autorisation explicite ; ne pas assimiler la présence de code inachevé à un module MVP validé.
- Aucun nouvel appel réel, achat, publication, activation, envoi ni commercialisation sans autorisation distincte.

## Audit de démarrage et correction candidate

Tête préimage 6ab2be09f1c0c542f44a7d3e8197c5083cf9a919 : PR #9 brouillon ; au relevé, aucun workflow associé à ce SHA n'est recensé, dernière CI visible 46866220136 sur 1b08d2f0 (4410, neuf jobs, sept archives recensées, sans nouvelle vérification indépendante). Ne pas déclarer le prévol qualifié.

Défaut démontré en lecture : ai_studio/__main__.py _start_dashboard avale OSError puis retourne ; cmd_run --tableau continue et cmd_serveur annonce un serveur tournant même si le bind échoue. Le port 0 est enregistré littéralement au lieu du port réellement choisi ; le serveur n'est pas explicitement fermé par ces commandes. Correction du lanceur natif : échec remonté avant création du moteur, port réel, fermeture de la connexion SQLite de diagnostic d'adresse, arrêt/révocation par shutdown + server_close y compris échec d'initialisation et arrêt CLI. Pas de modification des sessions natives, du serveur, de l'orchestrateur, des permissions ou des budgets. Trois tests ciblés sur sockets et profils neufs : port occupé, port dynamique et réouverture, échec bootstrap. Deux tests prévol conservés ; 555 socle x6, 4440 exécutions globales attendues. Aucune exécution complète prétendue.

**Important : run --once n'est pas une mission isolée.** cmd_run appelle recover et Studio.cycle ; _cycle_locked lance backup.daily, commerce.sync_all (Stripe/IMAP), rapprochement approvals, suivi prospects/aftercare, rapports/audit, puis _cycle planifie les revues et sélectionne plusieurs tâches. run_forever lance en plus mail_watch. Le serveur historique expose aussi des routes pouvant contacter les fournisseurs. Ne pas lancer ces commandes avec le .env réel pour un premier essai limité. Le prochain lot doit qualifier un chemin d'exécution explicitement borné en réutilisant le moteur, le claim, BudgetGuard/R05 et les autorisations natifs, sans créer de moteur parallèle ni activer les autres services. Pas de contournement de P0/P2.

## Portes de livraison

1. Socle : CI exacte, absence de régression, démarrage/arrêt, configuration et secret, parcours agent-mission-livrable et persistance ; essai réel limité et coût approuvé distinctement ; procédure Windows et validation propriétaire.
2. Studio : adoption du montage et exports natifs hors démo avec provenance/droits, édition et médias ; API vidéo ultérieure, pas de ComfyUI obligatoire.
3. Gestion commerciale : store persistant natif, R09/P2, CRM/Marketing essentiels et documents utiles ; paiements et effets externes verrouillés.
4. Validation du MVP et réévaluation des autres modules ; design ultérieur ; qualification finale ; installateur Windows strictement en dernier.

Référence PC de recette actuelle 3f3c23a inchangée. Aucun profil réel touché. Ce document précise et prévaut sur l'ordre des priorités précédent, sans effacer les preuves ni les portes ouvertes.
