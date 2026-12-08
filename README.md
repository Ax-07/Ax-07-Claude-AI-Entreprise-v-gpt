# AI Enterprise Studio — Command HQ

Application locale qui fait travailler une équipe de 14 agents IA pour une micro-entreprise française : tu fixes des objectifs, les agents planifient et produisent, et **rien ne sort sans ta validation** (emails, paiements, publications, documents envoyés aux clients). Tout tourne sur ton PC : moteur Python, base SQLite, tableau de bord dans le navigateur.

**Documentation :** [état du projet, en clair](docs/ETAT.md) · [feuille de route](docs/FEUILLE_DE_ROUTE.md) · [reprendre le développement](docs/CONTINUITE.md) · [conception](docs/CONCEPTION.md) · [carte de toute la documentation](docs/README.md).

## L'équipe définie dans le code

| Division | Rôles (`ai_studio/agents.py`) |
|---|---|
| Direction (5) | pdg, chef_projet, finance, juridique, rh |
| Division commerciale (3) | marketing, ventes, support |
| Division production (4) | atelier, developpement, video, recherche |
| Tech & Données (2) | data, securite |

Chaque rôle a sa mission, ses outils et son niveau de modèle (économique par défaut, fort pour la direction et la production). Les agents ne font rien d'externe sans ta validation.

## Garde-fous et configuration

Valeurs par défaut dans `ai_studio/config.py` et valeurs de l'exemple versionné `config.example.json` : 20 USD/mois, 0,65 USD/jour, 0,15 USD/tâche (plafond général), 30 recherches web/jour ; 8 étapes par tâche, 30 tâches ouvertes, profondeur 3 par défaut. Les rôles atelier (16 étapes/0,40 USD), développement (24/0,60), vidéo (14/0,40), chef de projet (14/0,25), RH (12/0,20) ont des dérogations explicites de rôle.

Le serveur n'écoute que sur ton PC (127.0.0.1) : lien de connexion à usage unique (120 s), session de 8 h, révoquée à la reconnexion ou à l'arrêt. Une dépense d'IA dont le coût est inconnu bloque la tâche concernée jusqu'à ce que tu saisisses le montant vérifié (Finances).

## Installation (Windows)

1. Installer Python 3.10 ou plus récent (3.11 recommandé) depuis python.org, en cochant « Add Python to PATH », puis cloner ce dépôt.
2. `python -m ai_studio init` crée `config.json` et `.env` (modèle commenté : `.env.example`). Mets au moins une clé de fournisseur d'IA dans `.env` ; Stripe, SMTP, Brave et YouTube se configurent quand tu en as besoin.
3. Fixe aussi une limite de dépense dans la console du fournisseur d'IA, en double sécurité.
4. `pip install cryptography` pour la copie externe chiffrée des sauvegardes et le module Creative ; FFmpeg (`winget install ffmpeg`) pour la vidéo.
5. Essai : `python -m ai_studio serveur`, puis `demarrer.bat` pour le fonctionnement continu.

Pour essayer l'application sans rien de réel, le lanceur de démonstration isolé utilise un profil fictif : voir [DEMONSTRATION.md](docs/DEMONSTRATION.md).

## Utilisation

```
python -m ai_studio agents                          # voir l'équipe
python -m ai_studio objectif "Identifier 3 offres de services numériques rentables pour une micro-entreprise"
python -m ai_studio run --once                      # un seul cycle, pour tester
python -m ai_studio status                          # vue d'ensemble
python -m ai_studio taches                          # liste des tâches
python -m ai_studio voir 3                          # résultat complet de la tâche 3
python -m ai_studio validations                     # actions en attente de ta décision
python -m ai_studio valider 2 -n "OK"               # valider
python -m ai_studio refuser 2 -n "trop tôt"         # refuser
python -m ai_studio couts                           # dépenses détaillées
python -m ai_studio objectifs                       # liste des objectifs
python -m ai_studio archiver 2                      # met l'objectif 2 en pause
python -m ai_studio relancer                        # remet en attente les tâches en échec
python -m ai_studio tache "Rédiger une FAQ" -a support -d "FAQ pour l'offre X"
```

## Tableau de bord

