# Migration React — socle typé et design system

Branche exclusive : `migration/react-frontend`. Le cockpit historique reste l'entrée par défaut.
L'aperçu s'ouvre désormais sur le centre de commandement ; l'équipe IA est accessible dans la sidebar : données réelles, recherche, filtres, cartes/tableau et fiche
synthétique en lecture seule. La fiche historique reste disponible pour les tâches, les consignes
permanentes et les liens vers la ville. La parité complète n'est pas encore revendiquée.

## État actuel (09/12/2026)

Les 22 destinations principales disposent d'une route React ; la parité fonctionnelle reste incomplète. Les sections ci-dessous constituent un journal chronologique, et les limitations des anciens lots peuvent avoir été levées par les suivants. Voir [l'audit de parité et le plan de qualification](../docs/MIGRATION_REACT_PARITE.md) pour l'état de référence et les critères de bascule.

## Compatibilité Windows

Le composant de timeline porte le nom de fichier `TimelineView.tsx` pour éviter toute ambiguïté avec le module métier `timeline.ts` sur les systèmes de fichiers insensibles à la casse. Un test de collision des noms de modules et un job GitHub Actions Windows (pnpm gelé, tests, typage et build) complètent la CI Linux. Leur premier résultat reste à vérifier.

## Installation et essai (profil de démonstration isolé recommandé)

Node 22.12+ (branche 22) ou 24+, **pnpm 11.29.0** (version épinglée dans `package.json`),
Corepack à jour ou une installation autonome de pnpm, et Python comme dans le README principal.
Utiliser exclusivement pnpm pour les dépendances et les scripts frontend.

```sh
git switch migration/react-frontend
cd frontend
corepack enable pnpm
pnpm --version
pnpm install --frozen-lockfile
pnpm test
pnpm run build
cd ..
python -m ai_studio serveur
```

Ouvrir d'abord le lien de connexion délivré par Python, puis, dans le même navigateur et exactement
sur la même origine, `http://127.0.0.1:8765/react-preview/index.html` (adapter si le port diffère).
Pour revenir au cockpit historique, cliquer sur « Cockpit existant » ou ouvrir `/`.
Le serveur ne lance pas Node : seul le build en a besoin. Pas de serveur de développement exposé,
pas de proxy d'authentification, pas de CORS ni de stockage de token côté frontend.

Le build Vite n'écrit que dans `ai_studio/web/react-preview/` (ignoré par Git).
Les artefacts ne sont pas inclus dans le lanceur ou la distribution actuelle.
Le mode individuel à texte sélectionné et les règles de la distribution P4 restent inchangés.

## Validation et limites

La CI dédiée `Frontend React` est configurée pour les push sur la branche de migration, les PR touchant le frontend et le déclenchement manuel. Installation gelée, tests, typecheck et build ; sans secret ni écriture de données. Son premier résultat reste à vérifier.

- `pnpm test` : contrat GET, erreurs de session et HTTP, filtres et indicateurs.
- `python -m unittest discover -s tests -p test_server.py` : test étendu de session et CSP stricte,
  y compris les alias et la revalidation 304.
- À vérifier après installation : build sans scripts inline, parcours Chromium sur profil fictif,
  clavier, mobile, session expirée, comparaison fonctionnelle avec le cockpit.
- Le lockfile actualisé est versionné et correspond aux dépendances directes. Utiliser `pnpm install --frozen-lockfile` ; aucun nouveau paquet dans le lot navigation.
- `pnpm-workspace.yaml` impose la version de pnpm et l'enregistrement exact des nouvelles dépendances.
  Le script `preinstall` refuse les autres gestionnaires lors d'une installation normale (sans désactivation des scripts).
- Le propriétaire a fourni un log de build réussi du socle précédent (TypeScript et Vite, 721 ms, avertissements use client non bloquants). Le lot navigation n'a pas encore été compilé ni testé dans un navigateur.
- Aucun changement des API métier, des données SQLite, de la file de validation ni des modes réels/démo.

## Design system (décision du propriétaire)

