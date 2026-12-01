# Command HQ V3 — Cahier des charges directeur
## Chantier 08 · Consolidation professionnelle, technique, fonctionnelle et UX/UI

**Version :** 1.0 — proposition de référence soumise à validation du propriétaire  
**Date :** 1er décembre 2026  
**Dépôt :** `Ax-07/Ax-07-Claude-AI-Entreprise-v-gpt`  
**Branche de travail proposée :** `integration-command-hq-v3`  
**Périmètre :** application locale Windows, six domaines métier, interfaces et protections natives.  
**Décision :** aucune autorisation de fusion, d'exploitation réelle ou de commercialisation.

---

## 1. Résumé directeur — ce que nous voulons obtenir

Une application unique, cohérente, professionnelle et exploitable sans connaissances techniques avancées, regroupant le pilotage d'une entreprise par agents IA, le cycle commercial, la production audiovisuelle, les automatisations et les ressources d'administration. Elle doit être testable sur le PC Windows du propriétaire avec VS Code et un profil fictif isolé. L'ambition n'est pas de réécrire les moteurs existants, mais de terminer leurs raccordements et de rendre leurs fonctions réellement utilisables.

La priorité est de stabiliser la sécurité et le fonctionnement commun, puis de professionnaliser les interfaces. Les nombres de tests, de commits ou de fichiers modifiés sont des éléments de preuve, pas des objectifs de développement. Une fonction n'est pas terminée parce qu'un bouton existe ou qu'une maquette est réussie.

### Livrables attendus

- Une référence Git précisément identifiée, qualifiée et reproductible.
- Un design system commun, une navigation claire et des espaces métier homogènes, sans perte de fonctionnalités.
- Des raccordements natifs documentés et des données fictives cohérentes couvrant des parcours complets.
- Une matrice de traçabilité des 68 entrées initiales, enrichie des décisions et des preuves.
- Une documentation utilisateur concise en français, séparée des preuves techniques détaillées.
- Une validation manuelle Windows, puis une décision explicite du propriétaire sur les étapes ultérieures.

## 2. Situation de référence et niveau de preuve