`python -m ai_studio serveur` ouvre le tableau de bord Command HQ sur http://127.0.0.1:8765 (accès protégé : lien à usage unique, session 8 h ; renouveler via `python -m ai_studio lien`), fidèle à la maquette validée : carte isométrique néon (vue ville avec bâtiments au choix A/B/C, vue bureaux), fiche du pôle, indicateurs, **validations en un clic**, performance, fil d'activité, succès, escouade d'agents, file de tâches, pipeline et prochains événements. Le menu latéral, rangé par métier en groupes repliables avec compteurs, ouvre les missions, objectifs, ventes, clients, marketing, studio vidéo, finances, intégrations et paramètres.

La carte est générée par `outils/carte/gen_carte.py` (à relancer seulement si on change le dessin). Tout est lu en direct dans la base, rafraîchi toutes les 5 secondes, et accessible uniquement depuis ton PC.

Pour le fonctionnement 24 h/24 : double-clique sur `demarrer.bat`. Il lance le moteur **et** le tableau de bord (`run --tableau`) et redémarre tout seul en cas d'arrêt.

- `python -m ai_studio demarrage-auto` : le lance automatiquement à chaque ouverture de session Windows (`--retirer` pour annuler).
- Notifications Windows : tu es prévenu dès qu'une validation t'attend, que le budget est atteint ou que le moteur est bloqué. Clique sur la notification pour ouvrir le tableau de bord. Test : `python -m ai_studio notifier-test`.
- Sauvegarde automatique chaque jour dans `data/sauvegardes` (14 jours gardés) : base, livrables, pièces jointes validées et `config.json` (jamais `.env`), avec des empreintes vérifiées à la création. `sauvegardes` pour la liste, `verifier-sauvegarde [NOM]` pour contrôler, `restaurer NOM` pour tout remettre comme à cette date, moteur arrêté (l'état actuel est mis de côté dans `data/archives/`).
- **Copie hors du PC** (recommandé) : indique un dossier dans `config.json`, `"backup": {"external_dir": "C:/Users/toi/OneDrive/Sauvegardes"}` (OneDrive, clé USB, disque réseau). Chaque sauvegarde y est copiée **chiffrée** (AES-256-GCM) avec la phrase secrète `BACKUP_PASSPHRASE` de `.env`, puis relue ; sans phrase secrète, aucune copie n'est faite et l'accueil te le signale. Garde la phrase aussi hors du PC : sans elle, la copie est illisible. Relire une copie : `python -m ai_studio dechiffrer-sauvegarde FICHIER.aesbak`, puis `restaurer NOM`.
Pense à désactiver la mise en veille du PC.

### Activités et sécurité

L'entreprise suit plusieurs activités (services numériques, studio vidéo, e-commerce) : `python -m ai_studio activites`
montre les coûts d'API, les revenus et les tâches de chacune, pour ajuster le budget sur des chiffres réels.
Un objectif se rattache à une activité : `objectif "texte" -a video`.

**Studio vidéo** : l'agent `video` produit des Shorts YouTube (sujet sourcé, storyboard, voix de synthèse, montage
ffmpeg, contrôle qualité). Ils sont publiés seulement après la relecture juridique et ta validation, où tu les regardes
avant. Mise en route : `winget install ffmpeg`, puis `python -m ai_studio video-essai`. Guide complet :
[docs/VIDEO.md](docs/VIDEO.md).

L'agent Cybersécurité vérifie chaque jour la configuration (clés trop puissantes, fichiers sensibles exposés, secrets
recopiés, sauvegardes) et les anomalies, et signale les emails suspects. Les problèmes critiques déclenchent une
notification immédiate, sans coût d'API.

### Offres et commandes

