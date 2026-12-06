# Command HQ V2 — premier lot

Objectif : conserver la ville et les parcours métier, rendre les décisions prioritaires et les pages lisibles.

- Navigation par pages et historique du navigateur, retour contextuel dans les détails ; menu mobile.
- Bandeau de décisions, mode test, plafonds, dernière actualisation, CA hors test et résultat vérifié.
- Centre de décisions filtrable ; statut d'exécution renvoyé par l'API ; confirmation des incidents.
- Sélecteur de pôle et zoom, réduction des animations, clavier et focus de modale.
- Graphique des tâches et détail quotidien distinct ; source HTML resynchronisée et test de non-régression.

## Validation

`python outils/tableau/build.py` puis `python -m unittest discover -s tests -v`.
Vérifier dans un navigateur avec une base fictive : navigation rapide, retour, filtrage, validations, état incertain, affichage 375/768/1440 px, clavier, carte, captures du studio vidéo. Aucun service externe réel nécessaire.

## Suite

Fiches agents et missions enrichies, CRM, Studio vidéo autonome, explorateur de livrables, paramètres éditables et maintenance, métriques commerciales et XP basés sur la valeur, tests navigateur. Les changements du moteur et des permissions restent hors de ce premier lot. Les notes UX de l'audit ne sont pas toutes réalisées.

## Deuxième lot

- Fiches agents (mission, modèle, droits du rôle, coûts, tâches, règles RH), commandes avec filtres et recherche, dossiers avec échéance et montant.
- Studio vidéo et médiathèque en lecture seule, avec aperçus authentifiés existants et décisions humaines conservées.
- Maintenance en lecture seule (sauvegardes et état du moteur), recherche des livrables et distinction des fichiers binaires.
- Protection contre les réponses GET d'anciens écrans lors d'un changement de navigation.

La configuration des voix, des chaînes et des budgets, le téléchargement sécurisé des fichiers binaires, la refonte XP, les véritables étapes métier et les tests navigateur restent à faire.

### Compléments du lot 2

Équipe IA en page dédiée (cartes/tableau, recherche et état), ville accessible séparément. Téléchargements des fichiers de l’espace de travail en pièce jointe forcée (50 Mo maximum, session propriétaire obligatoire) et aperçus texte bornés. Tests API ajoutés. L'état réel du navigateur reste à vérifier.

## Lot 3 — Supervision et mesures

- Modes de carte immersion, activité et supervision (blocages et décisions), sans inventer de flux de travail. Personnalisation repliée et sélection au clavier.
- Score XP recalculé sur résultats vérifiés, objectifs acceptés, clients réels identifiés, livraisons à l'heure et avis positifs. Le niveau peut baisser après correction ou suppression ; aucun impact sur les permissions. Aucun XP pour l'envoi d'emails ou la multiplication de tâches non vérifiées.
- Trois graphiques séparés avec tableau, taux vérifié et cohorte commerciale par date de premier contact, rapprochement par email des paiements réels. La conversion observée n'est pas une attribution causale ; les réponses et les achats ne sont pas forcément séquentiels.
- Création d'objectif guidée : délai et budget indicatifs inclus dans le texte, pas de nouveaux plafonds techniques. Préférences locales compactes et réduction des animations ; les budgets moteur restent dans config.json.
- Correction du test de session absente (HTTP 401), exclusion des paiements test du CA par mission.

### Tests navigateur automatisés

Le job Chromium ouvre le vrai serveur local avec une base temporaire fictive, vérifie la carte, l'équipe IA, le retour contextuel, une décision sans action externe, le téléchargement, les écrans métier et la création d'objectif. Captures 1440/768/375 px enregistrées comme artefacts GitHub Actions. Il ne lance pas le moteur, bloque les requêtes externes et n'utilise aucune donnée réelle. Playwright est une dépendance de test seulement. Les budgets techniques restent modifiables uniquement dans la configuration locale, après redémarrage.

## Lot 4 — Dossiers et validation

- Dossiers commandes et historique par email, mode réel/test isolé, emails entrants et tâches rattachées ; les emails sont associés à l'adresse, pas nécessairement à la commande.
- Dossiers missions : onglets tâches, historique des décisions, dépenses et journal ; accès direct aux anciennes missions hors de la limite des 60 dernières commandes.
- Prospection : recherche, fiche et notes, sans nouvelle capacité d'envoi. Sources HTTP(S) uniquement.
- CA/marge des essais dans des champs de simulation séparés, test de non-régression pour les deux modes ; résultats financiers clairement estimés.
- Le premier test navigateur (run 46269658911) a réussi ; un ancien test attendait la marge fictive sous la clé réservée aux revenus réels. Correction et nouvelles vérifications nécessaires.