- shadcn/ui avec Tailwind CSS v4 comme socle commun ; privilégier les composants officiels et leurs variantes, avec une seule famille de primitives (Base UI, à valider sur l'écran pilote).
- Sources des composants versionnées dans `src/components/ui/`, tokens partagés, thème Command HQ, accessibilité clavier, états chargement/vide/erreur, responsive.
- Installer progressivement les composants réellement utiles avec pnpm et mettre à jour le lockfile ; pas d'installation indiscriminée de tout le catalogue.
- Sidebar, Breadcrumb, Command, Card, Badge, Button, Field, Select, Dialog, Alert Dialog, Sheet, Tabs, Table/Data Table, Chart, Calendar, Skeleton, Tooltip et notifications selon les usages métier.
- Conserver les composants spécialisés (carte, montage vidéo, workflows) lorsque le catalogue ne couvre pas leurs besoins. Tester les composants sous la CSP existante, sans l'affaiblir pour faciliter l'intégration.
- Sept composants du registre officiel Base UI sont intégrés (Button, Card, Badge, Input, Skeleton, Native Select et Table), avec attribution MIT et styles Command HQ. Import manuel des sources car le CLI shadcn et le registre npm ne sont pas exécutables dans cet environnement. `components.json` et les alias sont prêts pour les futurs ajouts via le CLI ; valider sur le vrai build.

## État client et serveur

- TypeScript strict : `pnpm run typecheck` est une étape obligatoire du build. Contrat API vérifié avant affichage.
- Zustand : `useUIStore` persiste uniquement le mode compact, la préférence cartes/tableau et les groupes repliés sous la clé `command-hq-react-ui-v1`. Validation au chargement ; aucune donnée métier, session ou autorisation dans le stockage.
- TanStack Query : données de l'équipe, clé de requête stable, polling 5 s au premier plan, annulation via AbortSignal, aucun retry automatique. Arrêt du polling sur 401/403 et masquage des données périmées sur toute erreur. Pas de cache persistant ni de nouvelles actions métier.
- Les filtres et la fiche sélectionnée restent locaux au module. Python/SQLite restent la source de vérité.
- Les autres bibliothèques prévues (router, formulaires, tableaux avancés, graphiques et éditeurs) seront introduites à mesure que leurs modules le requièrent.

## Navigation commune

- 22 liens et six groupes issus de NAV du cockpit historique ; Vue d’ensemble, Équipe IA, Centre de décisions, Missions et Objectifs sont disponibles en consultation, Studio vidéo ouvre sa page native, les autres ouvrent les routes historiques par hash. Creative simulation reste dans le Studio.
- Sidebar shadcn adaptée : mode icon compact sur ordinateur, libellés complets en mode étendu, groupes repliables (groupe actif maintenu visible), menu mobile en flux contrôlé séparément. Icônes Lucide, title natif en mode compact et nom accessible, fil d’Ariane.
- Pas de positionnement par styles inline, pas de cookie supplémentaire ; conservation de la CSP. Les compteurs décisions, messagerie et support utilisent le status serveur partagé. Cinq entrées React par fragment (#/home, #/agents, #/decisions, #/missions, #/objectives), plus les dossiers #/missions/objectif|commande/<id>, sans serveur de routage ni nouvelle dépendance. React Router reste prévu quand les sous-routes métier le nécessiteront. Vérifier clavier, défilement, écran mobile et rechargement des préférences en navigateur.

## Tableau de bord React — lot en lecture seule

- GET /api/status partagé entre sidebar et vue d’ensemble (polling 5 s) : six KPI, alertes, priorités, objectifs, budgets et progression. GET /api/insights?days=7|30 (30 s) : performance, activité commerciale et échéances. Les données invalides ou en erreur ne sont pas affichées ; pas de POST ni de persistance métier.
- Graphiques SVG statiques et progress HTML sous CSP, données quotidiennes accessibles, lacunes des taux préservées. Recharts et React Router différés pour ne pas modifier le verrou et pour qualifier leur compatibilité CSP avant adoption. Pas de courbes fictives.
- La carte isométrique, la file détaillée, les validations et le journal complet restent dans le cockpit historique. La parité du tableau de bord n'est pas encore complète. Les liens métier restent opérationnels via les destinations existantes.
- CI du lot navigation précédent verte (run 48099018897). CI et recette navigateur du nouveau lot restent à vérifier.

## Centre de décisions React — consultation

- GET /api/approvals, polling 5 s au premier plan, cache supprimé lorsque la page n'est plus observée ; pas de stockage persistant ni de POST. Classement des incidents, demandes à décider et relectures ; blocages juridiques visibles, recherche et filtres, fiche détaillée et liens vers les aperçus locaux isolés. Le port finance fictive reste séparé.
- Les actions (réponse, refus, correction, dérogation, validation, résolution d'incident) restent intégralement dans le cockpit historique. La consultation n'est pas une parité fonctionnelle complète ; ne pas basculer le cockpit par défaut avant qualification des écritures sur des fixtures sans effet externe. Les aperçus ne rendent pas de HTML agent dans React.
- CI du tableau de bord précédent verte (48100362328). Aucun nouveau paquet. Tests du contrat et de la navigation ajoutés ; CI et recette navigateur du lot à vérifier.

## Missions et objectifs React — consultation

- GET /api/missions, /api/missions/<kind>/<id>, /api/objectives et /api/activities. Identité composée objectif/commande, filtres historiques, recherche, coûts USD, anomalies, validations, vérification propriétaire et distinction essai. Dossier à quatre sections : tâches et parenté, décisions, dépenses, journal borné à 100 événements. Liens directs par fragment et retour navigateur.
- Objectifs : états, activités, consigne intégrale, progression et accès au dossier. Les créations, pauses, reprises, vérifications, archivages, suppressions et relances restent dans le cockpit existant. Les résultats des tâches sont les extraits bornés par l'API mission ; le détail complet de tâche reste historique.
- Aucun POST, aucun paquet supplémentaire, cache éphémère. CI du Centre de décisions précédente verte (48101924788). Tests de contrats, routage, filtres et parenté ajoutés ; CI et recette navigateur à vérifier.

## Objectifs — premières écritures React

- Création et pause/réactivation depuis React via POST /api/objectives et /api/objectives/<id>, avec cookie même origine, en-tête X-AI-Studio et validation serveur inchangée. Le formulaire compose la consigne historique (résultat, activité, échéance et budget indicatifs, critères), puis affiche le texte exact à confirmer. Le composant Textarea provient du registre shadcn Base UI déjà épinglé.
- TanStack Query : pas de retry, networkMode always (pas de reprise hors ligne), pas de cache optimiste ; invalidation des objectifs, missions, status, agents, tendances, activités et dossiers sur toute issue. Verrou local anti double-clic. Réponse réseau/serveur incertaine : blocage local jusqu'à relecture explicite ; vérifier le cockpit avant toute nouvelle tentative. Pas d'idempotence serveur ajoutée, donc ne pas répéter après rechargement sans vérifier.
- Création possible seulement après chargement des activités et objectifs ; pause/réactivation avec état relu avant confirmation. Les vérifications, archivages, suppressions et approbations sensibles restent historiques. Tests exclusivement sur faux fetch, aucun objectif réel créé. CI précédente 48104793959 verte ; nouvelle CI et recette navigateur à vérifier.

## Missions — vérification et archivage

- Confirmation du résultat, demande de reprise motivée et archivage dans le dossier React. Confirmation humaine avec case explicite, instantané du dossier et relecture GET avant POST sur /api/missions/<kind>/<id>. Une modification détectée invalide la confirmation ; ce contrôle client n'est pas atomique avec le POST. Aucun changement de règles Python.
- Client POST propriétaire partagé avec Objectifs, en-tête X-AI-Studio, aucun retry ni reprise hors ligne, invalidation des vues et traitement distinct des refus métier même avec ok:true. En cas d'issue incertaine, vérifier le dossier avant tout renvoi. Verrou local et mutations en cours visibles dans React ; pas d'idempotence serveur ni de protection entre onglets ajoutée.
- Suppression définitive, sauvegarde préalable et détail complet de tâche restent historiques. Les tests emploient des fixtures et faux fetch sans action réelle. CI Objectifs précédente verte (48106192441), nouvelle CI et recette navigateur à vérifier.

## Centre de décisions — écritures versionnées

- Réponse, validation, refus, correction, édition email, dérogation explicite (sauf autorisation commerciale), résolution d'issue incertaine après vérification. Modes limités aux actions connues, port finance fictive exclu, aucune validation durant une relecture. Le serveur peut demander une nouvelle relecture après édition. Confirmation en page, aucun retry, cache optimiste ou stockage persistant.
- GET /api/approvals ajoute decision_version (empreinte de la ligne complète, y compris champs non exposés). React exige cette version et la renvoie en expected_version ; le serveur la compare dans les verrous existants avant décision/résolution. Ancien cockpit compatible sans précondition. Ce n'est ni un jeton de session, ni une protection d'idempotence, ni une preuve que les aperçus ont été lus. Les règles juridiques et d'autorisation restent inchangées.
- Les états non finaux ou erreurs sont affichés comme tels, même si HTTP indique ok:true. En cas de doute, vérification externe avant nouvelle commande. Tests TS faux fetch et tests Python existants enrichis, CI frontend étendue aux tests ciblés d'autorisation/API ; aucune action externe réelle. CI du lot Missions précédente verte (48108128793). Recette navigateur et CI Python complète restent nécessaires avant bascule.

## CRM réel — premier lot

- Route #/crm, contrôle mode owner (démo refusée), pagination SQL existante par POST action page en lecture, filtres globaux, recherche, tri, contacts actifs/archivés, entreprises et accès aux contacts associés. Tables shadcn et pagination serveur, sans nouvelle dépendance. TanStack Table différé jusqu'à qualification du socle de tableaux ; pas de chargement intégral.
- Création et modification partielle des contacts, tags, archivage, opposition STOP commune et projection historique explicite, création d'entreprise. Confirmation humaine, révisions natives, mutations sans retry ni reprise hors ligne, invalidation des vues liées. Contrats CRM hétérogènes (id/revision/count/ok) validés. Aucune donnée persistée ni envoi. Absence d'opposition ne vaut pas autorisation.
- Rattachement des entreprises, autres champs du profil, édition/archivage entreprises, fusion, historique, import/export, preuves et droits RGPD/retention restent historiques. CRM réel uniquement ; pas de changement backend. Tests faux fetch et CI ciblée CRM existante. CI précédente 48110926005 verte ; nouvelle CI et recette navigateur à vérifier.

## Prospection et pipeline commercial

- Deux routes React supplémentaires. Prospection en lecture seule : compteurs globaux et recherche/filtrage local sur les 500 fiches maximum renvoyées par le serveur, détail et source publique, liens CRM/missions/décisions. Démo exclue. Pas d'envoi ni de mutation de statut.
- Pipeline réel uniquement : Kanban des étapes serveur, filtres, montants en centimes, horizons et taux de devis calculés côté serveur. Création sur email CRM exact, édition, déplacements entre étapes ouvertes par glisser-déposer ou sélecteur, perte motivée après résolution des rappels, création et résolution des rappels. Victoire manuelle interdite. Confirmation, relecture et révisions natives, mutations sans retry ni stockage persistant. Les montants ne sont pas des encaissements.
- Configuration des étapes, cohortes détaillées, historique, liaison des documents restent historiques ; glisser-déposer HTML natif et tableaux shadcn, dnd-kit/TanStack Table différés sans nouveau verrou. Tests faux fetch et pipeline Python réel sur base temporaire. CI précédente 48112681920 verte (38 tests frontend). Nouvelle CI et recette navigateur à vérifier.

## Catalogue, devis et factures — lot 1

- Route réelle #/commercial, catalogue et versions, devis et lignes figées, factures et avoirs, profil légal manquant, états d'envoi, recherche et pagination locale. Factures limitées aux 500 dernières ; aucun montant recalculé en client. PDF de version courante/émis téléchargé via réponse existante, vérification nom et signature, recette navigateur restante.
- Décisions sur offres et devis, création du brouillon de facture finale depuis devis accepté, émission/annulation du brouillon, enregistrement d'un règlement reçu hors application. Confirmation humaine, relecture, révision/digest natifs, pas de retry ni succès optimiste ; aucune action externe. Le serveur conserve ses règles et ses séquences. Relecture client non atomique ; contrôles métier transactionnels existants.
- Création/édition d'offres et devis, options et promotions, qualité détaillée, historiques, acomptes/avoirs/remboursements et préparation des envois restent historiques. Tests faux fetch et CI Python ciblée sans test PDF Chromium. CI précédente 48114390349 verte (43 tests). Aucun nouveau paquet ou changement backend.

## Documents commerciaux — lot 2

- Formulaires création/nouvelle version d'offre, création/modification des devis brouillons, variantes/options/promotions (JSON tarifaire natif pour les offres, choix de lignes pour les devis), contact CRM exact recherché avant confirmation puis relu, opportunité et révisions. Aucun tarif calculé côté client. Acomptes par montant ou pourcentage, avoirs, enregistrement de remboursements déjà effectués, et préparation d'envoi via file de décisions. Pas d'envoi direct ni de paiement. Le serveur vérifie les plafonds, l'immuabilité et les autorisations. Réponses contrôlées, aucun retry, relecture non atomique côté client ; garde-fous transactionnels natifs inchangés.
- Restent historiques : import/duplication, qualité détaillée, historiques et PDF des versions antérieures. JSON des variantes d'offre à améliorer ergonomiquement. CI précédente 48118176885 verte (48 tests). Tests faux fetch et tests Python ciblés acomptes/avoirs sans rendu PDF ni transport réel. Recette navigateur et PDF réelle nécessaires.

## Commandes Stripe

- Route #/sales et dossiers #/sales/<id>. Lecture seule de la base synchronisée (100 dernières ventes), filtre réel par défaut, tests identifiés, recherche, états de livraison, retards et pagination locale. Aucun appel direct à Stripe ni mutation. Les indicateurs ne sont pas globaux et aucun montant multi-devise n'est additionné.
- Dossier : historique même adresse et même mode de paiement fourni par serveur, échanges reçus non attribués avec certitude (50, texte limité à 20 000 caractères), tâches liées (100), satisfaction/notes et accès à mission/décisions/CRM. Identifiants de session Stripe, liens et champs internes écartés. Pas de cache persistant ; gcTime 0, lecture toutes les 15 s uniquement au premier plan, arrêt sur refus de session. Détail individuel des tâches reste historique.
- Tests faux fetch et test Python existant de dossier/isolement ; CI commerciale précédente 48119588953 verte (53 tests frontend). Pas de nouveau paquet, pas de changement backend. Recette navigateur et CI à vérifier.

## Relation client — messagerie et support

- Messagerie réelle en lecture seule : 100 derniers emails, liste/détail, recherche sur expéditeur/objet, états et compteurs locaux. Contenu texte brut, pas de ressources distantes, pas de réponse directe. Contrôle owner via port CRM. Support réel : indicateurs globaux 30 jours, tickets ouverts/fermés/tous (100 par état), conversation et réponses préparées, historique, lien commande/CRM/décisions, aperçu 4 000 caractères natif. Fermeture motivée et réouverture avec confirmation, relecture exacte et révision serveur. Fermeture bloquée côté React pour réponses actives/incertaines ; ne constitue pas un verrou transactionnel sur les messages/approbations ni une annulation d'envoi. Aucun agent lancé par ces actions. Démo et détail individuel des tâches restent historiques. Données éphémères, rafraîchissement 15 s, arrêt refus de session, sans retry. CI Stripe précédente 48122436220 verte. Tests faux fetch et tests Python support avec faux SMTP/IMAP. Recette navigateur restante.

## Marketing réel

- Route #/marketing, 50 campagnes et 200 tags max ; création, édition des brouillons, demande de rédaction à l'agent (tâche pouvant consommer du budget), audience éligible/écartée calculée par serveur, préparation des demandes et annulation confirmées. Suivi par destinataire, historique, compteurs et liens CRM/décisions. Les réponses observées par adresse ne prouvent pas l'attribution à une campagne. Données éphémères, polling 15s au premier plan, aucun retry.
- Relecture exacte du dossier et de l'audience avant écriture ; pas de garantie atomique sur les changements CRM entre relecture et préparation. Une différence de destinataires dans la réponse serveur est signalée. Le serveur conserve ses gardes légales et STOP. Annulation bloquée côté React en cas de rédaction ou décision active en relecture/processing/uncertain/approved ; le port natif refuse uniquement les pending, ne rappelle pas les emails. Aucun campaign_send exposé : validation individuelle via Centre de décisions ; validation par lots et démonstration restent historiques. Tests faux fetch et Python avec SMTP fictif. CI précédente 48123558930 verte (63 tests), recette navigateur restante.

## Finances

- Route #/analyses : recettes annuelles/mensuelles/trimestrielles, livre des recettes hors Stripe et CSV natif, coûts IA par date/agent/mission/activité, budgets actuels, bilan historique par offre et dépenses à vérifier. Graphiques SVG sans styles inline ni nouvelle dépendance. Centimes signés conservés, pas de conversion autonome. Les recettes Stripe EUR réelles excluent les tests ; le serveur ne suit pas les remboursements Stripe. Le rapport historique agrège les devises par offre, et le CA par activité inclut les tests : réserves explicites, distinct du livre des recettes. Module financier isolé laissé natif.
- Réconciliation définitive via port existant, montant USD et recherches saisis explicitement d'après justificatifs (pas de préremplissage), relecture, confirmation, réponse contrôlée, pas de retry, aucune relance automatique. Relecture non atomique ; verrou financier serveur conservé. Tests faux fetch et tests Python ciblés. CI Marketing 48124559227 verte (68 tests). Recette navigateur/CSV à vérifier.

## Documents et journal

- Routes #/files et #/events, lecture seule. Livrables (300), recherche locale, pages de 25, aperçu texte natif (300 000 caractères), téléchargement via pièce jointe serveur (50 Mio), validation défensive des chemins. Bibliothèque : recherche serveur (60), contenu en texte brut sans chargement de ressources ou appel web. Journal : catalogue, filtres agent/type/importance/mission, curseurs exclusifs serveur, 50 événements/page, liens missions. Pas de cache persistant ; pas de polling du journal afin de préserver la consultation. Actualiser revient au début. Identifiants JS sûrs uniquement. Aperçus protégés et tâches unitaires restent historiques. Tests faux fetch et Python sandbox/download/library/journal. CI Finances 48158853186 verte (73 tests). Recette navigateur restante.

## Intégrations et maintenance

- Routes #/integrations et #/maintenance. État de configuration des services, distinction configuration/accès effectif, compteurs voix et chaînes. Diagnostic ElevenLabs par consentement explicite et clic, liste de voix seulement via API existante, sans synthèse, sans retry ni déclenchement automatique. Aucun secret saisi ni champ de clé projeté. Les détails textuels restent ceux du serveur.
- Maintenance en consultation : dernier cycle (pas une preuve d'arrêt), erreurs Stripe/IMAP, dernier événement budget, sauvegarde quotidienne et 30 dernières sauvegardes. Manifeste présent ne signifie pas intégrité vérifiée. Aucune commande de sauvegarde/restauration/suppression depuis le navigateur. Configuration des voix reste historique. Tests faux fetch et tests Python existants sans fournisseur réel. CI précédente 48161486236 verte. Aucun changement backend/dépendance. Recette navigateur restante.

## Paramètres

- Route #/settings. Cinq préférences Zustand locales (menu, vue agents, groupes, compact, quiet) avec restauration des défauts ; ancien état v1 compatible, aucune donnée légale persistée. CSS statique, respect de prefers-reduced-motion. Moteur/plafonds en lecture seule. Profil légal : champs natifs, validation, différence avant/après, POST partiel après relecture, réponse serveur contrôlée. Consignes actives : retrait confirmé après relecture, historique serveur conservé. Pas de retry ni de CAS atomique du profil ; éviter les modifications simultanées depuis plusieurs interfaces. Aucun changement backend/dépendance. Réglages Studio et secrets restent locaux. Tests faux fetch et Python ciblés. CI Intégrations 48162589451 verte. Recette navigateur restante.

## Automation — premier lot

- Route #/automation, catalogue natif de neuf blocs, liste et historique paginés, éditeur React/SVG sélection et déplacement souris/clavier, inspecteur, ports typés et garde cycles, budgets déclaratifs, validation serveur et sauvegarde CAS expected_version. Versions historiques en lecture seule. Simulations pures uniquement, version immuable et clé de requête, contrôle expected_event conservé comme chaîne, aucune relance automatique. Données éphémères, aucun transport réel. Import/export/duplication, supervision globale, planificateur, annuaire, échanges, templates, connecteurs, design et précontrôle restent historiques. React Flow différé pour qualification CSP/lockfile ; pas de nouvelle dépendance. CI Paramètres 48164654512 verte. Tests faux fetch et HTTP natif isolé. Recette navigateur requise (drag, focus et CSP). 

## Ville de l'entreprise

- Route #/city : carte SVG statique historique reconstruite via liste fermée de balises/attributs, sans HTML ni style inline, références SVG locales seules. Quartiers et variantes issus de carte.json, modes carte/activité/supervision, sélection souris et liste accessible, vues ville/bureaux et variantes persistées par API native. États et compteurs agents (5 s), tâches récentes (15 s, 4 par agent puis 4 par pôle), distinction pôles prévus. Aucun appel IA. Pas de garantie atomique sur les préférences carte concurrentes. Animations historiques et chat PDG restent natifs ; recette réelle du SVG, CSP et navigateur à effectuer. Aucun paquet ajouté.
- CI Automation 48166255920 : frontend vert, HTTP strict échoué car test raw utilisait la clé bootstrap et non le cookie propriétaire ; correction du fixture via owner_cookie(), sans modifier l'authentification.

## Studio vidéo — lot 1

- Route #/studio : catalogue projets et médias, création trois formats, renommage, duplication, archivage/désarchivage, historique, undo/redo/restauration, association et import binaire local (256 Mio). Documents v1/v2 préservés intégralement lors des changements, CAS expected_revision et garde provenance natives, confirmation explicite, aucun retry. Métadonnées de licence en consultation, aucun droit implicite. Montage, preview, agent vidéo, réglages, exports, templates, Creative et licences en édition restent natifs ; CSP inchangée (pas de media-src React). Aucun paquet ajouté. CI Ville 48168025620 verte. Tests faux fetch et HTTP Studio isolé. Recette navigateur et média réel restante.

## Studio vidéo — lot 2

- Route #/studio/<id> : panneaux médias/moniteur source/inspecteur, timeline SVG multipiste, tête de lecture et zoom relatif, ajout pistes et clips, déplacement souris ou champs, rognage numérique, scission, retrait, verrou/muet/masqué, undo/redo. Chaque mutation confirmée, document complet et CAS natif ; blocage sur conflit/issue inconnue, relecture obligatoire. Aucun autosave ni rendu. Moniteur source sur clic uniquement via stream propriétaire ; CSP aperçu React media-src 'self', ni blob, ni URL externe, ni changement Creative. Lecture synchronisée, poignées de trim, effets éditables, textes et export restent natifs. Tests faux fetch et HTTP ; fixtures anciennes Studio corrigées pour Origin exact et cookie propriétaire. Recette navigateur requise.

## Studio vidéo — lot 3

- Inspecteur F1 : volume, gain, fondus audio/vidéo, échelle, X/Y, rotation 0/90/180/270, opacité ; bornes et compatibilité natifs, upgrade v2 sans perte, remise aux défauts. Création et modification texte/sous-titres (160 caractères imprimables), CAS existant. Moniteur montage explicite, canvas sans style inline, horloge projet, offsets source, pause sur chargement, erreur/timeout/masquage fenêtre, libération des médias, priorité dernière piste visuelle et six pistes audio max, gain borné. Aucun rendu ni appel externe ; approximation de composition (pas de superposition complète), Creative protégé par stream natif. Recette navigateur requise, notamment audio, codecs et synchronisation. CI lot 2 48186300726 verte. Tests unitaires et effets Python existants.

## Studio vidéo — lot 4

- Panneau export ouvert volontairement, quatre profils CPU natifs, résolution sans agrandissement, précontrôle E1 (10 min, 24 clips actifs, 1 Gio sources), mise en file confirmée avec CAS, lecture toutes les 2 s si travaux actifs, annulation et état autoritaire. Pas de lancement FFmpeg HTTP ni publication. Téléchargement propriétaire MP4 via nouvelle route fermée sur ID d'export terminé, SHA-256, identité descripteur, chemins contrôlés, droits/provenance natifs revérifiés avant transfert, deux slots, pièce jointe no-store. Pas de range ni de reprise de téléchargement, pas de garantie de révocation pendant transfert. Test HTTP fixture binaire, sans FFmpeg réel ; recette navigateur et validation sécurité complète restantes. CI lot 3 48187232178 verte. Aucun paquet ajouté.

## Studio vidéo — lot 5

- Route #/studio/voices, accessible depuis Studio, Intégrations et Paramètres. Présence de configuration, chaînes, fournisseur, voix, état actif et cadence ; modification partielle confirmée après relecture, retour effectif vérifié. Catalogue ElevenLabs sur clic uniquement, filtre francophone, liste OpenAI locale. Essai vocal natif fixe avec confirmation du coût éventuel, cache et BudgetGuard du serveur, audio sans autoplay ; aucune relance, HTTP 400 TTS considéré ambigu. Le blocage après issue inconnue dure la visite ; vérifier les finances avant une nouvelle visite. Pas de CAS atomique de configuration ni de tarif/cache exact exposé, fichier d'essai partagé. Modèles, instructions et intonation avancés restent en config locale ; pas de génération libre ni import de narration automatique. Aucun backend, CSP ou paquet modifié. CI lot 4 48188358280 verte. Tests faux fetch et HTTP TTS simulée ; recette navigateur restante.

## Studio vidéo — lot 6

- Modèles G1 : catalogue, filtres, capture, versions CAS, duplication, paramètres typés, création indépendante, droits déclaratifs et contrôles natifs. Montage assisté H1 local : proposition append, comparaison textuelle avant/après, approbation puis application avec empreinte et révision, rejet, historique. H2 consultable et rejetable, ajustement/application natifs. Creative protégé et simulation accessibles par liens natifs, aucun jeton ni média réservé transféré au cockpit. Archives portables et aperçus comparatifs audiovisuels différés. Pas de nouvelle dépendance ni backend. CI voix 48189524567 verte ; tests faux fetch et API natives isolées, recette navigateur restante.

## Studio vidéo — lot 7

- Demande de publication depuis l'export React, métadonnées et visibilité privée par défaut, confirmation et suivi. API native /api/studio/publication, contrôle du fichier figé, droits, doublons, relecture juridique et décision propriétaire inchangés. Aucun envoi direct, aucun nouveau paquet. CI du commit f3e81ed entièrement verte (48192819036), y compris correction du fixture HTTP H1 et contrôles d'origine/session de publication. Recette navigateur restante.

## Suite

1. Valider la CI et le tableau de bord en navigateur sous CSP ; compléter la parité des vues pilotage.
2. Compléter la parité de l'équipe IA et le socle de navigation/états partagés.
3. Migrer progressivement les autres modules avec des recettes de non-régression.
4. Vérifier la distribution et les parcours métier complets avant toute bascule de l'entrée par défaut.
5. Fusionner uniquement après validation explicite du propriétaire.