Chaque offre a une fiche (prix, livrable, délai, informations à demander, agent qui produit) : `python -m ai_studio offres`.
Le catalogue de départ est dans `catalogue/offres.json` (Diagnostic SEO local, Site vitrine) : `python -m ai_studio importer-offres` le charge ou le met à jour (les liens de paiement déjà créés sont gardés).
Pour repartir sur une base propre (après une phase d'essais) : arrête le moteur puis `python -m ai_studio repartir-propre --confirmer` (ajoute `--memoire-agents` pour effacer aussi les souvenirs des agents, `--prospects` pour vider le fichier prospects ; les prospects du mode test — tes adresses — sont toujours effacés, les oppositions « STOP » toujours gardées). Une sauvegarde est faite avant.

Relecture juridique avant ta décision : une page publique ou un lien de paiement (`legal_review.actions`) passe d'abord par le Juridique, sans t'être montré (la colonne Validations indique « en relecture juridique »). Avis « ok » → la demande t'arrive avec l'avis. « Corrections » → elle repart à l'agent qui l'a faite, avec les corrections ; il corrige et refait la demande, qui repasse par le Juridique. Après 2 allers-retours (`max_rounds`), ou sans avis au bout de 3 h (`max_wait_hours`), elle t'arrive quand même, avec la mention, et tu tranches.

Après un paiement : si l'offre demande des informations au client, la commande passe « en attente du client » et le Service Client prépare la demande (modèle `demande_informations`, validée par toi) ; le délai promis démarre à la réponse du client (ou quand le chef de projet juge les informations complètes), tout de suite sinon. Avant la livraison, le chef de projet doit relire le fond du livrable (`confirm_content_review` : chiffres, sources, dates, concurrents, conformité à l'offre) ; sa relecture s'affiche dans la validation, à côté du contrôle de forme. `list_offers` indique le statut de validation, le lien de paiement, la marge estimée et la méthode ; `offer_method` permet à tout agent de lire la méthode d'une offre.

Auditeur RH (bâtiment Ressources humaines) : chaque lundi, un dossier chiffré de la semaine est écrit dans `rapports/audit-agents-AAAA-Sxx.md` (par agent : tâches et réussite, fins sans résultat, coût par tâche, outils refusés, délégations refusées, mémoire et bibliothèque consultées, recherches web, doublons, demandes acceptées, refusées, renvoyées ou corrigées par toi ; pilotage des missions ; points d'attention). L'auditeur RH, indépendant du PDG (aucun agent ne peut lui confier de tâche), l'analyse et te fait au plus 3 recommandations. Pour un comportement qui se répète, il propose une consigne permanente pour l'agent concerné : elle arrive dans tes validations avec sa preuve, s'applique à toutes les tâches de cet agent si tu la valides, et se retire dans Paramètres.

Analyse SEO et méthodes de production : l'outil `seo_check` (Atelier, Labo, Ventes, Développement) mesure gratuitement, en Python, l'état technique d'un site (title, meta description, titres, mobile, HTTPS, robots.txt, sitemap, données structurées d'entreprise, téléphones, liens cassés, mentions légales) sur l'accueil et quelques pages, avec un score sur 100 ; l'analyse est enregistrée dans `analyses/` et réutilisée 24 h. Chaque offre peut avoir sa méthode de production dans `catalogue/methodes/<offre>.md` (par exemple `diagnostic-seo-local.md`) : elle est donnée automatiquement au producteur à chaque commande, et tu peux la modifier.