## Lot 5 — Vérification visuelle et livraison candidate

Les sept jobs du run [46270167304](https://github.com/Ax-07/Ax-07-Claude-AI-Entreprise-v-gpt/actions/runs/46270167304) ont réussi. Les trois captures de ce run ont été examinées : le menu fermé occupait 230 px en hauteur sur téléphone, le budget se retrouvait seul sur une ligne à 1440 px, et la barre latérale réduisait excessivement la zone utile sur tablette. Correction : grille KPI régulière, navigation compacte jusqu'à 1020 px, états prioritaires plus explicites. Les nouveaux tests vérifient la taille du menu, l'absence de débordement horizontal et la largeur homogène des KPI, et produisent des captures sans toast précédent.

La file prioritaire interroge maintenant les tâches ouvertes directement, et les échecs d'actualisation sont visibles. Les paramètres financiers restent hors édition web. Les validations de l'agent, la livraison des commandes et les actions externes demeurent soumises aux contrôles du moteur existant.

### Essai local sans activité réelle

Sur Windows, dans **un nouveau dossier**, sans copier `.env` ni `data/` du projet d'origine :

```powershell
git clone --branch refonte-ux-ui-v2 --single-branch https://github.com/Ax-07/Ax-07-Claude-AI-Entreprise-v-gpt.git Command-HQ-V2
cd Command-HQ-V2
python -m ai_studio init
python -m ai_studio serveur
```

Utiliser le lien local d'accès ouvert par le programme. Ne pas lancer `demarrer.bat` ou `run` pour un essai visuel : ils démarrent le moteur. Si le port 8765 est occupé, arrêter le serveur local concurrent ou consulter `python -m ai_studio serveur --help`. Pour une démo alimentée de données fictives : installer Playwright puis lancer `python -m outils.tableau.smoke_browser` (instructions en tête du fichier). Les captures sont sous `artifacts/ux-smoke/`.

### Critères avant fusion

- Les six jobs Python et le job Chromium du dernier commit doivent être verts.
- Examiner les nouvelles captures, notamment à 375 et 768 px ; vérifier la navigation clavier et le contraste sur les parcours fréquents. Aucun certificat WCAG n'est revendiqué.
- Tester sur le PC cible, serveur seul, sans secret ni données de production.
- Sauvegarder avant migration de données, puis conserver l'ancien dossier et ne pas faire tourner deux moteurs sur les mêmes comptes externes.

### Périmètre restant

Édition des paramètres moteur et des chaînes, calendrier vidéo complet, recherche globale, association certaine client/commande/email, mesures de rentabilité complètes et audit accessibilité exhaustif ne sont pas livrés. Les limites de liste et les estimations sont indiquées dans l'interface. La refonte n'est pas un nouvel audit de sécurité du moteur ; aucun compte externe n'a été utilisé.

## Synchronisation amont — PR Claude #91 et #92

Amont : Ax-07/Claude-AI-Entreprise, commit 45ae92d4497788331dd3bded4435c0b7ae8c1478. Les sept fichiers non conflictuels ont été repris, avec durcissement local des erreurs et des réglages. Les routes vidéo et le panneau ont été fusionnés manuellement avec la V2. Le Studio dispose d’un onglet Réglages, accessible aussi depuis Paramètres et le lien historique ?vue=reglages-video. Le chargement ElevenLabs est explicite, l’écoute payante confirmée, la liste OpenAI locale ; les publications restent protégées. Les écritures sont atomiques et sérialisées dans le processus serveur ; si le moteur tourne dans un processus séparé, il faut le redémarrer pour qu'il lise le fichier. Aucun compte réel utilisé. Les tests amont et un parcours Chromium sur chaîne fictive couvrent la synchronisation. La visibilité YouTube et les jetons restent non modifiables. La campagne de tests du nouveau commit doit être vérifiée avant fusion.

### Intégrations et voix par défaut

ElevenLabs est le fournisseur de voix par défaut (y compris pour les chaînes sans fournisseur explicite). Les choix explicites OpenAI sont conservés. L'ancienne voix OpenAI implicite n'est pas envoyée à ElevenLabs. Le panneau Intégrations distingue présence de clé et test volontaire de lecture des voix ; il n'effectue aucun appel de synthèse. Une clé ou une voix absente bloque la production vocale, sans bascule automatique. YouTube et OpenAI voix sont également visibles.

## Moteur IA local indépendant

Voir IA_LOCALES.md (retiré le 05/12/2026, ADR-017). Première candidate : supervision NVIDIA, sélection GPU par UUID, installation isolée, modèles Wan autorisés, génération manuelle et file persistante. L'inférence n'a pas été testée sur le GPU cible. Pas de génération automatique ni de montage hybride à ce stade.
