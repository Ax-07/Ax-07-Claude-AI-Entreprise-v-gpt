# Migration React — lot initial

Branche exclusive : `migration/react-frontend`. Le cockpit historique reste l'entrée par défaut.
Le premier écran pilote est l'équipe IA : données réelles, recherche, filtres, cartes/tableau et fiche
synthétique en lecture seule. La fiche historique reste disponible pour les tâches, les consignes
permanentes et les liens vers la ville. La parité complète n'est pas encore revendiquée.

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

- `pnpm test` : contrat GET, erreurs de session et HTTP, filtres et indicateurs.
- `python -m unittest discover -s tests -p test_server.py` : test étendu de session et CSP stricte,
  y compris les alias et la revalidation 304.
- À vérifier après installation : build sans scripts inline, parcours Chromium sur profil fictif,
  clavier, mobile, session expirée, comparaison fonctionnelle avec le cockpit.
- Le propriétaire a généré et poussé `frontend/pnpm-lock.yaml`. Utiliser `pnpm install --frozen-lockfile`
  en local et en CI. Mettre à jour le verrou lors des changements de dépendances.
  Ne pas créer de `package-lock.json` ou de `yarn.lock`.
- `pnpm-workspace.yaml` impose la version de pnpm et l'enregistrement exact des nouvelles dépendances.
  Le script `preinstall` refuse les autres gestionnaires lors d'une installation normale (sans désactivation des scripts).
- Aucun test de build ou navigateur n'est déclaré réussi dans ce lot. La CI historique n'est pas
  encore déclenchée par les push de cette branche ; prévoir une CI frontend avec lockfile avant le basculement.
- Aucun changement des API métier, des données SQLite, de la file de validation ni des modes réels/démo.

## Design system (décision du propriétaire)

- shadcn/ui avec Tailwind CSS v4 comme socle commun ; privilégier les composants officiels et leurs variantes, avec une seule famille de primitives (Base UI proposée, à valider sur l'écran pilote).
- Sources des composants versionnées dans `src/components/ui/`, tokens partagés, thème Command HQ, accessibilité clavier, états chargement/vide/erreur, responsive.
- Installer progressivement les composants réellement utiles avec pnpm et mettre à jour le lockfile ; pas d'installation indiscriminée de tout le catalogue.
- Sidebar, Breadcrumb, Command, Card, Badge, Button, Field, Select, Dialog, Alert Dialog, Sheet, Tabs, Table/Data Table, Chart, Calendar, Skeleton, Tooltip et notifications selon les usages métier.
- Conserver les composants spécialisés (carte, montage vidéo, workflows) lorsque le catalogue ne couvre pas leurs besoins. Tester les composants sous la CSP existante, sans l'affaiblir pour faciliter l'intégration.
- L'intégration effective de shadcn/ui n'est pas encore réalisée : le pilote actuel reste en CSS classique jusqu'au prochain lot.

## Suite

1. Intégrer shadcn/ui et Tailwind, migrer le pilote, mettre à jour le lockfile et valider build, navigateur et CI.
2. Compléter la parité de l'équipe IA et le socle de navigation/états partagés.
3. Migrer progressivement les autres modules avec des recettes de non-régression.
4. Vérifier la distribution et les parcours métier complets avant toute bascule de l'entrée par défaut.
5. Fusionner uniquement après validation explicite du propriétaire.