Bilan mensuel : le 1er du mois, le bilan chiffré du mois écoulé est écrit dans `rapports/bilan-AAAA-MM.md` (par offre : ventes, CA, coût d'API réel par commande, marge après Stripe, cotisations et API, délai moyen et retards, satisfaction, prospection et taux de réponse), tu reçois une notification, et Finance ajoute une analyse avec au plus 3 recommandations transmises au PDG. Le mois en cours est visible à tout moment dans Analyses, ou avec `python -m ai_studio bilan [AAAA-MM]`.

Après la livraison : 3 jours après (`aftercare.days`), Support prépare un message de suivi (modèle `suivi_livraison` : remerciement, demande d'avis, lien d'avis si `aftercare.review_url` est renseigné, offre suivante de la fiche d'offre — `next_offer`, ex. Diagnostic SEO → Site vitrine — si le client ne l'a pas déjà achetée). Un seul message, validé par toi. Les retours du client sont enregistrés sur la commande (`record_feedback`, visibles dans la fiche de la mission) ; un client insatisfait déclenche une notification et ne reçoit plus de proposition commerciale.

Validation des offres : une offre proposée par un agent (`save_offer`) arrive dans tes validations avec le calcul de marge (prix − frais Stripe − cotisations − coût d'API : moyenne réelle des commandes livrées, sinon le plafond par mission). Brouillon : ni lien de paiement, ni modèle d'email, ni vente avant ta décision. Modification d'une offre en vente : la version actuelle reste en vente jusqu'à ta décision. Taux réglables dans `config.json` (`offers` : `social_rate` 0,256 = BNC par défaut, 0,212 si services BIC ; `stripe_pct` 0,028 = carte professionnelle ; `min_margin_pct` 50). Les offres importées par toi (`importer-offres`) sont actives directement.

Fichier prospects (menu « Prospects ») : chaque contact de prospection avec son statut (contacté, relancé, a répondu, intéressé, client, refus, ne plus contacter, sans suite, adresse invalide), ses dates et la source publique de son adresse. Ventes doit enregistrer le prospect (`save_prospect`, source obligatoire) avant de lui écrire ; un second premier email, un contact après refus ou « STOP » sont refusés. Une seule relance, déclenchée automatiquement 7 jours après l'envoi sans réponse, puis « sans suite » 7 jours plus tard (`prospects.followup_days`, `prospects.close_after_days`). Les réponses sont reconnues dans la boîte mail (« STOP », refus, réponse → tâche à Ventes). `repartir-propre` conserve ce fichier (les oppositions doivent être gardées).

Rapports livrés en PDF : les agents écrivent le rapport en HTML (contrôle qualité, aperçu) et `deliver_order` le convertit en PDF A4 paginé avec Microsoft Edge ou Google Chrome déjà installé (sans fenêtre). Le client reçoit le PDF, le HTML reste dans le dossier de la commande. Navigateur introuvable : livraison bloquée avec un message ; chemin réglable par `delivery.pdf_browser` dans config.json, `delivery.pdf: false` pour livrer le HTML.

Modèles d'emails : `catalogue/modeles_email.json` (prospection Diagnostic SEO, prospection Site vitrine, relance unique, réponse à un prospect intéressé ; vouvoiement). Les agents remplissent seulement les champs personnalisés ; offre, prix, délai, informations à demander et lien de paiement viennent du catalogue ; un champ manquant, trop long ou « à compléter » est refusé. Tu peux modifier les textes du fichier sans redémarrer.

Pour supprimer une seule mission : bouton « Supprimer » dans sa fiche (tableau des missions, deux clics), ou `python -m ai_studio supprimer-mission ID --confirmer` (`--commande` pour une commande d'essai). Sauvegarde faite avant ; coûts, bibliothèque, mémoire des agents et fichiers conservés ; refusé si un agent y travaille ou pour une commande réellement payée.

Mode test (le temps du développement) : `python -m ai_studio mode-test on ton@adresse.fr` — identité légale fictive dans les emails, envoi possible uniquement vers les adresses données (les tiennes), et le Juridique valide sans condition pour elles. `mode-test` affiche l'état, `mode-test off` le coupe. Redémarre le moteur après un changement.
Pour essayer une offre sans paiement : `python -m ai_studio commande-test "Site vitrine" -e ADRESSE_RÉELLE -i "informations du client"`. La commande suit exactement le parcours d'une vente (mode test) et la livraison t'est envoyée après ta validation.
Chaque paiement devient une commande suivie jusqu'à la livraison : `python -m ai_studio commandes`. Le moteur relance
le PDG tant qu'une commande n'est pas livrée, et te prévient si elle est bloquée ou en retard. `livree N` marque une
commande livrée si tu l'as livrée toi-même.

### Gestion commerciale (Sales Center)

- **Profil légal** (Paramètres) : identité, SIRET, régime de TVA (franchise ou assujetti), type de clientèle, délais, médiateur, CGV. Ces mentions alimentent devis, factures et pages.
- **CRM** : contacts et entreprises réels ; le registre d'opposition (STOP) est commun à toute l'application.
- **Catalogue et devis** : devis numérotés `DEV-000001`, cycle brouillon → validé → accepté ou refusé, PDF.
- **Support client** : chaque email d'un client ouvre un ticket (relié au contact et à la commande) ; l'agent Support prépare la réponse, elle part après ta validation et le ticket se ferme ; délais de première réponse mesurés.
- **Pipeline commercial** : opportunités sur les vrais contacts du CRM ; une opportunité est gagnée quand le devis qui la cite est accepté (perdue s'il est refusé) ; prévisions et taux d'acceptation calculés sur les vraies données.
- **Acomptes** : facture d'acompte depuis un devis accepté, en pourcentage ou en montant, dans la même série FAC ; la facture de solde liste les acomptes réglés et ne demande que le reste.
- **Factures et avoirs** : facture depuis un devis accepté, numéro `FAC-000001` attribué à l'émission (série continue, facture immuable), règlement enregistré, avoirs `AV-000001` totaux ou partiels, remboursement.
- **Envoi au client** : bouton « Envoyer au client » sur un devis, une facture ou un avoir ; l'email part seulement après ta validation dans Décisions, avec le PDF figé.
- **Finances** : chiffre d'affaires du mois (Stripe et factures réglées), bilan par offre, **livre des recettes** en CSV, cotisations URSSAF estimées (`offers.social_rate`) et alerte de seuil de franchise de TVA. La déclaration reste à faire sur autoentrepreneur.urssaf.fr.

- **Marketing** : campagnes email vers les contacts du CRM d'une étiquette ; jamais à un contact opposé ni sans base légale marketing en cours ; texte proposé par l'agent Marketing ou écrit par toi ; chaque email validé (par lots depuis la campagne) ; suivi des envois et des réponses.

Le lanceur de démonstration isolée garde ses écrans fictifs : voir [l'état du projet](docs/ETAT.md).

### Mémoire des agents

Les agents gardent une mémoire partagée. Si une information fausse s'y est glissée :
`python -m ai_studio memoire "mots clés"` pour la retrouver, `oublier ID` pour l'effacer, et
`retenir SUJET "texte"` pour ajouter une consigne qui passe avant tout ce que les agents ont mémorisé.

### Vendre : paiements, emails, site

- **Ventes Stripe** : lues toutes les 10 minutes. Chaque paiement s'affiche dans le tableau de bord, déclenche une notification et une tâche de livraison pour les agents.
- **Boîte Gmail** : avec Gmail dans `SMTP_*` (mot de passe d'application), les nouveaux emails sont lus toutes les 5 minutes, sans être marqués comme lus. Les agents préparent les réponses, que tu valides. Newsletters et envois automatiques sont ignorés.
- **Site** : les agents proposent des pages d'offre ; tu les vois avec « Aperçu de la page » puis tu publies en un clic sur GitHub Pages (`GITHUB_PAGES_REPO`, `GITHUB_TOKEN`). Renseigne `company.legal` dans `config.json` (nom, SIRET, adresse, email) : ces mentions légales sont ajoutées en bas de chaque page.

Le tableau de bord se reconstruit avec `python outils/tableau/build.py` après une modification de `outils/tableau/index_source.html`.

Les livrables des agents sont dans `data/workspace/`, la base de données dans `data/studio.db`.

## Tests

```
python -m outils.ci.ci_socle_tests --expected 825     # socle (nombre attendu : .github/workflows/tests.yml)
python -m outils.ci.ci_modules_tests --strict         # modules intégrés
```

Les tests utilisent un faux modèle : ils ne consomment rien. Le détail (lint, parcours navigateur, exécutable, couverture) est dans [CONTINUITE.md](docs/CONTINUITE.md).

## Structure

```
ai_studio/
  config.py          configuration + chargement du .env
  db.py              base SQLite et migrations (schema_migrations.py)
  llm.py             clients Anthropic/OpenAI, calcul des coûts, garde budgétaire
  agents.py          les 14 rôles (missions, outils, modèle)  ← ajouter un agent ici
  runner.py          exécution d'une tâche par un agent
  orchestrator.py    cycle du moteur : revues du PDG, tâches une par une, pauses budget
  approvals.py       exécution des actions validées (email, Stripe, page, YouTube)
  server.py          API locale et tableau de bord (tables GET_ROUTES / POST_ROUTES)
  tools/             outils des agents (core, business, commerce)
  business/          CRM, devis, factures, avoirs, recettes, profil légal ; démonstrations
  studio/ multimedia/ automation/   montage vidéo, Creative, Automation Center
  backup.py backup_crypto.py        sauvegardes et copie externe chiffrée
  web/               pages servies (index.html est généré depuis outils/tableau/)
tests/               tests du socle ; tests/modules/ : tests des quatre modules (voir tests/README.md)
outils/              tableau (source du tableau de bord), ci, recettes, parcours navigateur,
                     distribution (exécutable), local (démonstration) : voir outils/README.md
requirements/        dépendances épinglées de la CI (lint, Excel, chiffrement, démonstration, navigateur)
catalogue/           chaînes vidéo et méthodes de travail lues par les agents
docs/                documentation (carte : docs/README.md)
```

### Vidéo générée

La génération vidéo par IA passe par Runway (module Creative, en sommeil). Le moteur local « IA locales » et ComfyUI ont été retirés (décisions du 05/12/2026) ; les données existantes de `data/local_ai/` restent incluses dans les sauvegardes.
