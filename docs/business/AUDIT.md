# Phase A — audit du 30 novembre 2026
Diagnostic accepté par le propriétaire. Base exclusive fa5af3acaec2b3f052a983c94bb463eaa9db0a3b, refonte-ux-ui-v2, CI 46285646408 : 7 jobs réussis (Windows/Linux Python 3.10/3.11/3.13 et Chromium). Main 6feec258. PR 1 à 6 ouvertes en brouillon à la revérification : refonte, ComfyUI, socle, studio, cloud, automatisations. Têtes observées : socle 0308bbde, studio 7b99408a, cloud 530daedd, automatisations 0d2df121, ComfyUI 671a4a72. Aucune fusion. Les têtes parallèles ne sont pas des dépendances intégrées.
## Inventaire statique de la base
- prospects.py : identité email unique, source, statuts, opposition stop, relance unique, recherche. Pas de CRM entreprise/contact indépendant.
- commerce.py : Stripe polling paginé, fenêtres 26 h et paiements différés 14 j, déduplication session, commandes et tâches, IMAP, publication GitHub. Pas de séparation commande/paiement ni de webhooks complets.
- offers.py : brouillon, validation, modification en attente, marge estimée ; catalogue JSON, pas d'instantanés immuables complets.
- outgoing.py : destinataire contrôlé en mode test, pièces figées SHA256 ; mail_watch.py : IMAP IDLE ; email_templates.py : champs bornés et modèles.
- aftercare.py : suivi et satisfaction ; finance_checks.py, activities.py, reports.py : coûts, revenus, estimations mensuelles.
- missions.py : suivi des tâches, chef de projet, vérification humaine ; legal.py : revue et blocage ; quality.py : contrôle mécanique ; seo.py : audit technique ; youtube.py : OAuth, publication validée, état incertain.
- approvals.py : acquisition conditionnelle pending→processing, réconciliation ; db.py : SQLite, migrations additives à l'ouverture ; server.py : HTTP local ; tools/business.py et tools/commerce.py : outils agents. Réutiliser sans moteur parallèle.
- UI : outils/tableau/index_source.html → build.py → HTML généré. Conserver ville, navigation, centre de décisions, mode test et accessibilité.
- Tests existants : test_prospects, test_orders, test_stripe_sync, test_operations, test_permissions, test_server, test_outgoing, test_reports, test_aftercare, test_security, test_simulation. Tests historiques en CI, pas de validation externe réelle.
## Risques
BUS-01 sales confond paiement et commande ; BUS-02 REAL/float en finance ; BUS-03 rowid utilisé comme numéro ; BUS-04 prix historiques incomplets ; BUS-05 lecture puis création tâche concurrente ; BUS-06 email unique comme identité prospect ; BUS-07 commerce.py monolithique ; BUS-08 reset.py supprime validations/tâches/journal après sauvegarde ; BUS-09 test_order utilise une adresse réelle, pas une démo hors réseau ; BUS-10 licence non déclarée et aucun LICENSE identifié. Risques à confirmer par tests, pas d'incident démontré.
R05/R07/R09 et sauvegardes relèvent du socle ; pas de présomption de leur présence dans cette base. Branches signalées non protégées ; aucun paramètre modifié. Pas de données réelles inspectées ni d'audit CVE exhaustif.