| Élément | Situation au dernier contrôle disponible |
|---|---|
| Version installée sur le PC | `e6009968e84ac1e0f2f9768a9e511115a159aa2a`, checkout détaché |
| Qualification de cette version | CI [46678152069](https://github.com/Ax-07/Ax-07-Claude-AI-Entreprise-v-gpt/actions/runs/46678152069), succès confirmé ; 4 332 exécutions et 9 jobs selon la qualification précédemment réalisée |
| Tête de la branche vérifiée lors de l'analyse du rapport | `62b001027a6c03f7b916a1d7bdeae5fa0f301fab` |
| Qualification de cette tête | CI [46699589251](https://github.com/Ax-07/Ax-07-Claude-AI-Entreprise-v-gpt/actions/runs/46699589251), 8/9 jobs réussis ; échec UX Chromium B8 |
| Échec B8 | Le journal du job 142829052868 montre une erreur d'évaluation JavaScript Playwright interdite par la CSP `script-src 'self'`. Le parcours Linux du lanceur et G4 suivants sont ignorés dans ce job. Cause de la variabilité à confirmer ; pas de preuve que le zoom soit responsable. |
| PR | [#9](https://github.com/Ax-07/Ax-07-Claude-AI-Entreprise-v-gpt/pull/9), ouverte en brouillon au dernier contrôle |
| Recette utilisateur | Démarrage Windows réussi ; 24 pages principales et 5 sous-interfaces observées ; 10/11 sous-contrôles du cockpit déclarés réussis, Centre de décisions déclaré satisfaisant ; autres interactions à confirmer |
| UX-001 | Zoom carte signalé défaillant ; correctif publié, non installé sur le PC, qualification et contre-essai manquants |
| Cahier de recette existant | `docs/integration-v3/PARCOURS_MANUEL_WINDOWS.md`, 65 contrôles ; ne pas assimiler l'audit visuel à 65 contrôles réalisés |
| Intégration métier | Dernier inventaire documenté : 513 lignes, 285 identiques, 91 autres chemins, 22 composés P4, 63 divergents, 48 absents Distribution, 4 suppressions non reprises. Recalculer sur les têtes réelles avant intervention. Les catégories ne prouvent pas à elles seules l'équivalence fonctionnelle. |

### Audit indépendant de Claude

Rapport fourni par le propriétaire le 1er décembre 2026, portant sur `62b0010`, comparé à `main` (base commune rapportée `6feec25`). Selon ce rapport : 89 commits, 496 fichiers modifiés, +60 597 / −839 lignes, dont environ 27 235 lignes applicatives ajoutées. 709 exécutions comptabilisées sur Linux Python 3.13 : 707 réussies, 2 ignorées en root (tests d'isolation/qualité Chrome). Seize sondes HTTP ciblées. Aucun échec des tests effectivement exécutés, aucune faille majeure découverte dans le périmètre examiné. Cela ne constitue ni une certification de sécurité ni une qualification Windows. Playwright, PyInstaller, installateur et API GitHub n'étaient pas accessibles à Claude. Sa version de cryptography (50.0.1) diffère de celle verrouillée pour notre recette (50.0.2).

Le constat C4 est complété par la vérification GitHub ci-dessus : `e600996` est qualifié ; `62b0010` ne l'est pas, non parce qu'aucune CI n'existe, mais parce que sa CI a échoué.

**Règle de lecture :** les constats de Claude sont des résultats rapportés, pas des reproductions indépendantes par ChatGPT ; les observations d'écran établissent l'affichage, pas les comportements cachés. Les maquettes antérieures sont des propositions, jamais des captures du produit cible déjà réalisé.

## 3. Périmètre, invariants et décisions réservées

### À préserver impérativement

| Domaine | Contrats à préserver |
|---|---|
| Socle Command HQ | Agents et divisions, objectifs, missions, tâches, décisions, budgets, validations humaines, modes test, authentification locale, traçabilité, garde des effets externes |
| Studio | Projets, révisions et historique, médias originaux, timeline, pistes et clips, montage non destructif, undo/redo, templates, FFmpeg réel, provenance et licences |
| Creative | Fournisseurs et simulation, devis, requêtes/tentatives versionnées, médias réservés, vérification des octets, consentement par projet, transfert, révocation, aperçu scoped et veto de rendu |
| Automation | Graphes et connexions typées, validation, CAS/versionnement, brouillons désactivés, simulation hors ligne, équipes, planification, templates, connecteurs, reçus et échanges natifs |
| Business & Marketing | CRM, opposition STOP et alias, pipeline, catalogue, devis, commandes, facturation, support, preuves déclaratives, révisions, imports/exports, campagnes, calendrier, transferts G4 et préimages |
| Distribution | Contrat autonome, profil développement, DACL Windows, pin P4, licences, notices, SBOM, provenance et protections existantes ; pas d'activation ni d'installateur final |
| Transversal | P0/R05/R07/R09/P2, protections Creative B1–B8, garde B3 commerciale, refus rollback, sauvegardes et récupération natives, aucun moteur parallèle |

### Interdictions applicables au chantier

- Travailler exclusivement sur `integration-command-hq-v3`, préserver `main`, branches métier et historiques ; aucun force push, aucune réécriture ni fusion.
- Aucun appel payant, achat, envoi d'email réel, publication, activation commerciale, génération Creative réelle, rendu de média Creative réservé, migration ou restauration réelle.
- Ne pas utiliser les données, clés ou profils réels du propriétaire dans la recette. Ne jamais journaliser ni versionner une clé, un lien de session ou des chemins personnels issus des captures.
- Ne pas supprimer de garde, sidecar, preuve ou suite existante pour rendre une CI verte. Ne pas assouplir la CSP pour satisfaire un test. Ne pas rendre le chiffrement facultatif pour les données actuellement protégées.
- Ne pas finaliser l'installateur Windows avant validation manuelle complète et décision du propriétaire. La qualification P4 existante reste une preuve technique séparée.
- Ne pas créer de tags ou modifier des règles de protection du dépôt sans autorisation explicite. Aucun changement de périmètre commercial ou juridique implicite.

### Arbitrages du propriétaire

Valider la direction graphique et les maquettes avant refonte de grande ampleur ; décider du périmètre des nouvelles fonctions non natives (messagerie avancée, effets vidéo, miniatures/formes d'onde, réglages sensibles, etc.) ; autoriser séparément les références Git protégées et toute modification des politiques de session ayant un impact utilisateur ; décider ultérieurement de la fusion, des exigences d'exploitation et de l'installateur. Les corrections de robustesse démontrées ne doivent pas être confondues avec ces nouvelles fonctions.

## 4. Méthode de pilotage et critères de preuve

Chaque entrée porte son identifiant initial. Les 68 entrées sont un registre brut : plusieurs se recoupent, et aucune ne doit être comptée deux fois dans l'avancement d'un même livrable. Les priorités suivantes sont des propositions de travail, non des niveaux de gravité certifiés : **P0** = porte préalable ou défaut bloquant pour la suite, **P1** = nécessaire à la cohérence ou à la robustesse, **P2** = professionnalisation à planifier. Ces labels de priorité ne remplacent pas la protection historique nommée P0.

État initial : **V** observation visuelle, **R** constat rapporté par Claude (à reproduire), **H** hypothèse de raccordement à vérifier, **E** évolution proposée (à approuver), **C** correctif candidat déjà publié, **G** état GitHub vérifié. Une entrée peut cumuler des états. Aucun de ces états ne signifie « terminé ».

Pour chaque intervention : lire les sources et contrats natifs concernés ; établir une préimage et une preuve du besoin ; proposer le changement le plus petit cohérent ; préserver les refus attendus ; exécuter des tests ciblés puis les suites impactées ; publier uniquement sur la branche autorisée avec commit français explicite et diff relisible ; actualiser la matrice, les documents et la PR ; documenter les limites et le prochain critère de sortie. Les tests de non-régression nécessaires sont autorisés, mais les répétitions artificielles de suites ne sont pas un objectif.

États de suivi recommandés : À confirmer → Confirmé / évolution approuvée → En développement → Candidat → Qualifié techniquement → Validé par le propriétaire. Un report doit être motivé, jamais assimilé à une clôture. Les anomalies de sécurité sont traitées avec reproduction locale isolée et données synthétiques.

## 5. Phases et portes de sortie

| Phase | Objet et périmètre | Porte de sortie |
|---|---|---|
| 08.00 | Stabilisation : C4, UX-001 et S1–S7 | Échec B8 compris et corrigé sans relâcher la CSP ; constats reproduits, corrigés ou reportés avec risque accepté ; zoom vérifié sur trois largeurs ; CI complète et preuves requises conformes avant adoption d'une nouvelle référence |
| 08.01 | Architecture, gouvernance, dépendances, documentation et CI : A1–A4, D1–D4, C1–C3 | Revue par domaine, décision des dépendances consignée, guide cohérent, routes/politiques cartographiées, preuves reproductibles ; protection des références décidée ; pas de réécriture globale |
| 08.02 | Design system et coque commune : UX-002, 004, 005 | Maquette approuvée ; composants réutilisables, thème cohérent, navigation accessible, formulaires lisibles, affichage responsive, bannière fictive exacte et sans affaiblissement des alertes réelles |
| 08.03 | Pilotage : UX-003, 006, 007 ; contrôle UX-001 | Cockpit distinct de la ville, navigation et états cohérents ; missions, objectifs, agents et décisions testés ; personnalisation sans effet externe |
| 08.04 | Sales Center : UX-008 à 013 ; raccordement UX-015/016 | Parcours fictif prospect→CRM→opportunité→offre→devis→commande ; rapprochement explicite, pas de migration réelle ; opposition et révisions intactes ; interfaces approuvées |
| 08.05 | Finance, support, marketing, messagerie : UX-014 à 019, 023, 024 | Parcours fictif de commande/facturation/support ; G4 natif ; chiffres réels séparés ; aucun transport ni paiement réel ; calendrier et messagerie conformes au périmètre validé |
| 08.06 | Studio & Creative : UX-020/021, 025–029, 032–038 | Projets, médias et compteurs correctement identifiés ; montage ordinaire et exports réels ; protections et révocation Creative testées ; maquettes validées ; pas de rendu réservé |
| 08.07 | Automation : UX-022, 030, 031 | Espace graphique utilisable ; graphes typés, CAS, simulation et parcours métier natifs ; aucun scheduler/agent réel |
| 08.08 | Ressources et infrastructure : UX-039–049 | Documentation, journaux expurgés, intégrations, supervision et paramètres lisibles ; contrôles sensibles conservés ; aucun téléchargement moteur/modèle ni restauration réelle sans mandat distinct |
| 08.09 | Qualification et recette finale | Matrice des 68 entrées à jour, pas de bloquant ouvert ; preuves de non-régression, recette Windows détaillée et décision explicite du propriétaire. Pas de fusion automatique. |

Les phases 08.04 et 08.05 sont liées par le contrat commercial ; 08.06 et 08.07 partagent les transferts natifs avec Marketing G4. Les travaux d'analyse peuvent être parallélisés intellectuellement, mais les publications doivent rester petites et cohérentes. Les portes de sécurité et d'intégration restent prioritaires sur l'esthétique.

## 6. Matrice de traçabilité — 49 points UX/UI

### Coque commune et pilotage

| ID | Phase | État / priorité | Exigence et preuve d'acceptation |
|---|---|---|---|
| UX-001 | 00/03 | C/G · P0 | Zoom carte réellement proportionnel, étiquettes alignées et retour normal ; vérifier 390/1440/1920 px, clavier, sélection, absence de débordement global et contre-essai propriétaire. Le correctif actuel n'est pas qualifié. |
| UX-002 | 02 | V/E · P1 | Menu par domaines, catégories repliables, état actif et accès à toutes les 24 pages ; test clavier, focus et conservation des destinations. |
| UX-003 | 03 | E · P2 | Cockpit personnalisable, sections repliables et espace mieux réparti ; préserver indicateurs, validations et événements ; préférences locales réversibles. |
| UX-004 | 02 | V · P1 | Distinguer moteur désactivé volontairement, absent, en erreur et en fonctionnement ; vérifier que la recette ne génère ni faux incident ni prochain cycle fictivement imminent ; conserver alertes réelles. |
| UX-005 | 02 | V · P1 | Harmoniser champs texte/date/nombre/recherche/fichier, libellés, erreurs et états désactivés ; vérifier Objectifs, Prospection et écrans Business en thème sombre et au clavier. |
| UX-006 | 03 | E · P2 | Regrouper les 14 agents par division ; conserver recherche, filtres, cartes/tableau et accès aux fiches ; états d'attente et disponibilité correctement expliqués. |
| UX-007 | 03 | V/E · P1 | Ville dédiée à la carte, aux pôles et bâtiments ; cockpit distinct, mêmes données natives et liens ; test des modes ville/bureaux et personnalisation. |

### Cycle commercial

| ID | Phase | État / priorité | Exigence et preuve d'acceptation |
|---|---|---|---|
| UX-008 | 04 | E · P2 | Dossier client/commande lisible, étapes, historique et références ; chaque donnée affichée provient du moteur natif ou porte la mention indisponible. |
| UX-009 | 04 | H · P1 | Clarifier les rôles Prospection/CRM/Pipeline, leurs références et leur raccordement ; démontrer un parcours fictif idempotent sans double contact ni synchronisation réelle. |
| UX-010 | 04 | V/E · P1 | CRM par onglets Contacts, Entreprises, Imports/Exports, Conformité, Historique ; toutes les actions natives accessibles, filtres et pagination conservés, STOP visible et irréversible. |
| UX-011 | 04 | V/E · P1 | Kanban horizontal contenu, colonnes lisibles, cartes et détail ; déplacer par souris et alternative clavier, préserver transitions, étapes terminales, versions et statistiques. |
| UX-012 | 04 | V/E · P1 | Catalogue, Devis, Commandes, Qualité et Historique distincts ; formulaires libellés, offre versionnée, validation du tarif, devis multiligne, conversion fictive et refus. |
| UX-013 | 04 | V/E · P1 | Euros et pourcentages à l'écran, centimes et points de base dans le moteur ; tests d'arrondi, TVA/remises, précision et limites, sans calcul flottant imprécis. |

### Gestion, marketing et finance

| ID | Phase | État / priorité | Exigence et preuve d'acceptation |
|---|---|---|---|
| UX-014 | 05 | V/E · P1 | Facturation par indicateurs, documents, paiements fictifs, réconciliation et historique ; exports et statuts natifs accessibles, aucun Stripe réel. |
| UX-015 | 04/05 | H · P1 | Examiner pourquoi Support ne voit pas la commande fictive historique ; établir si séparation volontaire, fixture manquante ou défaut ; créer un parcours natif cohérent sans migration réelle. |
| UX-016 | 04/05 | V/E · P1 | Enrichir les fixtures avec commande Business, document de facturation et dossier support ; vérifier liens et calculs, ne pas inventer de transaction ni mélanger les stores. |
| UX-017 | 05 | V/E · P1 | Marketing par marques, campagnes, contenus, validations et historique ; préserver révisions, segmentation, opposition et transfert G4 ; aucune publication. |
| UX-018 | 05 | E · P2 | Calendrier éditorial visuel, filtres dates/campagne/état et navigation ; dates exactes et pas de lancement automatique ; repli liste accessible. |
| UX-019 | 05 | V/E · P1 | Messagerie lisible, liste/détail, états et recherche ; brouillons et archives uniquement si contrat natif vérifié ou extension approuvée ; aucun envoi, respect STOP et validation humaine. |
| UX-023 | 05 | E · P2 | Tableau financier par activité, agent, mission et période ; graphiques reliés aux chiffres sources, budget et marge explicites, états vides utiles. |
| UX-024 | 05 | V/H · P1 | Séparer revenus réels, test et prévisions dans toutes les vues ; vérifier la ligne Services numériques à 120 € alors que CA réel = 0 ; préciser règles d'agrégation et réconciliation. |

### Studio vidéo et Creative

| ID | Phase | État / priorité | Exigence et preuve d'acceptation |
|---|---|---|---|
| UX-020 | 06 | V/E · P1 | Portail Studio unique : projets, montage, médias, Creative, génération locale, chaînes et exports ; liens de retour et état du projet cohérents. |
| UX-021 | 06 | H · P1 | Expliquer et corriger si nécessaire l'écart entre compteurs historiques à zéro et projet/export natifs existants ; compter séparément productions publiables, projets et exports locaux autorisés, sans exposer de média réservé. |
| UX-025 | 06 | V/E · P1 | Creative organisé par vidéo/image/voix/transcription et historique ; fournisseur/modèle/devis/confirmation/états natifs ; simulation payable zéro et aucune prévisualisation générique réservée. |
| UX-026 | 06 | V/E · P1 | Intégrer le parcours propriétaire au Studio tout en gardant la frontière scoped, confirmations distinctes et révocation ; aucune route média générale ni consentement implicite. |
| UX-027 | 06 | V/E · P1 | Sélecteurs de projets et jobs lisibles, références exactes et version affichée ; vérifier cible, droits et obsolescence côté serveur avant chaque action. |
| UX-028 | 06 | V/E · P1 | Gestionnaire de projets par cartes/liste, révisions, création, duplication et archivage ; conserver intégrité, historique, modèles et ouverture du montage. |
| UX-029 | 06 | V/H · P1 | Médiathèque avec statut d'origine et droits ; ne proposer que les actions compatibles avec le contrat ; bouton Modifier licence/Associer visible sur médias Creative à auditer ; vérifier refus côté serveur sur fixtures dédiées. |
| UX-032 | 06 | V/E · P1 | Éditeur professionnel cohérent avec le design system, en conservant toutes les opérations natives ; maquette validée puis parcours montage complet non destructif. |
| UX-033 | 06 | E · P2 | Timeline redimensionnable, pistes différenciées et défilement/zoom ; conserver coordonnées, tête de lecture, scission, ordre et verrouillage. |
| UX-034 | 06 | E · P2 | Miniatures et formes d'onde réelles uniquement pour médias autorisés ; vérifier provenance et révocation, ne pas créer de cache public de médias réservés ; absence explicite si non supporté. |
| UX-035 | 06 | E · P2 | Barre d'outils liée aux commandes natives (sélection, scission, undo/redo, etc.) ; raccourcis et accessibilité ; pas de bouton inerte ou d'effet fictivement implémenté. |
| UX-036 | 06 | E · P2 | Inspecteur par propriétés réellement disponibles (durée, position, transformations, audio…) ; distinguer non disponible et verrouillé ; valeurs et révisions préservées. |
| UX-037 | 06 | V/E · P2 | Moniteur adaptatif, lecture/pause/image par image, plein écran et indicateur de temps ; vérifier vrais octets, ratios et limite d'aperçu ; FFmpeg reste référence du rendu. |
| UX-038 | 06 | E · P1 | Gestionnaire projets/exports/révisions unifié ; accès autorisé au MP4 ordinaire, état et empreinte, file et annulation ; pas de worker permanent ni rendu Creative réservé. |

### Automation

| ID | Phase | État / priorité | Exigence et preuve d'acceptation |
|---|---|---|---|
| UX-022 | 07 | V/E · P1 | Réorganiser Automation : workflows, supervision, planification, équipes, échanges, assistant, templates, connecteurs ; navigation préservant brouillon et version. |
| UX-030 | 07 | V/E · P1 | Grand canevas graphique, bibliothèque de blocs, inspecteur, zoom/centrage à étudier ; vérifier déplacement, connexions typées, refus d'un graphe invalide et accessibilité. |
| UX-031 | 07 | E · P1 | Espaces dédiés à la simulation et aux outils ; historique/CAS, précontrôle et reçus accessibles ; contrôles désactivés avec motif, aucune activation réelle ou appel GPT payant. |

### Ressources et infrastructure

| ID | Phase | État / priorité | Exigence et preuve d'acceptation |
|---|---|---|---|
| UX-039 | 08 | V/E · P1 | Gestionnaire documentaire avec liste/dossiers, lecture et téléchargement autorisés ; préserver limites, confinement et accès scoped. |
| UX-040 | 08 | E · P2 | Classification et recherche par type/nom/dossier, tri et filtres ; ne pas indexer secrets, données hors périmètre ou octets réservés ; respecter bornes de pagination. |
| UX-041 | 08 | V/E · P1 | Journal filtrable par agent, date, domaine, gravité et action selon métadonnées existantes ; conserver traçabilité et expurgation ; vérifier événement fictif de bout en bout. |
| UX-042 | 08 | V/E · P1 | Intégrations avec états non configuré/configuré/vérifié/erreur/désactivé ; ne pas assimiler présence de clé à connexion réussie ; diagnostic local, aucune connexion réelle pendant la recette. |
| UX-043 | 08 | E · P1 | Étudier configuration sécurisée des fournisseurs via interface native ; secret jamais affiché, journalisé ni exporté ; modifications sensibles protégées, sans appel externe ; pas de stockage parallèle. |
| UX-044 | 08 | V/E · P2 | Supervision GPU/RAM/disque claire, horodatage et états indisponibles ; vérifier métriques réelles en lecture seule et distinguer charge système de charge application. |
| UX-045 | 08 | E · P2 | Gestionnaire modèles IA locaux : présence, versions, besoins et espace disque ; aucune installation/téléchargement ni activation réelle pendant la recette. |
| UX-046 | 08 | V/E · P2 | Génération locale organisée par profil, paramètres, file et résultats ; une carte par séquence, pas d'addition VRAM, GPU non autorisés par défaut ; refus explicites sans moteur. |
| UX-047 | 08 | V/E · P1 | Centre maintenance : état, inventaire sauvegardes, intégrité, diagnostics, version et procédures ; manifeste ≠ preuve intégrité ; aucune restauration/migration réelle ni contournement P0/R05/R07/R09/P2. |
| UX-048 | 08 | V/E · P1 | Paramètres par catégories, préférences locales, budgets et informations version ; indiquer lecture seule et fonctions absentes ; conserver limites et validations humaines. |
| UX-049 | 08 | E · P1 | Étudier modification sécurisée des réglages natifs sans édition manuelle de config.json/.env ; validation, atomicité et refus, secrets hors interface et pas de redémarrage moteur automatique. |

## 7. Matrice de traçabilité — 19 constats de Claude

### Sécurité et robustesse (7)

| ID | Phase | État / priorité proposée | Exigence et preuve d'acceptation |
|---|---|---|---|
| S1 | 00 | R · P1 | Reproduire une exception non prévue ; créer un diagnostic local structuré, borné et expurgé (identifiant incident, type, route sans paramètres sensibles), réponse 500 générique. Vérifier absence de clés, payload, chemins privés et données client ; pas de trace complète non filtrée. |
| S2 | 00 | R · P1 | Reproduire Content-Length négatif/malformé ; refuser avant lecture, tester 400, limites de taille, fermeture de connexion et disponibilité d'une requête suivante. Ne pas altérer les limites existantes. |
| S3 | 00 | R · P1 | Examiner cycle de vie de la clé et du cookie. Concevoir une session distincte, expirante et révocable, rotation explicite, sans exposer la clé maîtresse ; tests sur fixture de rotation, ancien cookie refusé, Host/CSRF/HttpOnly/SameSite préservés. Un HMAC seul ne suffit pas à révoquer un cookie volé. |
| S4 | 00 | R · P1 | Inventorier limit/days/since/thread et autres paramètres typés ; valeurs malformées ou hors bornes rejetées 400 ; tester valeurs limites et routes valides, sans masquer les erreurs serveur authentiques. |
| S5 | 00/02 | R · P1 | Examiner CSP du cockpit et des livrables ; externaliser ou autoriser précisément le code nécessaire sans introduire unsafe-eval ; empêcher les requêtes tierces non autorisées dans les aperçus ; tester en navigateur réel, y compris B8, carte et rendu des livrables. Traiter les modifications de politique séparément. |
| S6 | 00 | R · P1 | Mesurer connexions lentes sur serveur isolé, définir délais et bornes adaptés ; vérifier qu'une requête normale, un média en streaming ou une opération légitime ne sont pas interrompus de façon abusive. |
| S7 | 00 | R · P1 | Auditer l'origine des chemins d'aperçu ; confinement selon racines autorisées et contrat natif, contrôle des liens symboliques/jonctions Windows et de l'empreinte ; fixtures internes acceptées, hors racine refusées, aucun accès générique réservé. |

### Architecture et qualité (4)

| ID | Phase | État / priorité proposée | Exigence et preuve d'acceptation |
|---|---|---|---|
| A1 | 01 | R · P0 avant fusion | Cartographier les changements importants et leur provenance ; revue par domaines et sous-diffs, contrats, préimages et tests ; décider du mode d'intégration finale avec le propriétaire. Pas de découpage destructif de la branche ni de réécriture de l'historique. |
| A2 | 01 | R · P1 | Rendre chaque changement défendable : objectif, alternative, dépendance, décision, preuve et revue humaine ; cadence subordonnée à la taille et à la lisibilité des changements. Aucun quota artificiel de commits. |
| A3 | 01 | R · P1 | Inventorier routes et politiques d'auth/Origin/CSRF, isoler progressivement les dispatchers si utile ; tester parité routes, refus, erreurs et scope avant/après ; ne pas uniformiser aveuglément des règles volontairement différentes. |
| A4 | 01 | R · P2 | Vérifier les constats AST, adopter règles de style progressives ; corrections de lisibilité et imports inutilisés dans diffs distincts ; pas de reformatage massif ni de changement sémantique involontaire. |

### Documentation et gouvernance (4)

| ID | Phase | État / priorité proposée | Exigence et preuve d'acceptation |
|---|---|---|---|
| D1 | 01 | R · P1 | README et CONTINUITE cohérents avec code et configuration de référence : 14 agents, quotas effectivement configurés, Python et dépendances, limites et lancement Windows. Distinguer valeurs par défaut et valeurs configurées, recette et production. |
| D2 | 01 | R · P0 avant fusion | Consigner décision explicite pour cryptography, tzdata, Playwright et PyInstaller (runtime, recette, build ; versions, empreintes et rôle). Maintenir chiffrement obligatoire là où requis ; vérifier fichiers de verrouillage et reproductibilité ; faire approuver l'exception de dépendances. |
| D3 | 01 | R · P1 | Créer une page ÉTAT DU PROJET en français simple : fonctionne, reste à faire, risques, décisions propriétaire ; conserver annexes de preuves, liens et glossaire. Tester qu'un lecteur non spécialiste peut identifier la version et les restrictions. |
| D4 | 01 | R · P2 | Convention de commit en français `type(portée): description` dès les prochaines interventions ; pas de réécriture des anciens commits. |

### CI et reproductibilité (4)

| ID | Phase | État / priorité proposée | Exigence et preuve d'acceptation |
|---|---|---|---|
| C1 | 01 | R · P1 | Inventorier tous les SHA natifs épinglés et vérifier leur accessibilité, stratégie de conservation et provenance ; soumettre toute création de tags/règles au propriétaire ; prouver que les checkouts restent reproductibles, sans modifier les sources. |
| C2 | 01 | R · P1 | Vérifier les déclencheurs réels et noms de branches P4 ; garantir qualification de la PR et du SHA exact ; documenter les dépendances de composition, éviter les doublons et toute publication/activation automatique. |
| C3 | 01 | R · P1 | Examiner `.gitignore` et ajouter seulement les sorties générées avérées (`.native-p2/`, `.p3-baseline/`, `artifacts/`, `dist/`, `p4-*.json` selon chemins) ; vérifier avec git check-ignore ; ne pas masquer les preuves ou sources suivies. |
| C4 | 00 | R/G · P0 | CI 46699589251 : reproduire l'erreur de recette B8, vérifier la politique CSP effective et les versions de test ; corriger la recette sans contourner le navigateur ni réduire les assertions médias. Exiger une qualification complète du nouveau SHA, puis contre-essai UX-001 sur Windows. |

## 8. Maquettes directrices — spécifications de composition

Les schémas ci-dessous synthétisent les maquettes discutées lors de la recette. Ils décrivent des dispositions cibles, pas des interfaces déjà développées. Aucun nouveau contrôle ne sera présenté comme disponible s'il n'existe pas dans le moteur. Les maquettes visuelles détaillées seront soumises au propriétaire avant chaque refonte de domaine.

### 8.1 Coque, cockpit et ville

```text
┌───────────────┬──────────────────────────────────────────────────────────┐
│ Command HQ V3 │ Titre / fil d'Ariane      État recette | actions utiles   │
│ Recherche     ├──────────────────────────────────────────────────────────┤
│ Pilotage ▾    │ Décisions / alertes                 Indicateurs clés      │
│ Commercial ▾  ├───────────────────────────┬──────────────────────────────┤
│ Production ▾  │ Activité et performances  │ Événements / validations     │
│ Automation ▾  ├───────────────────────────┴──────────────────────────────┤
│ Ressources ▾  │ Missions, agents et aperçu de la ville → vue dédiée      │
│ Paramètres    │ Sections personnalisables selon préférences locales      │
└───────────────┴──────────────────────────────────────────────────────────┘
```

La vue Ville ouvre la carte en zone principale, avec commandes de zoom, modes, choix du pôle, panneau contextuel bâtiments/agents et accès au cockpit. Le menu reste utilisable au clavier et sur écran étroit. Les statuts ne sont jamais uniquement distingués par une couleur.

### 8.2 Sales Center et gestion de l'entreprise

```text
┌──────────────────────────────────────────────────────────────────────────┐
│ Sales Center | Contacts | Entreprises | Pipeline | Catalogue | Devis    │
├──────────────────────────────────────────────────────────────────────────┤
│ Recherche / filtres                                      + Nouveau       │
├───────────────────────────────────┬──────────────────────────────────────┤
│ Liste / Kanban / tableau          │ Fiche sélectionnée                    │
│ Statut, montant, identité         │ Détails / Historique / Autorisations │
│ STOP clairement signalé           │ Actions natives et refus motivés      │
├───────────────────────────────────┴──────────────────────────────────────┤
│ Pagination et totaux réels ou fictifs explicitement identifiés           │
└──────────────────────────────────────────────────────────────────────────┘
```

Facturation : synthèse, documents, paiements fictifs, réconciliation, historique. Support : dossiers, échanges, état et résolution. Marketing : marques, campagnes, calendrier, contenu, validation et historique. Messagerie : liste et détail, brouillons uniquement si disponible ou approuvé. Les fonctions de conformité restent accessibles sans encombrer les opérations courantes.

### 8.3 Studio et Creative

```text
┌──────────────────────────────────────────────────────────────────────────┐
│ Projet / Révision | Médias | Montage | Audio | Texte | Creative | Export │
├──────────────────┬────────────────────────────────┬─────────────────────┤
│ Médiathèque      │ Moniteur adaptatif             │ Inspecteur natif    │
│ Recherche        │                                │ Propriétés du clip  │
│ Médias autorisés │ Lecture / position / plein écran│ Droits / provenance│
│ Réservés : verrou│                                │ Refus motivés       │
├──────────────────┴────────────────────────────────┴─────────────────────┤
│ Outils : sélection | scission | annuler | rétablir | zoom                │
│ Timeline redimensionnable : texte, vidéo, audio, pistes et tête lecture  │
└──────────────────────────────────────────────────────────────────────────┘
```

Creative : paramètres de création et devis à gauche, état de la demande et historique à droite, aperçu uniquement dans le contexte propriétaire autorisé. Le choix visuel du projet et du job n'accorde aucun droit : le serveur revalide chaque référence, consentement et action. Les miniatures, formes d'onde, transitions ou effets supplémentaires sont des extensions à inventorier et approuver, pas des fonctionnalités promises comme déjà présentes.

### 8.4 Automation Center

```text
┌──────────────────────────────────────────────────────────────────────────┐
│ Workflow / Version | Valider | Enregistrer | Versions | Simuler         │
├──────────────────┬────────────────────────────────┬─────────────────────┤
│ Bibliothèque     │ Canevas graphique principal    │ Inspecteur          │
│ Déclencheurs     │ Nœuds et connexions typées      │ Paramètres natifs   │
│ Agents / tâches  │ Zoom / centrage / déplacement  │ Entrées / sorties   │
│ Validations      │ Refus de graphe invalide        │ Limites déclarées   │
├──────────────────┴────────────────────────────────┴─────────────────────┤
│ Simulation hors ligne : étapes, résultats, reçus, erreurs, annulation  │
└──────────────────────────────────────────────────────────────────────────┘
```

Supervision, planification, équipes, échanges, templates et connecteurs restent dans des espaces dédiés. La simulation ne lance pas un moteur réel et ne confère aucun droit.

### 8.5 Ressources et administration

Navigation par catégories : Documents (classification et recherche), Journal (filtres et détail expurgé), Intégrations (états et diagnostics), IA locales (matériel, modèles, profil, file), Maintenance (état, inventaire et intégrité), Paramètres (préférences, configuration, sécurité, version). Toute action sensible affiche sa portée et ses conditions ; une action non autorisée reste refusée par le serveur même si elle est cachée à l'écran.

### Règles visuelles communes

Conserver l'identité sombre actuelle comme base proposée, avec contraste et tailles de texte lisibles, espacement régulier, états cohérents, composants mutualisés et libellés français. Tester à 390, 1440 et 1920 pixels et avec zoom navigateur/clavier ; réserver le défilement horizontal aux espaces qui en ont réellement besoin (Kanban, timeline, carte). Les erreurs et états vides doivent expliquer la prochaine action possible sans inciter à configurer des clés ou lancer un moteur en recette. Les maquettes doivent être approuvées avant refonte extensive ; la conformité d'accessibilité n'est pas revendiquée sans audit spécifique.

## 9. Parcours fonctionnels transversaux à démontrer

| Parcours | Preuve minimale attendue |
|---|---|
| Pilotage | Objectif fictif → mission → tâche → décision humaine → journal et cockpit. Aucun agent réel, données persistantes et cohérentes. |
| Commerce | Deux prospects fictifs dont STOP → projection native idempotente → CRM → opportunité → tarif validé localement → devis → commande Business. Pas de migration réelle ni de contact opposé. |
| Finance/support | Commande Business fictive → événement de paiement simulé selon contrat → document non fiscal → réconciliation → dossier de support et retour fictif. CA réel et coût réel restent séparés. |
| Marketing | Marque → campagne → segment contrôlé → contenu préparé → validation locale → dossiers email/social/web/vidéo et préimages G4. Aucune publication ou transport. |
| Studio | Projet ordinaire → média synthétique → montage multipiste → scission et historique → export FFmpeg réel et empreinte. Préserver fichier original et scope. |
| Creative | Devis simulé → demande/tentative → octets vérifiés → consentement exact → transfert → montage scoped → aperçu → révocation et refus de lecture/rendu. Aucun droit positif implicite. |
| Automation | Brouillon désactivé → graphe typé → validation/version → simulation explicite → reçus et échanges natifs. Refus de graphe invalide et conflit CAS ; aucun agent ou scheduler réel. |
| Ressources | Lire document fictif → journal expurgé → diagnostic intégrations sans clé → supervision matérielle en lecture seule → préférences locales → arrêt normal. Pas de restauration réelle. |

Les stores de démonstration peuvent rester distincts lorsque leurs contrats l'exigent : les identités et références doivent être explicites. Une fixture doit être créée par les opérations natives du domaine, pas par l'insertion arbitraire d'un état final ni par copie de données réelles. Toute incohérence entre interfaces doit être expliquée ou corrigée.

## 10. Stratégie de qualification et de livraison

1. Relever les têtes et arbres Git, la PR, la CI, les préimages et les contrats natifs avant intervention. Vérifier la fraîcheur des informations, car les références ci-dessus sont un instantané.
2. Pour un défaut : reproduire sur profil temporaire, établir résultat attendu/observé, appliquer correction ciblée. Pour une évolution : valider maquette et périmètre, établir preuves de présence des fonctions existantes et tests associés.
3. Vérifier le diff, compilation, tests ciblés et non-régression des domaines touchés. Conserver les protections et preuves historiques. Exécuter les parcours navigateur réellement concernés.
4. À la porte de qualification complète : neuf jobs et journaux, socle de 537 tests dans chacun des six environnements, 4 332 exécutions historiques de référence et zéro skip/exclusion (ou compte exact révisé et justifié si des tests nécessaires sont ajoutés), FFmpeg/FFprobe réels, B2–B8, parcours Linux et Windows Python 3.11, P4 et G4, sept artefacts attendus selon le workflow existant. Vérifier indépendamment les archives, empreintes, manifestes, SBOM, notices, provenance, payload Setup, ICO, médias et préimages exportées. Ne pas prétendre avoir vérifié un bundle complet ou reconstruit un exécutable si la preuve ne le permet pas.
5. En cas d'échec, ne pas qualifier le candidat. Une exécution partielle, un test désactivé ou un re-run sans analyse ne constitue pas une preuve suffisante. Les branches et protections restent inchangées.
6. Fournir un SHA exact à récupérer sur le PC avec le verrou de dépendances et la procédure de lancement correspondante. Conserver l'ancienne V2, ne pas réutiliser un profil réel. Le propriétaire vérifie visuellement et fonctionnellement les 65 contrôles existants, ajustés si nécessaire par traçabilité, avec résultats OK/KO/BLOQUÉ/NON DISPONIBLE et observations reproductibles.
7. Recette finale : conserver les captures expurgées et les résultats de chaque domaine, revoir les constats de Claude, vérifier les 68 entrées et les parcours transversaux. Une décision de report doit rester visible. Demander la décision du propriétaire avant toute fusion ou commercialisation.

### Définition de terminé

Une entrée est terminée seulement si son besoin est confirmé ou approuvé, son développement réellement publié (si nécessaire), les contrats préexistants préservés, les tests et preuves de son périmètre réussis, et son résultat utilisateur accepté lorsqu'il est observable. Une entrée non retenue doit avoir une décision explicite et un motif. Le chantier ne se clôture pas tant que les défauts bloquants, les raccordements essentiels et la validation utilisateur ne sont pas résolus.

## 11. Exigences opérationnelles distinctes du développement

| Développement / recette fictive | Exploitation réelle (non engagée) |
|---|---|
| Démarrage local et dépendances verrouillées | Installation définitive, politique de mises à jour et support |
| Simulation fournisseurs et tarifs fictifs | Comptes, clés, droits, contrats, coûts et consentements réels |
| Documents et factures fictifs non fiscaux | Obligations comptables, fiscales et commerciales vérifiées séparément |
| Opposition et contrôles natifs sur fixtures | Procédures de traitement de données et responsabilités effectives |
| Tests techniques, licences et SBOM disponibles | Validation juridique des droits, distribution et commercialisation |
| Aperçus et rendus ordinaires synthétiques | Autorisations d'exploitation des médias et publications |
| Procédures de sauvegarde sur fixtures | Plan de sauvegarde, restauration et reprise opérationnels autorisés |

La phase commerciale reste indépendante. Ce cahier des charges ne certifie pas la conformité juridique, ne lève aucune porte humaine du chantier 06 et n'engage pas sa phase J.

## 12. Première intervention proposée — 08.00 Stabilisation technique

**Instruction exécutable pour la prochaine intervention, après validation du propriétaire :**

> Exécute la phase 08.00 du chantier 08 de consolidation professionnelle de Command HQ V3. Travaille exclusivement sur `integration-command-hq-v3`, à partir de sa tête réelle et de la PR #9. Vérifie la CI 46699589251 de `62b0010`, son journal B8 et les qualifications plus récentes éventuelles. Reproduis l'erreur Playwright/CSP et corrige uniquement la cause démontrée, sans affaiblir la CSP ni les assertions média. Vérifie UX-001 sur les trois largeurs prévues. Examine S1 à S7 du rapport indépendant, établis pour chacun une reproduction ou une justification sourcée ; corrige en petits diffs cohérents les défauts démontrés, avec tests négatifs et positifs, et soumets les changements de politique de session/CSP nécessitant un arbitrage. Préserve l'intégralité des protections, branches historiques et mécanismes natifs. Actualise les preuves, la matrice et la PR #9. N'engage pas encore la refonte UX/UI générale. Exige la qualification complète avant de proposer un nouveau SHA au propriétaire pour contre-essai Windows. Aucun appel payant, activation, envoi, publication, migration/restauration réelle, rendu Creative réservé, fusion, force push, modification de branches sources, ni installateur définitif. Ne prononce aucune clôture sans preuve suffisante.

### Ordre de travail conseillé

- 08.00a : B8 et UX-001, vérification des versions de test et du comportement navigateur, puis qualification du correctif.
- 08.00b : constats de robustesse S1/S2/S4/S6/S7, chacun selon reproduction, effets et protections ; ne pas mélanger changements non liés.
- 08.00c : conception et vérification des politiques S3/S5 ; arbitrages requis avant modification sensible ; qualification globale et contre-essai de la nouvelle référence.
- 08.01 : documentation et gouvernance, dépendances, revue par domaine et reproductibilité ; pas de chantier graphique extensif avant les portes précédentes.

## 13. Sources et limites de ce document

- Audit visuel utilisateur réalisé sur Windows dans la discussion de recette, captures des 24 pages principales et 5 sous-interfaces ; registre UX-001 à UX-049 établi progressivement dans les réponses.
- Rapport transmis : `Texte collé(6).txt`, « Audit indépendant — branche integration-command-hq-v3 », 1er décembre 2026, 182 lignes : méthode et périmètre (10–18), tests (19–46), sécurité (47–66), architecture/documentation/CI (67–85), recommandations (86–182).
- Vérification GitHub faite lors de l'analyse croisée : PR #9, CI 46678152069 et 46699589251, job B8 142829052868. Les références ne sont pas une surveillance en temps réel.
- Documents de branche cités dans les interventions précédentes : `docs/integration-v3/INVENTAIRE_CONSOLIDATION.tsv`, `CONSOLIDATION_FONCTIONNELLE.md`, `RECETTE_LOCALE.md`, `REVUE_ECARTS_LOT6.md`, `PARCOURS_MANUEL_WINDOWS.md`. À relire sur les têtes effectives avant modification.

Le document est une synthèse de travail proposée, non une nouvelle qualification du dépôt. Les priorités, regroupements de phases, portes de sortie et compositions visuelles sont des décisions de rédaction proposées par l'assistant, à faire valider. Les constats de Claude ne sont pas tous reproduits ; les interactions manuelles ne sont pas toutes confirmées. La rédaction n'a apporté aucune modification au dépôt GitHub. Emplacement proposé si publication explicitement autorisée : `docs/integration-v3/CHANTIER_08_CAHIER_DES_CHARGES.md`.
