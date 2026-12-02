# Orientation opérationnelle — décision de direction du 02/12/2026

Référence de départ : `1b08d2f0bc02d90730f2ac45d8acc493b3cee100`, PR #9 brouillon, branche integration-command-hq-v3. Le cahier directeur 08 V1.0, les maquettes, les six espaces Command HQ et les validations fonctionnelles PDG/Conseil sont conservés sans présumer leur implémentation. La direction suspend la refonte graphique, les éditions sectorielles, les nouveaux bâtiments et l'expansion de périmètre. Seules corrections ergonomiques nécessaires au fonctionnement ; pas de nouveau moteur ni chantier indépendant.

## Preuves de départ

CI [46866220136](https://github.com/Ax-07/Ax-07-Claude-AI-Entreprise-v-gpt/actions/runs/46866220136) : 9/9 jobs success, neuf journaux consultés, 4410 unittest (550 socle par environnement, FFmpeg/FFprobe, Chromium B2–B8, G4, P4 35+39 et Setup standard). Sept artefacts disponibles avec empreintes GitHub ; **pas de recalcul indépendant des sept ZIP dans ce relevé**. 08.00 et 08.01 restent clôturées dans leurs périmètres documentés ; 08.02 graphique suspendue, 08.03–08.09 à reprioriser selon les besoins opérationnels. Aucun nouveau résultat utilisateur. La comparaison de 3f3c23a à 1b08d2f0 montre 19 fichiers modifiés (documentation, CI, verrou et outillage), aucun ai_studio/ ou tests/. Les six branches métier restent divergentes (comparaisons GitHub plafonnées à 300 fichiers : pas d'équivalence intégrale déduite). Voir RECONCILIATION_08_01.tsv pour la revue précédente.

## Bilan initial A–K (code et preuves ciblées, non exhaustif)

| Domaine | État prouvé / limite |
|---|---|
| A Installation | Lanceur fictif Windows et Linux qualifié en CI, Python 3.11 recommandé ; pas d'installation réelle nouvelle sur le PC. |
| B Configuration | config.py, config.example.json, .env.example, provider_registry.py : configuration native disponible ; modèle, prix, clé et autorisations réels non vérifiés. load_config a des effets sur dossiers/barrières ; ne pas l'utiliser comme diagnostic. |
| C Agents | ROLES, llm.py, runner/chat : adaptateurs Anthropic/OpenAI et BudgetGuard présents. Aucun agent lancé dans le profil fictif ; appel réel non qualifié ici. |
| D Direction | Cockpit et routes historiques accessibles en recette ; hiérarchie et décisions présentes dans les sources, collaboration réelle non requalifiée ; six salles cibles non présumées implémentées. |
| E Missions | CLI et missions historiques, validations ; parcours complet réel agent→livrable à établir, pas de worker dans la recette. |
| F Multimédia | FFmpeg/FFprobe et export ordinaire de fixture en CI ; server.py refuse studio-edit hors démo, Creative réel/rendu réservé restent fermés. |
| G Distribution | P4 développement, sessions natives et packaging qualifiés en recette ; publication externe non autorisée, adoption dernière tête non intégrale. |
| H Automation | Port natif adopté ; simulation/recettes, worker/scheduler réel et contrat permanent à vérifier. |
| I Marketing/CRM | server.py /api/business/demo nécessite un store temporaire, nettoyé à server_close ; CRM natif projeté sur fixtures, G4 ; non persistant en usage réel, migration R09/P2 à concevoir sur copie seulement. |
| J Administration/finance/juridique | Budgets, registre et assistance historique ; aucun logiciel comptable certifié ni validation professionnelle ; facturation, paiement, conformité et licences non qualifiés en production. |
| K Sécurité | P0/R05/R07/R09/P2, sessions, CSP, délais, confinement et contrôles natifs conservés ; incident réel, sauvegarde/reprise et protections des parcours opérationnels à requalifier. |

## Première intervention

Défaut de préparation : aucun prévol documenté pour distinguer configuration présente et capacité réelle ; résolution provider inconnue peut se rabattre sur auto, compute_cost utilise un tarif de repli pour un modèle inconnu. Ne pas modifier le moteur, le calcul historique ni la résolution P2 sans revue du contrat. Ajout de `python -m outils.prevol_local` : diagnostic local sans DB, client fournisseur, réseau, création de profil ou impression de valeurs privées ; avec `--profil CHEMIN` explicite, lecture de config.json et du .env via le chargeur natif, environnement restauré ; refus diagnostique si fournisseur non reconnu, clé absente, modèle sans tarif local, budget invalide. Les checks de dépendances détectent présence, non provenance/exécution. Les résultats ne sont pas un feu vert d'exploitation. Deux tests ciblés, matrice 552 socle et 4422 exécutions attendues, qualification nouvelle CI nécessaire. README, état et suivi synchronisés. Aucun appel IA, dépense ou activation. Aucun secret saisi sur GitHub.

## Feuille de route et portes

1. Bloquants : prévol ; inventaire réel des commandes et effets de run/serveur ; profil de travail neuf et persistant, sans démarrage automatique, accès local, paramètres, secrets privés et contrôle des budgets. Qualification hors réseau ; aucun basculement de profil existant.
2. Essentiel : parcours PDG/agent, directive, mission, exécution bornée et vrai livrable local ; appel modèle réel uniquement après choix fournisseur/modèle, contrôle tarif/limite, accord explicite de coût et de périmètre. Vérifier la réouverture et l'état après redémarrage.
3. Raccordements : Business persistant natif avec contrat R09/P2 et sauvegarde sur données de test ; Studio ordinaire et Automation en contrôles natifs ; Distribution/Marketing et Creative sans ouverture implicite d'effet, droits ou rendu. Vérifier incidents, révocations et reprise. Ne pas contourner les veto.
4. Validation Windows : conserver la recette épinglée 3f3c23a jusqu'à qualification du nouveau candidat ; [RECETTE_LOCALE.md](RECETTE_LOCALE.md), [PARCOURS_MANUEL_WINDOWS.md](PARCOURS_MANUEL_WINDOWS.md). Les 65 contrôles ne sont pas tous validés. Séparer preuves CI et déclaration propriétaire.
5. Qualification distribution/Setup final uniquement après validation manuelle suffisante ; pas de fusion main, commercialisation ou phase J sans accord.
6. Évolutions reportées : design, salles non indispensables, éditions spécialisées, marketplace.

### Dix parcours, critères de fermeture

| Parcours | Critère opérationnel | Situation initiale |
|---|---|---|
| 1 Première utilisation | Installation, profil, fournisseur configuré, première réponse réelle autorisée | démarrage fictif CI ; fournisseur non testé |
| 2 Organisation | Créer/affecter agents, transmettre directive et la retrouver | rôles présents ; parcours réel non qualifié |
| 3 Mission | Délégation, exécution, livrable et examen | moteur historique ; aucun worker démo |
| 4 Production | Fichier réel local, aperçu, export, provenance | export FFmpeg fixture ; montage général démo |
| 5 Marketing/distribution | Campagne, ressources, dossier et validation avant effet | G4 fictif ; publication interdite |
| 6 Automation | Workflow, simulation bornée, refus, historique | simulation qualifiée ; activation interdite |
| 7 Commerce | Prospect, proposition exploitable, suivi persistant | store temporaire, documents fictifs |
| 8 Quotidien | Arrêt/redémarrage et données/configurations conservées | non qualifié ; CRM perdu à l'arrêt |
| 9 Incident | Erreur contrôlée, journal expurgé, état cohérent | recettes ciblées ; parcours global à faire |
| 10 Autorisations | Refus budget, accès interdit, action sensible sans validation | tests natifs présents ; parcours global à faire |

Les portes B/C de consolidation restent ouvertes/non engagées selon le registre historique ; les restrictions P0/R05/R07/R09/P2 et toutes les autorisations antérieures prévalent. Aucun passage en exploitation, aucune commercialisation. La priorité n'est plus un volume de tests mais un résultat utilisateur vérifiable.

## Décision de recentrage MVP (02/12/2026)
Le propriétaire précise l'ordre socle → Studio multimédia → gestion commerciale → validation et réévaluation des autres modules. ComfyUI hors MVP, API vidéo en ligne à choisir ultérieurement. Installateur Windows strictement dernier, travaux spécifiques suspendus ; maintenir P4 historique. Voir [MVP_SOCLE.md](MVP_SOCLE.md), qui prévaut sur l'ordre précédent. Aucune fusion dans main sans autorisation distincte.
