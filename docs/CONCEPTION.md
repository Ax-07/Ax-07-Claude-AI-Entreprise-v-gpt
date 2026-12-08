# AI Enterprise Studio — Documentation de conception

_Version du 27/11/2026, mise à jour le 06/12/2026 (équipe, garde-fous, données, API, tests, feuille de route ; pipeline, support et marketing réels). La version en ligne (https://claude.ai/artifact/5HJkzTKdme1Dr48Cui2UPh) a été remise à jour le 06/12/2026 ; en cas d'écart, ce fichier fait foi. État du produit : [ETAT.md](ETAT.md) ; suite du développement : [FEUILLE_DE_ROUTE.md](FEUILLE_DE_ROUTE.md)._

## Sommaire

1. [Vision et objectifs](#1-vision-et-objectifs)
2. [Contexte et contraintes](#2-contexte-et-contraintes)
3. [Principes de conception](#3-principes-de-conception)
4. [Architecture générale](#4-architecture-générale)
5. [L'équipe d'agents](#5-léquipe-dagents)
6. [Catalogue des outils](#6-catalogue-des-outils)
7. [Orchestration](#7-orchestration)
8. [Garde-fous](#8-garde-fous)
9. [Modèle de données](#9-modèle-de-données)
10. [Interface : tableau de bord et API locale](#10-interface--tableau-de-bord-et-api-locale)
11. [Installation et exploitation](#11-installation-et-exploitation)
12. [Tests et qualité](#12-tests-et-qualité)
13. [Feuille de route](#13-feuille-de-route)
14. [Décisions et questions ouvertes](#14-décisions-et-questions-ouvertes)
15. [Glossaire](#15-glossaire)

## 1. Vision et objectifs

AI Enterprise Studio est une entreprise réelle, opérée par une équipe d'agents IA, qui doit générer des revenus avec un minimum d'intervention de son propriétaire.

**Objectifs**

1. Encaisser un premier revenu réel via Stripe, puis un revenu récurrent.
2. Faire tourner l'entreprise 24 h/24 : le propriétaire fixe des objectifs, les agents planifient, exécutent et rendent compte.
3. Rester rentable dès le départ : les dépenses (API, hébergement) sont plafonnées et mesurées en continu.
4. Pouvoir lancer plusieurs activités, dans plusieurs pays, sans se limiter à un secteur.
5. Améliorer le système en continu : les agents mesurent ce qui marche et proposent des améliorations.

**Ce que le produit n'est pas**

- Une simulation ou un jeu : le tableau de bord est gamifié, mais chaque chiffre affiché doit être réel.
- Un système sans contrôle : tout engagement externe (email, paiement, publication, contrat) attend la validation du propriétaire.
- Un générateur de spam ou de contenus trompeurs : la conformité légale est une règle permanente des agents.

## 2. Contexte et contraintes

Le système démarre petit : une micro-entreprise française, 20 $ d'API par mois et un PC personnel allumé en permanence.

| Élément | Situation actuelle | Conséquence pour la conception |
| --- | --- | --- |
| Structure juridique | Micro-entreprise française enregistrée | Activités compatibles avec l'activité déclarée ; franchise de TVA à vérifier selon le chiffre d'affaires |
| Paiements | Compte Stripe existant | Encaissement par liens de paiement Stripe, créés après validation |
| Code | Compte GitHub existant | Dépôt privé, secrets jamais versionnés |
| Nom de domaine | Aucun | À acheter avant toute prospection par email (délivrabilité, crédibilité) |
| Budget API | 20 $ par mois pour la phase de test | Modèle économique par défaut, plafonds stricts par jour et par tâche |
| Hébergement | PC du propriétaire, 24 h/24 | Aucune dépendance serveur ; reprise automatique après redémarrage ; pas de service client critique hébergé sur le PC |
| Activité | Pas encore choisie (piste : services numériques) | Moteur générique ; l'activité est un objectif donné au PDG |
| Temps du propriétaire | À minimiser | Interventions limitées aux validations et aux décisions, en un clic |

Certaines actions restent forcément humaines : création de comptes, engagements légaux, vérifications d'identité des plateformes.

## 3. Principes de conception

Neuf principes guident chaque choix technique ; en cas de conflit, la sécurité et le budget passent avant la vitesse.

1. **Réel avant tout** : aucun chiffre inventé, ni par les agents ni dans le tableau de bord.
2. **Humain dans la boucle pour l'externe** : tout ce qui sort de l'entreprise passe par une validation.
3. **Budget piloté** : chaque appel est chiffré avant et après ; au-delà d'un plafond, le moteur s'arrête seul.
4. **Simplicité** : Python standard, SQLite, zéro dépendance tant que possible ; un seul processus.
5. **Modularité** : ajouter un agent ou un outil = une déclaration, sans toucher au moteur.
6. **Traçabilité** : chaque action, décision et dépense est journalisée et consultable.
7. **Robustesse** : un arrêt brutal ne perd rien ; les tâches interrompues reprennent.
8. **Continuité** : on améliore l'existant au lieu de le réécrire ; les données sont préservées entre versions.
9. **Testé** : chaque fonctionnalité du moteur est couverte par des tests qui ne coûtent rien (faux modèle).

## 4. Architecture générale

Tout tourne dans un seul processus Python sur le PC : l'orchestrateur réveille les agents, chaque appel à l'API passe par le garde-budget, et chaque action externe passe par la file de validation.

![Architecture du moteur v0.1](img/architecture.png)

Le schéma date de la version 0.1 : l'API locale et le tableau de bord, en pointillés, sont en place depuis la phase 3. S'y sont ajoutés les modules intégrés (gestion commerciale, montage vidéo, Creative, Automation Center), décrits dans [CONTINUITE.md](CONTINUITE.md). Les composants correspondent aux fichiers du projet : `orchestrator.py`, `agents.py`, `runner.py`, `llm.py`, `tools/`, `approvals.py` et `db.py`.

## 5. L'équipe d'agents

Quatorze agents répartis en quatre divisions : le PDG et les chefs de projet pilotent, les spécialistes exécutent. Le modèle fort est réservé à la direction et à la production ; les autres rôles utilisent le modèle économique.

**Deux fournisseurs possibles** : Anthropic ou OpenAI, au choix dans `config.json` (`provider`). En mode `auto`, le moteur prend Anthropic si `ANTHROPIC_API_KEY` est présente, sinon OpenAI. Le moteur parle en interne le format d'Anthropic ; le client OpenAI traduit les messages et les appels d'outils vers l'API Chat Completions.

| Niveau | Anthropic | OpenAI |
| --- | --- | --- |
| Économique | Claude Haiku 5.5 | gpt-6-luna |
| Fort | Claude Sonnet 5.5 | gpt-6.1-terra |

| Division | Agent | Modèle | Rôle |
| --- | --- | --- | --- |
| Direction | pdg | Fort | Traduit les objectifs en missions, délègue, arbitre, clôture |
| Direction | chef_projet | Économique | Pilote une mission de bout en bout et distribue le travail |
| Direction | finance | Économique | Revenus, coûts d'API, rentabilité, bilan mensuel |
| Direction | juridique | Fort | Conformité, relecture des pages, liens de paiement et documents avant ta décision |
| Direction | rh | Économique | Audit hebdomadaire du travail des agents |
| Commerciale | marketing | Économique | Positionnement, offres, contenus, textes des campagnes email |
| Commerciale | ventes | Économique | Prospection B2B, propositions, liens de paiement |
| Commerciale | support | Économique | Relation client, tickets, livraison, suivi après livraison |
| Production | atelier | Fort | Livrables clients selon la fiche d'offre |
| Production | developpement | Fort | Sites et outils sur mesure |
| Production | video | Fort | Vidéos des chaînes YouTube |
| Production | recherche | Économique | Marchés, concurrence, sources |
| Tech & Données | data | Économique | Mémoire, mesures, améliorations |
| Tech & Données | securite | Économique | Contrôle quotidien de la configuration et des anomalies |

**Comment un agent est défini** : un nom, un pôle, une mission rédigée, une liste d'outils autorisés, un niveau de modèle (économique ou fort) et l'accès ou non à la recherche web. Le prompt système assemble l'identité de l'entreprise, la mission, la liste de l'équipe et les règles permanentes.

**Règles permanentes communes** : pas de chiffres inventés, estimation de l'effort en coût d'API et en temps de validation du propriétaire (pas en heures humaines), concision (chaque appel coûte), respect du droit français et européen (RGPD, consommation, propriété intellectuelle), validation pour tout engagement externe, livrables écrits dans des fichiers, vérification de la mémoire avant de commencer, fin systématique par un résultat clair.

**Juridique (ajouté le 27/11/2026)** : agent de conformité (CGV, mentions, RGPD, factures). Il relit automatiquement les pages et liens de paiement avant la décision du propriétaire ; son avis s'affiche sur la validation sans la bloquer.

**Studio vidéo (ajouté le 28/11/2026)** : l'agent `video` produit les vidéos des chaînes YouTube de l'entreprise, sur le modèle fort avec la recherche web. Le travail coûteux en raisonnement est confié au modèle : sujet, faits sourcés et storyboard. Tout le reste est fait par du code : vérifications, variété, voix de synthèse au budget réservé, montage ffmpeg sans coût d'IA et contrôle qualité bloquant. La publication suit le circuit habituel : relecture juridique, puis validation du propriétaire, qui regarde la vidéo exacte qui partira. Le détail est dans `docs/VIDEO.md`.

**Atelier (ajouté le 27/11/2026)** : agent de production des livrables clients (modèle fort, 16 étapes, 0,40 $ par tâche au maximum). Il fabrique ce qui est vendu selon la fiche d'offre, puis passe la main au support pour la livraison. Les autres pôles gardent leurs fonctions internes (veille, communication, ventes…).

**Développement (ajouté le 27/11/2026)** : agent `developpement` de la Division production, pour les sites web, applications web et outils sur mesure vendus aux clients (modèle fort, 24 étapes, 0,60 $ par tâche au maximum). Par défaut un site statique HTML/CSS, JavaScript intégré aux pages (Gmail bloque les .js joints, même zippés), code complet dans `livraisons/commande-N/site/` avec un LISEZMOI de mise en ligne ; outil `package_files` (archive .zip, refuse secrets et fichiers bloqués par Gmail, 300 fichiers / 15 Mo max) puis livraison par le support. Une application qui exige serveur, base de données ou abonnement payant remonte au PDG pour arbitrage. Une offre de site se crée avec `save_offer(producer="developpement")`.

## 6. Catalogue des outils

Chaque agent n'accède qu'aux outils de son rôle ; les outils marqués « validation » créent une demande au lieu d'agir. Un outil qui dépend d'une clé absente du `.env` (Stripe, Brave) n'est pas proposé aux agents, pour éviter des appels inutiles.

| Outil | Fonction | Accès | Validation | Coût |
| --- | --- | --- | --- | --- |
| complete_task | Termine la tâche avec un résultat | Tous | Non | — |
| remember / recall | Écrit et cherche dans la mémoire partagée | Tous | Non | — |
| list_tasks / get_task_result | Consulte les tâches et leurs résultats | Tous | Non | — |
| write_file / read_file / list_files | Livrables dans l'espace de travail (bac à sable) ; `append=true` pour écrire un long document en plusieurs parties | Tous | Non | — |
| request_owner_decision | Pose une question au propriétaire | Tous | Réponse attendue | — |
| list_objectives | Lit les objectifs de l'entreprise | Tous | Non | — |
| delegate_task | Crée une tâche pour un autre agent | Tous (profondeur max. 3) | Non | — |
| set_objective_status | Clôture ou met en pause un objectif | pdg | Non | — |
| brave_search (principal) / web_search Anthropic (secours, fournisseur Anthropic uniquement) | Recherche web avec sources | recherche, marketing, ventes | Non | Brave 0,005 $ par requête (crédits offerts) ; Anthropic 0,01 $ ; 30 par jour au total |
| fetch_url | Lit le texte d'une page publique | recherche, marketing, ventes | Non | Tokens uniquement |
| send_email | Prépare un email, envoyé en SMTP après accord | ventes, support | Oui | — |
| propose_payment_link | Propose un lien de paiement Stripe | ventes, finance | Oui | — |
| stripe_balance / stripe_recent_payments | Lit le solde et les paiements | finance | Non | — |
| budget_status / company_stats | Dépenses et statistiques internes | pdg, data, finance | Non | — |
| send_email (in_reply_to, attachment) | Réponse dans le fil d'un email reçu, pièce jointe de l'espace de travail (10 Mo max.) | ventes, support | Oui | — |
| list_inbox / read_email | Emails reçus ; contenu délimité comme donnée externe | ventes, support (pdg : liste) | Non | — |
| list_sales | Ventes encaissées et chiffre du mois (sans appel Stripe) | pdg, marketing, ventes, support, finance | Non | — |
| save_offer / list_offers | Catalogue d'offres : prix, livrable, délai, infos client, agent producteur | pdg, marketing, ventes, finance (lecture : tous les producteurs) | Non | — |
| list_orders / set_order_status | Commandes payées, état de livraison, fichiers liés | pdg, support, producteurs | Non | — |
| deliver_order | Email de livraison avec le livrable ; la validation marque la commande livrée | support | Oui | — |
| propose_campaign_text | Propose l'objet et le texte d'une campagne email du propriétaire (sur la tâche de la campagne seulement) | marketing | Non (aucun envoi) | — |
| propose_page | Publication d'une page HTML sur GitHub Pages (pied de page légal ajouté, ni script ni formulaire) | marketing, ventes | Oui (aperçu) | — |

**Boucle commerciale automatique (sans coût d'API)** : à chaque cycle, le moteur lit les sessions de paiement Stripe (toutes les 10 min) et la boîte Gmail en IMAP lecture seule (toutes les 5 min). Une vente payée crée une tâche de livraison prioritaire pour le PDG et une notification ; un email reçu (hors newsletters, envois automatiques et nos propres messages) crée une tâche de réponse pour l'agent ventes (si on lui avait écrit) ou support, dans la limite de 10 par jour ; un message confié au support ouvre ou complète un ticket, fermé quand la réponse validée part. Au premier passage, l'historique Stripe de 30 jours est importé sans tâche, et l'historique de la boîte n'est pas traité.

**Hors outils des agents** : CRM, pipeline (une opportunité est gagnée quand son devis est accepté), devis, factures avec acomptes, avoirs, livre des recettes, tickets du support et campagnes marketing sont gérés par toi dans le tableau de bord, avec tout envoi au client par la file de validation. Une campagne ne retient que les contacts sans opposition et avec une base légale marketing en cours ; elle crée une demande d'envoi par destinataire. **Outils prévus** : publication sur les réseaux, recherche d'entreprises via des sources publiques (annuaire des entreprises de l'État).

### Recherche web : Brave Search API en priorité

Brave devient le moteur de recherche principal des agents : il coûte deux fois moins cher par requête et ses crédits mensuels gratuits couvrent notre volume de test. La recherche web d'Anthropic reste en secours, uniquement quand le fournisseur est Anthropic et que `BRAVE_API_KEY` est absente ; avec OpenAI sans clé Brave, les agents n'ont que `fetch_url`.

| Critère | Brave Search API | Recherche web Anthropic |
| --- | --- | --- |
| Prix | 5 $ pour 1 000 requêtes, avec 5 $ de crédits offerts chaque mois ([Brave](https://brave.com/search/api)) | 10 $ pour 1 000 recherches |
| Coût en tokens | Nous choisissons le nombre de résultats et la longueur des extraits envoyés au modèle | Les résultats sont facturés en tokens d'entrée, dans le tour et les suivants |
| Volume prévu (30 par jour, environ 900 par mois) | Environ 4,50 $, couverts par les 5 $ de crédits offerts | Environ 9 $ plus les tokens |
| Intégration | Outil local `brave_search` : appel HTTP, clé `BRAVE_API_KEY` dans `.env` | Outil serveur, aucune clé supplémentaire |
| Rôle prévu | Principal | Secours si Brave est indisponible ou sans clé |

Une carte bancaire est demandée à l'inscription chez Brave ; le plafond `web_searches_per_day` s'applique aux deux moteurs.

### n8n : couche d'intégrations, pas cerveau des agents

n8n sert à brancher les applications externes ; la planification et les décisions restent dans le moteur Python, pour garder un seul endroit où s'appliquent budget, validations et journal.

- **Ce que n8n apporte** : plus de 400 connecteurs (messagerie, réseaux sociaux, tableurs, CRM), des déclencheurs (webhook Stripe, nouvel email) et une édition auto-hébergée gratuite, sans limite d'exécutions, sous licence Sustainable Use (usage interne à l'entreprise autorisé).
- **Ce qu'il coûte** : Node.js ou Docker à installer et maintenir sur le PC, et une seconde application à surveiller.
- **Comment les deux se parlent** :
    1. Les agents appellent un workflow n8n via un outil `run_workflow` (webhook local). Un workflow qui agit vers l'extérieur passe par la file de validation.
    2. n8n envoie des événements au moteur via l'API locale : paiement reçu, email entrant, formulaire rempli. Chaque événement devient une tâche pour l'agent concerné.
- **Quand l'ajouter** : phase 4 (« Prêt à vendre »), quand les premières intégrations deviennent nécessaires (boîte mail, publication de contenus, webhooks Stripe). Avant, le moteur seul suffit.

## 7. Orchestration

Le propriétaire donne des objectifs, le PDG les transforme en tâches, et le moteur exécute jusqu'à 3 tâches par cycle de 60 secondes, par ordre de priorité.

![Cycle de vie d'une tâche](img/cycle-de-vie-taches.png)

**Déroulement d'un cycle**

1. Contrôle du budget du jour et du mois : s'il est atteint, le moteur se met en pause.
2. Revue des objectifs actifs : une tâche « Revue de l'objectif » est créée pour le PDG si la dernière date de plus de 3 h et qu'aucune n'est en cours.
3. Exécution : la tâche la plus prioritaire est confiée à son agent, puis la suivante, jusqu'à 3 tâches.

**Déroulement d'une tâche** : l'agent reçoit un briefing (titre, description, tâche parente, objectif, souvenirs utiles), puis alterne réflexion et appels d'outils jusqu'à `complete_task`, dans la limite de 8 étapes. À chaque étape, tout l'historique est renvoyé au modèle : les résultats d'outils anciens (pages lues, résultats de recherche) sont donc raccourcis, seuls les 2 derniers restent entiers. Lors du premier test réel, l'agent Recherche avait lu 428 000 tokens pour en écrire 18 000. Une surcharge du fournisseur (HTTP 529) est retentée deux fois ; les autres erreurs ne sont jamais rejouées automatiquement. Au redémarrage, une tâche restée « en cours » est bloquée (ses effets sont à vérifier) et attend une relance explicite du propriétaire.

## 8. Garde-fous

Quatre familles de protections encadrent les agents : budget, validations, sécurité technique et conformité légale.

**Budget** (valeurs par défaut, modifiables dans `config.json`)

| Plafond | Valeur | Effet quand il est atteint |
| --- | --- | --- |
| Mensuel | 20 $ | Moteur en pause jusqu'au mois suivant |
| Journalier | 0,65 $ | Moteur en pause jusqu'au lendemain |
| Par tâche | 0,15 $ | Tâche close avec un résultat partiel |
| Recherches web | 30 par jour | Outil retiré aux agents pour la journée |
| Étapes par tâche | 8 | L'agent est sommé de conclure |
| Tâches ouvertes | 30 | Toute nouvelle délégation est refusée |

Le coût maximal de chaque appel est **réservé avant l'appel** sous tous les plafonds (mois, jour, tâche, mission), puis réglé sur les tokens réellement facturés, cache et recherches web compris. Si l'issue d'un appel est inconnue (coupure, réponse sans usage), la dépense est marquée incertaine : la tâche reste bloquée jusqu'à ce que tu saisisses le montant vérifié (écran Finances). Une limite de dépense est aussi fixée dans la console du fournisseur (OpenAI ou Anthropic), en double sécurité.

**Validations du propriétaire** : emails, liens de paiement et décisions passent par une file d'attente. Après décision, l'action validée est exécutée et l'agent demandeur reçoit une tâche de suite.

**Sécurité technique**

- Secrets uniquement dans `.env` (clés API, Stripe, SMTP), jamais dans le code ni sur GitHub.
- Clé Stripe restreinte : lecture du solde et des paiements, création de prix et de liens de paiement, rien d'autre.
- Fichiers des agents confinés à `data/workspace/` ; la lecture web refuse les adresses privées et locales.
- Un outil en erreur renvoie un message à l'agent sans arrêter le moteur.
- Le contenu web lu par les agents est traité comme une donnée, jamais comme une instruction (risque d'injection) ; une tâche qui en a lu transmet ce marquage aux tâches qu'elle crée.
- Sauvegarde quotidienne vérifiée ; copie hors du PC chiffrée (AES-256-GCM, phrase secrète dans `.env`, ADR-018).
- Registre d'opposition (STOP) commun à la prospection, au CRM, aux campagnes marketing et aux envois ; revérifié au moment même de chaque envoi.

**Conformité légale**

- Prospection uniquement B2B, liée à l'activité du destinataire, avec un moyen simple de refuser les messages suivants (RGPD, recommandations CNIL).
- Campagnes marketing réservées aux contacts dont la base légale (consentement ou intérêt légitime) est enregistrée et en cours.
- Limite de 20 brouillons d'emails par jour pour les agents ; 100 destinataires par campagne au plus.
- Pas de faux avis, pas d'usurpation, respect de la propriété intellectuelle.
- Mentions légales, CGV et factures conformes au statut de micro-entrepreneur avant la première vente.

## 9. Modèle de données

Toutes les données de base tiennent dans un seul fichier SQLite, `data/studio.db`, en mode WAL pour supporter le moteur et la ligne de commande en même temps ; les modules (Automation, montage, Creative) ont leurs propres bases, sauvegardées avec elle.

| Table | Contenu | Champs clés |
| --- | --- | --- |
| objectives | Objectifs fixés par le propriétaire | text, status (active, done, paused), last_review_at |
| tasks | Missions confiées aux agents | title, description, agent, status, priority (1 à 5), parent_id, objective_id, created_by, depth, attempts, result, cost_usd |
| memory | Mémoire partagée de l'entreprise | agent, topic, content, shared |
| costs | Chaque appel API facturé | day, month, agent, task_id, model, input_tokens, output_tokens, web_searches, usd |
| approvals | File de validation du propriétaire | agent, task_id, action, payload (JSON), reason, status, result |
| events | Journal de toutes les actions | ts, agent, kind, message, task_id |
| sales | Paiements Stripe encaissés | id (session Stripe), amount, currency, customer_email, product, livemode, task_id (livraison) |
| offers | Catalogue d'offres | name, price_eur, deliverable, delay_hours, required_info, producer, payment_link_id |
| inbox | Emails reçus | uid, message_id, from_addr, subject, body, status, reason, task_id, ticket_id |

**États d'une tâche** : pending, running, done, failed, blocked. **États d'une validation** : pending, review, processing, uncertain, approved, rejected, executed, error.

**Tables ajoutées depuis** (migrations versionnées dans `schema_migrations.py`, sans perte de données) : `activities`, `prospects`, `agent_rules`, `task_dependencies`, `chat`, `chat_threads`, `web_cache`, `videos`, `medias`, `kv` ; budget (`budget_reservations`, `budget_operations`, `budget_search_reservations`) ; registre d'opposition (`crm_suppressions`, `crm_aliases`, `crm_identity_edges`, v4) ; support (`support_tickets`, `support_ticket_events`, colonne `inbox.ticket_id`, v5) ; campagnes marketing (`marketing_campaigns`, `marketing_campaign_recipients`, `marketing_campaign_events`, v6) ; et, à la première utilisation des écrans, le CRM, le pipeline (`crm_opportunities` et tables `crm_pipeline_*`), les devis, les factures et acomptes (`crm_invoices`, `crm_invoice_history`) et les avoirs (`crm_credit_notes`).

## 10. Interface : tableau de bord et API locale

Le tableau de bord Command HQ est branché sur le moteur par une API locale ; la ligne de commande reste disponible.

**Maquette** : [Command HQ](https://claude.ai/artifact/CvRpS2tPDf75zQ9GG3chXB) — menu latéral (niveau du HQ, XP, progression globale), tuiles d'indicateurs, carte isométrique avec vue ville et vue bureaux, fiche du pôle, fil d'activité, succès, cartes d'agents, file de tâches, pipeline de revenus.

**Menu latéral** (06/12/2026) : six groupes par métier, repliables (choix mémorisé dans le navigateur) — Pilotage, Ventes, Clients, Marketing et contenus, Finances, Système — avec des compteurs d'attente sur le Centre de décisions, la Messagerie et le Support client.

**Correspondance des écrans avec les données**

| Élément du tableau de bord | Source réelle |
| --- | --- |
| Tuiles Agents actifs, Tâches en cours, Tâches terminées | tasks |
| Tuile Budget API, Trésorerie | costs + plafonds de config.json |
| Tuile Revenus du mois | ventes Stripe et factures réglées |
| Fil d'activité | events |
| Cartes d'agents et statuts | tâche en cours de chaque agent |
| Fiche du pôle | tâches et mémoire de l'agent du pôle |
| Succès, niveau du HQ, XP | calculés à partir des tâches terminées et des revenus |
| Centre de décisions (Valider / Refuser) | approvals |
| Ventes : Contacts (CRM), Pipeline, Devis et factures, Commandes Stripe | CRM, opportunités, devis, factures et avoirs, ventes Stripe |
| Clients : Messagerie, Support client ; Marketing | emails reçus, tickets du support, campagnes email |

**API locale** : un serveur HTTP Python standard sur `http://127.0.0.1:8765`, accessible uniquement depuis le PC. Le serveur (`ai_studio/server.py`) sert aussi la page du tableau de bord (`ai_studio/web/index.html`). Lancement : `python -m ai_studio serveur`, ou `run --tableau` pour le moteur et le tableau de bord ensemble.

Sécurité : écoute sur 127.0.0.1 uniquement ; en-tête Host limité à 127.0.0.1 ou localhost (contre le DNS rebinding) ; lien d'accès à usage unique et session de 8 h ; toute requête POST exige l'en-tête `X-AI-Studio: 1` et l'en-tête Origin exact (contre les requêtes forgées) ; en-têtes CSP et anti-iframe ; textes des agents affichés sans jamais être interprétés comme du HTML ; fichiers limités à l'espace de travail.

Les routes sont déclarées dans deux tables de `server.py` : `GET_ROUTES` (42 routes de lecture : état, agents, tâches, validations, missions, finances, fichiers, vidéo, CRM…) et `POST_ROUTES` (23 routes d'action, dont CRM, devis et factures, pipeline, support et marketing). Leurs gestionnaires sont rangés par domaine dans `ai_studio/api/` (pilotage, ventes, business, fichiers, journal, décisions, vidéo, discussions) ; `server.py` garde le serveur HTTP, les gardes et les tables. Les modules (montage `studio-edit`, Creative, Automation, démonstration) ont leurs propres ports, vérifiés avant les tables.

**Ligne de commande** : `python -m ai_studio` avec init, objectif, tache, run, status, validations, valider, refuser, taches, voir, journal, couts, agents.

## 11. Installation et exploitation

L'installation prend une dizaine de minutes sur Windows et ne demande que Python 3.10 ou plus récent.

**Installation**

1. Installer Python depuis python.org en cochant « Add Python to PATH ».
2. Cloner le dépôt : `git clone https://github.com/Ax-07/Ax-07-Claude-AI-Entreprise-v-gpt.git`.
3. Lancer `python -m ai_studio init` : création de `config.json` et `.env`.
4. Coller une clé de fournisseur (`OPENAI_API_KEY` ou `ANTHROPIC_API_KEY`) et `BRAVE_API_KEY` dans `.env` ; ajouter la clé Stripe restreinte et le SMTP quand ils sont prêts.
5. Fixer une limite de dépense mensuelle dans la console du fournisseur.
6. Tester avec `python -m ai_studio run --once`, puis lancer `demarrer.bat` pour le fonctionnement continu.

**Exploitation au quotidien (objectif : moins de 10 minutes par jour)**

- Consulter le tableau de bord ou `status`.
- Traiter les validations en attente.
- Ajuster les objectifs si besoin.

**Fichiers à sauvegarder** : `.env` (jamais inclus dans les sauvegardes automatiques). Le reste (base, livrables, pièces validées, `config.json`, stores des modules) est sauvegardé chaque jour et vérifié ; copie externe chiffrée si `backup.external_dir` est renseigné. Une planification Automation prête est sauvegardée en pause : après une restauration, elle ne repart que sur ta reprise.

**Prérequis du PC** : mise en veille désactivée, connexion internet stable, redémarrage automatique du moteur au démarrage de Windows (Planificateur de tâches, à configurer).

**En cas de problème** : `run --once` affiche l'erreur ; `journal` montre les dernières actions. Une erreur temporaire (surcharge, réseau) est retentée au cycle suivant, puis la tâche passe en échec. Une erreur de configuration (requête refusée, clé, modèle) arrête le cycle sans toucher aux tâches, qui restent en attente ; en continu, le moteur réessaie toutes les 10 minutes. `relancer` remet les tâches en échec en attente, `archiver` met un objectif en pause.

**OpenAI et raisonnement** : avec Chat Completions, les modèles à raisonnement refusent les outils si le raisonnement est actif. Le moteur envoie `reasoning_effort: "none"` (réglable dans `config.json`, section `openai`) et retire le paramètre automatiquement pour les modèles qui ne le connaissent pas.

## 12. Tests et qualité

Les tests n'appellent jamais l'API : un faux modèle rejoue des réponses au format exact de l'API. Au 08/12/2026 : 817 tests du socle, 433 tests des modules et les recettes natives, exécutés à chaque PR sous Windows (Python 3.11, celle du PC du propriétaire) et Linux (Python 3.10 et 3.13), avec le lint Pyflakes, deux parcours navigateur réels et la recette de l'exécutable de bureau. La couverture des lignes de `ai_studio/`, recettes natives comprises, est mesurée en CI (seuils : 78 % au total, 70 % pour `studio/`). Commandes et procédures : [CONTINUITE.md](CONTINUITE.md).

**Règles qualité** : tout nouvel outil ou agent arrive avec son test ; les tests passent avant chaque livraison ; le premier lancement réel de chaque version est fait avec `run --once` et un objectif simple.

**Qualité des agents** : l'agent data suivra le taux de tâches réussies, le coût moyen par tâche et le taux de validations acceptées, pour ajuster les prompts.

## 13. Feuille de route

Au 06/12/2026, les lots 1 à 6 sont faits et le montage vidéo attend une refonte de son interface. La feuille de route initiale en six phases a été suivie jusqu'à la boucle commerciale complète ; la suite, en lots ordonnés avec leur critère de fin, est tenue dans [FEUILLE_DE_ROUTE.md](FEUILLE_DE_ROUTE.md).

| Lot | Contenu | État |
| --- | --- | --- |
| 1 | CI fiable | Fait |
| 2 | Acomptes sur devis (pourcentage ou montant), facture de solde | Fait |
| 3 | Retrait de la facturation de démonstration | Fait |
| 4 | Pipeline commercial réel (opportunité gagnée = devis accepté) | Fait |
| 5 | Support client réel (tickets depuis la boîte mail) | Fait |
| 6 | Marketing réel (campagnes email vers le CRM) | Fait |
| 7 | Montage vidéo : rendu automatique, tests du studio | Reporté (interface à revoir) |
| 8 | Facture électronique en émission | Avant le 01/09/2027 |
| 9 | Vidéo par API avec Runway | À décider |
| 10 | Dette technique | En continu |

## 14. Décisions et questions ouvertes

**Décisions prises** (fondatrices ; les décisions suivantes, ADR-001 à ADR-020, sont dans [socle/DECISIONS.md](socle/DECISIONS.md))

| Décision | Raison |
| --- | --- |
| Python standard, sans dépendance | Installation simple sur le PC, maintenance légère |
| SQLite comme base unique | Un fichier, zéro serveur, suffisant pour un seul PC |
| Modèle économique par défaut, modèle fort pour le PDG | Coût faible pour l'exécution, meilleur raisonnement pour la planification |
| Deux fournisseurs (Anthropic, OpenAI), choix automatique selon les clés | Tests avec les crédits OpenAI existants, pas de dépendance à un seul fournisseur |
| Appels HTTP directs aux API (Claude, OpenAI, Brave) | Pas de SDK à installer, contrôle total des coûts |
| Brave Search API comme recherche web principale | Deux fois moins cher par requête, crédits mensuels offerts, extraits maîtrisés ; Anthropic en secours |
| n8n comme couche d'intégrations, à partir de la phase 4 (remplacé : Automation Center intégré, en simulation) | Centaines de connecteurs gratuits en auto-hébergé ; le moteur Python garde budget, validations et journal |
| Validation obligatoire pour tout engagement externe | Risque légal et réputationnel trop élevé pour une autonomie totale |
| Tableau de bord style néon isométrique gamifié | Choix du propriétaire, maquette validée |
| Construire l'équipe d'agents avant de choisir l'activité | Choix du propriétaire |

**Questions ouvertes**

- [x] Première activité : services numériques (catalogue de départ : Diagnostic SEO local, Site vitrine), plus le studio vidéo.
- [ ] Quel nom de domaine et quelle adresse email professionnelle ?
- [ ] L'activité déclarée de la micro-entreprise couvre-t-elle les services et abonnements envisagés ?
- [ ] Le tableau de bord tourne-t-il dans le navigateur du PC uniquement, ou faut-il un accès depuis le téléphone ?
- [ ] Faut-il passer à un petit serveur cloud quand un service client devra rester disponible 24 h/24 ?
- [ ] Jusqu'à quel montant décider d'augmenter le budget API une fois les premiers revenus encaissés ?
- [x] n8n : non retenu pour l'instant (Automation Center intégré).
- [ ] Quelle plateforme agréée pour la facturation électronique (réception obligatoire depuis le 01/09/2026, émission au 01/09/2027) ?

## 15. Glossaire

| Terme | Définition |
| --- | --- |
| Agent | Instance du modèle Claude avec un rôle, une mission et des outils autorisés |
| Objectif | But fixé par le propriétaire, pris en charge par le PDG |
| Tâche | Mission précise confiée à un agent, avec un résultat attendu |
| Délégation | Création d'une tâche par un agent pour un autre agent |
| Revue d'objectif | Tâche périodique du PDG qui fait le point et lance les prochaines actions |
| Cycle | Passage du moteur : contrôle du budget, revues, exécution de tâches (toutes les 60 s) |
| Validation | Action en attente de l'accord du propriétaire avant exécution |
| Mémoire partagée | Informations durables accessibles à tous les agents |
| Espace de travail | Dossier `data/workspace/` où les agents écrivent leurs livrables |
| Plafond | Limite de dépense (mois, jour, tâche) ou d'usage (recherches, étapes) |
| Token | Unité de texte facturée par l'API, en entrée et en sortie |
| Outil serveur | Outil exécuté par Anthropic, comme la recherche web, facturé à l'usage |
| Pôle | Zone du tableau de bord correspondant à un agent |
