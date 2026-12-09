# Migration React — audit de parité et plan de qualification

Date : 09/12/2026. Référence auditée : `f3e81edce813cee7ba84020ae570559311ac50a6` sur `migration/react-frontend`. CI [48192819036](https://github.com/Ax-07/Ax-07-Claude-AI-Entreprise-v-gpt/actions/runs/48192819036) réussie. Aucun changement de l'entrée par défaut ni de la branche main.

## Mise à jour du choix Studio (09/12/2026)

Voir [STUDIO_NATIF_AUDIT.md](STUDIO_NATIF_AUDIT.md). L'extension de la timeline et du moniteur React est suspendue pendant l'étude native MLT/libopenshot/Qt6 ; aucune suppression ni bascule. Les API, droits, catalogue, modèles et publication restent communs ; les autres lots React continuent. L'ordre des lots Studio ci-dessous reste indicatif et sera révisé après le POC.

## Méthode et limites

Audit statique initial : comparaison du NAV et des fonctions du cockpit (`outils/tableau/index_source.html`), de l'aiguillage React (`frontend/src/app/App.tsx`, navigation), des écrans et contrats API React, du journal de migration (`frontend/README.md`), des routes natives (`ai_studio/server.py`), du Studio natif et de la documentation métier. Les 22 entrées de menu dans six groupes ont une route React. Cela ne démontre ni la parité des actions ni leur fonctionnement en navigateur. Aucune recette navigateur, mesure de performance, vérification exhaustive de tous les champs ou CI Python globale réalisée lors de cet audit.

Statuts : **écart** = fonction historique identifiée et absente/partielle ; **à qualifier** = périmètre principal présent, pas de preuve suffisante de parité ; **natif isolé** = maintien volontaire, pas une fonctionnalité à réimplémenter sans audit de sécurité. P0 = bloquant pour bascule si le parcours disparaît ; P1 = parité et ergonomie importantes ; P2 = finition. Un parcours natif peut être conservé après bascule si son accès, sa session, son isolation et son retour sont explicitement qualifiés et approuvés. Ne pas compter les pages comme un pourcentage de fonctionnalités.

## Matrice des 22 destinations

| Route | Couverture React observée | Écarts et recette exigée | Priorité |
|---|---|---|---|
| home | KPI, budgets, priorités, tendances et échéances | File détaillée, accès tâche, chat PDG et liens carte ; comparer états vides/erreurs et compteurs | P0 |
| decisions | Liste, détail, aperçus locaux, refus, approbation versionnée, édition email, dérogation et résolution | Qualifier chaque action historique et états review/processing/uncertain, aperçu exact, double onglet, aucune répétition ; groupement marketing distinct | P0 |
| missions | Dossiers objectif/commande, tâches résumées, décisions, dépenses, journal, vérification et archive | Détail individuel complet, relance de tâche, suppression définitive et sauvegarde préalable (si autorisée) | P0 |
| objectives | Création, pause/reprise et progression | Vérifier les états et actions historiques, liens vers tâches et dossier ; limites budget et saisie | P1 |
| agents | Cartes/tableau, filtre et fiche synthétique | Tâches récentes/filtrées, consignes permanentes, localisation dans la ville | P0 |
| city | Carte SVG, variantes, quartiers et états | Animations et équivalence de navigation agent/pôle, accès au chat, souris/clavier/mobile | P1 |
| prospects | Catalogue réel borné, détail, sources, liens | Comparer plafonds, filtres, statuts et actions de suivi historique ; aucun envoi ajouté | P1 |
| crm | Pagination serveur, création/édition partielle, STOP, tags, archive, projection, entreprises | Rattachement/édition entreprise et champs avancés ; fusion, historique, import/export CSV/Excel, preuves, dossier droits RGPD et rétention ; tests sur profil temporaire | P0 |
| pipeline | Kanban, création/édition, transitions, pertes, rappels | Configuration/ordre des étapes, cohortes, historique, liaison des documents ; souris/clavier et révisions | P1 |
| commercial | Catalogue versionné, offres, devis, factures, acomptes, avoirs, règlements, préparation des envois | Import/duplication, qualité détaillée, historique et PDF versions précédentes ; éditeur tarifaire sans JSON brut, recette PDF et immuabilité | P0 |
| sales | Liste réelle/test, dossiers, échanges, tâches et liens | Détail tâche partagé, plafonds et isolation des modes ; vérifier devises et états de livraison | P1 |
| inbox | Liste/détail en texte brut et filtres | Comparer champs et liens historiques ; pas de rendu de ressources distantes ni de réponse directe inventée | P1 |
| support | Tickets réels, conversation, historique, clôture/réouverture | Démo historique, tâches unitaires ; tester réponses en vol et liens aux décisions sans rappeler un envoi | P1 |
| marketing | Campagnes, rédaction, audience, préparation, annulation et suivi | Validation groupée historique, démo et recettes STOP/audience concurrente ; coût rédaction explicite | P0 |
| studio | Projets, import PC, éditeur, aperçu, effets, texte, export, voix, modèles, H1, publication | Agent Vidéo, import médias natifs, licences, archives, parité montage et Creative (détails ci-dessous) | P0 |
| analyses | Recettes, coûts, budgets, bilan et réconciliation | Module finance isolé à conserver, réserves devises et tests, qualification CSV et états incertains | P0 |
| automation | Graphe, versions CAS, simulation pure | Planificateur, supervision globale, annuaire, templates, connecteurs, échanges, duplication/import/export, assistant/design et précontrôle | P1 |
| files | Livrables, bibliothèque, aperçu texte, téléchargement | Qualifier sandbox, plafonds, retours de navigation ; aperçus protégés via circuit natif | P1 |
| events | Journal paginé par curseurs et filtres | Vérifier filtres, ordre, stabilité du curseur, navigation tâche/mission/décision | P1 |
| integrations | État services, diagnostic voix explicite | Vérifier liens vers réglages natifs, distinguer configuration et accès ; aucun secret dans React | P1 |
| maintenance | État moteur, erreurs, sauvegardes et manifestes | Comparer états ; création/restauration de sauvegarde restent CLI natives ; aucun ajout de commande système | P1 |
| settings | Préférences locales, profil légal, consignes (retrait), moteur en lecture | Vérifier tous champs légaux, liens vers voix et paramètres locaux, préférences après rechargement ; aucun secret | P1 |

## Parcours transversaux hors menu

| ID | Travail | Sources / API | Critère d'acceptation |
|---|---|---|---|
| PAR-01 | Chat PDG global | cockpit `openChat`, `chatHistory`, `loadChat`; GET/POST /api/chat, GET/POST /api/chat/threads | Historique, nouvelle discussion, envoi volontaire, rendu texte sûr, coûts/actions retournés, erreurs sans renvoi ; tests transport fictif et session |
| PAR-02 | Tâches et file partagées | cockpit `openTasks`, `openTask`, `loadQueue`; GET /api/queue, /api/tasks, /api/tasks/<id>, POST /api/tasks/<id>/retry | Filtres, détail natif complet, liens stables depuis agents/missions/ventes/journal, relance conditionnelle conforme au serveur, pas de doublon |
| PAR-03 | Fiche agent complète | `openAgent`, GET /api/agents, /api/agent-rules, /api/tasks | Consignes, outils, tâches, lien ville ; pas de droit implicite |
| PAR-04 | Entrées isolées | `/studio-creative`, `/#creative`, module finance, mode texte sélectionné et distribution | Vérifier entrée authentifiée native, mode/profil, retour, CSP et absence de fuite de jeton ou de données vers React ; ne pas déplacer automatiquement ces frontières |

## Studio — matrice de rattrapage

| ID | Écart | Référence | Recette |
|---|---|---|---|
| VID-01 | Catalogue Agent Vidéo, vidéos/images validées, chaînes, captures | `ai_studio/web/studio/agent.js`, `/api/studio`, `/api/video/captures` | États et aperçu natifs ; import de sources approuvées seulement par API native, refus des médias réservés ; captures sur confirmation |
| VID-02 | Gestion des licences | Studio natif, médiathèque et contrat /api/studio-edit | Déclaration/édition selon contrat natif et révision, titulaire/référence, droits inconnus/restreints, aucun droit implicite |
| VID-03 | Timeline et lecture | `timeline.js`, `editor.js`, `preview.js`, `commands.js` | Comparer raccourcis, aimantation, trim par poignées, pistes et rendu/aperçu ; synchronisation A/V, composition, effets et transitions réellement supportées ; clavier et formats |
| VID-04 | Archives portables projets/modèles | `ai_studio/studio/archive.py`, `templates/portable.py` | Aller-retour sur fixtures, limites et intégrité, chemins sûrs, références et droits ; jamais d'import silencieux |
| VID-05 | H2 et comparaison audiovisuelle | `arrangement` native, panneau React | Comparaison avant/après, validation séparée, digest/CAS, rejet et révision ; H2 reste natif tant que contrat non qualifié |
| VID-06 | Creative protégé / simulation | interfaces et API Creative dédiées | Maintenir l'isolation du propriétaire, du profil, des médias, des jetons et de la simulation ; décider explicitement de la migration interne après audit spécifique |
| VID-07 | Publication et voix déjà intégrées | `PublicationPanel`, `VoicesPage` | Relecture navigateur : statut, révision rendue, droits, décision juridique, visibilité privée par défaut, réponse ambiguë, aucun upload réel ; essai voix fictif |

## Bibliothèques et design system

État constaté dans package.json (versions verrouillées) : React/React DOM 19.3.1, Vite 8.4.0, TypeScript 5.9.3, Tailwind 4.3.5, Base UI 1.9.0, TanStack Query 5.108.6, Zustand 5.0.12, Lucide 1.88.0, pnpm 11.29.0. Ne pas changer les versions sur la seule foi de cet audit. Les sources shadcn locales comprennent Button, Card, Badge, Input, NativeSelect, Sidebar, Skeleton, Table et Textarea. Audit d'utilisation à compléter sur chaque composant.

| Besoin | Décision proposée (à qualifier, non installé) |
|---|---|
| Navigation détaillée | Examiner React Router pour dossiers et navigation arrière ; migration des fragments sans rupture des liens ni nouvelle origine |
| Formulaires | Field/Dialog/AlertDialog/Tabs/Sheet/Tooltip shadcn, puis React Hook Form + validation de schéma si formulaires complexes ; garder validation serveur |
| Tableaux | TanStack Table pour tri/filtres/colonnes ; conserver pagination SQL et limites serveur |
| Graphiques | Recharts à comparer aux SVG existants : CSP, données manquantes, accessibilité et performance |
| Kanban et timeline | dnd-kit à évaluer avec alternative clavier ; ne pas remplacer le moteur temporel métier |
| Automation | React Flow à qualifier sur CSP stricte, ports, cycles et versionnement ; simulation inchangée |
| Notifications | Composants communs et états incertains explicites ; aucun toast « succès » avant réponse autoritaire |

Zustand reste limité aux préférences d'interface (5 clés). TanStack Query conserve le cache serveur éphémère, sans retry mutation. Aucun stockage de secrets, données CRM, autorisations ou état de validation dans localStorage. Ne pas introduire de bibliothèque pour satisfaire une liste : preuve de besoin, licence, accessibilité, compatibilité CSP, tests et lockfile pnpm pour chaque ajout.

## Ordre des prochains lots

1. **PAR-01 à PAR-03 : pilotage complet.** Chat PDG, file/tâches partagées, fiche agent et liens croisés. Tests faux fetch et HTTP local sans modèle réel. Tester le coût potentiel et l'issue incertaine du chat ; réutiliser les règles natives.
2. **CRM/RGPD et commercial.** Rattachements, preuves/droits, import/export, historique et PDFs ; préserver la séparation réel/démo et les autorisations.
3. **Marketing, pipeline et Automation.** Validation groupée, configuration, analytique, simulation et écrans avancés ; aucune activation réelle d'automation.
4. **Studio avancé et zones isolées.** VID-01/02 puis 03/04/05, audit Creative distinct ; terminer les recettes voix et publication.
5. **Socle UX transversal.** Introduire les composants/bibliothèques qualifiés au fil des lots ; harmoniser formulaires, dialogues, navigation, responsive, clavier, focus, états vide/erreur/chargement, densité, notifications.
6. **Qualification et distribution.** Recette complète, CI Python globale, CSP, sécurité, build distribué, liens profonds et retour, démarrage sans Node en production, sauvegarde/rollback documentés.

## Porte de sortie avant bascule

- Chaque écart P0 clos par implémentation testée ou maintien natif explicitement approuvé ; les écarts P1 restants documentés et acceptés.
- CI frontend gelée pnpm et CI Python intégrale réussies sur commit candidat.
- Recette Chromium sur profil fictif isolé : 22 routes, sous-routes, retour, mobile/clavier, session expirée, CSP, 401/403/409/500, deux onglets et issue incertaine. Aucun appel fournisseur ou transport réel par défaut.
- Tests ciblés sur PDF/FFmpeg réel local, CSV, import/export, droits, profils et actions financières fictives ; pas de paiement, email ou YouTube réel.
- Audit de distribution : artefacts React générés et servis avec les politiques de sécurité existantes ; vérification du mode texte sélectionné, de l'accès natif isolé, du lanceur et du retour arrière.
- Validation explicite du propriétaire avant changement de l'entrée par défaut puis fusion. En cas d'échec, retour au cockpit historique, pas de migration de données imposée.

Ce document est un registre d'écarts initial, pas un certificat de parité. Actualiser les preuves et clôtures par commit au fil des lots ; aucune fonctionnalité ne doit être déclarée terminée uniquement parce qu'une route existe.
