# 08.02 — Coque commune et design system (proposition à approuver)

## Périmètre et point de départ

Cahier directeur V1.0, blob c076b49a58059d629e2ca4693b5955f4e364f971. UX-002, UX-004, UX-005 exclusivement. 08.00 clôturée, 08.01 clôturée (D3 3/3 propriétaire). CI technique 46860571930, 4410/4410, sept ZIP vérifiés ; CI documentaire 46863558100, 9/9 et 4410/4410, neuf journaux, sans nouvelle vérification indépendante des ZIP. Référence PC 3f3c23a maintenue. 08.03 non engagée. L'accord « continue » engage la préparation de 08.02, pas l'approbation de cette direction graphique avant réalisation.

[Maquette de coque et composants (SVG)](MAQUETTE_08_02.svg)

La maquette est un document statique, sans connexion, sans action ni fonctionnalité nouvelle. Elle illustre la navigation et des champs types, pas une capture de l'application ou un formulaire Objectifs déjà développé. Les valeurs sont des exemples de présentation. Les composants réels devront préserver chaque champ, unité, validation et action native.

## Audit ciblé de l'existant

Source `outils/tableau/index_source.html` blob f5b74c9112dc1a8fed2fb5bd5c1abc78042575a2 : lignes 319–343, NAV / ROUTES / navigate, 24 destinations, groupes actuels Pilotage/Entreprise/Ressources. Les titres de groupe sont des spans statiques, non repliables. Menu mobile existe (navtoggle), active aria-current existe. Conserver data-page, hash, fonctions de destination, navEpoch, historique, fermeture mobile, liens directs et retours. Le bouton Ville ouvre encore l'overview commun : séparation réservée à 08.03. Aucun nouveau routeur ni page de substitution.

### UX-002 — regroupement proposé (24 clés inchangées)

| Domaine | Clés existantes |
|---|---|
| Pilotage (6) | home, decisions, missions, objectives, agents, city |
| Ventes (5) | sales, prospects, crm, pipeline, commercial |
| Gestion (5) | billing, support, marketing, inbox, analyses |
| Production (1) | studio |
| Automation (1) | automation |
| Ressources (6) | files, events, integrations, local-ai, maintenance, settings |

Proposition : groupes avec vrais boutons ou details/summary natifs, aria-expanded/aria-controls selon le choix, groupe actif ouvert automatiquement après navigation/deep-link, focus visible et ordre DOM logique, clavier Tab/Entrée/Espace, aucun piège de focus. Écran étroit : conserver le menu mobile avec état annoncé, remettre focus sur son bouton lors de fermeture si nécessaire, sans cacher la destination active. Pas d'ajout de recherche de navigation sans besoin démontré ; la recherche du cahier reste une proposition ultérieure. 24 clés et destinations strictement identiques, liens internes existants préservés. Pas de nouvelle préférence persistante non approuvée.

### UX-004 — vérité de l'état moteur

`ai_studio/server.py` blob d76e90b5f4ce22371b7faf9469d1a547c52526a8, lignes 106–114 : engine_state définit running à partir de la fraîcheur de last_cycle_at, **pas** de la présence du processus. status expose ce résultat ; `index_source.html` lignes 373–380 : !running devient rouge et déclenche « Moteur : dernier cycle absent ou ancien ». Le lanceur outils/demo_locale.py (blob 8c9e7747cd919f8ab6ec57e8bfc1b0a798493a16, lignes 180–183) démarre le serveur avec demo_mode=True et creative_demo=True, aucun moteur. Le code confirme le mécanisme de fausse alerte ; reproduire sur vrai profil fictif Chromium avant correction.

Proposer un contexte explicite et borné par le serveur (demo_path présent dans le handler, jamais déduit du hash, du client ni de test_mode), ajouter un indicateur compatible sans remplacer running ni les autorisations. Revue des consommateurs status/maintenance et events/insights/schedule avant tout changement. Distinguer volontairement désactivé en recette, aucun cycle enregistré, cycle ancien, cycle récent et erreur confirmée par signal natif vérifiable. Une erreur de requête réseau n'est pas une preuve d'erreur moteur ; ne jamais déduire « moteur en fonctionnement » d'un simple timestamp récent ni « volontairement désactivé » d'un heartbeat absent hors recette. Si aucun signal natif ne permet de distinguer présence/erreur, afficher état indéterminé explicite et soumettre l'extension du contrat à décision plutôt que fabriquer un diagnostic. Ne masquer aucune vraie alerte budget, échec, incident, STOP, sécurité ou refus. Le prochain cycle ne doit pas être annoncé imminent dans le profil sans moteur ; l'absence de cycle et les dates passées doivent être fidèlement affichées, sans supprimer les échéances métiers réelles/fictives correctement identifiées. Examiner schedule (server.py 608–620), le rendu #sched (index_source.html 636), maintenance (1736). Aucun changement de session/CSP, activation ou scheduler.

### UX-005 — composants proposés

Styles historiques lignes 60 et 75–115 : règle générique text/email/select/textarea, nombre/date/recherche/fichier non tous couverts, styles locaux support, brief-field, focus-visible déjà présent. Réutiliser CSS et helpers DOM natifs, sans dépendance, framework, font distante ni script nouveau externe. Source de vérité index_source.html et build.py : regénérer le cockpit distribué et empreinte CSP selon mécanisme existant, jamais assouplir la politique. Réutiliser composants par incréments, sans changer identifiants, types, name, min/max/step, required, disabled, actions, aria-label ni sémantique métier. La conversion centimes/points de base est hors phase (UX-013). Harmoniser texte/email/date/nombre/recherche/fichier, textarea/select, bouton primaire/secondaire/dangereux, focus, labels, aide, erreurs, états désactivés et vides. Préserver styles des widgets spécialisés et des médias. Pas d'invention de fonctionnalité.

## Direction graphique proposée

Identité sombre sobre, accent indigo clair, surfaces sans effets décoratifs dominants, texte 14 px minimum proposé pour le corps, titres 22–28 px, espacement 4/8/12/16/24/32 px, rayon 8/12 px. Cibles interactives 40 px desktop, 44 px écran étroit quand possible ; contraste et focus non fondés uniquement sur la couleur. Police système locale. Palette proposée (à approuver) :
| Token | Valeur |
|---|---|
| bg | #0B1220 |
| panel | #141F30 |
| raised | #1C293D |
| line | #36465D |
| text | #EEF2F8 |
| muted | #A9B6C8 |
| accent | #A5B4FC |
| good | #6EE7B7 |
| warn | #FBBF24 |
| bad | #FCA5A5 |
| field | #0F1929 |
Rapports de contraste calculés sRGB : texte/panel 14.74:1 ; muted/panel 8.05:1 ; accent/panel 8.30:1 ; warn/panel 9.92:1 ; bad/panel 8.72:1. Ces valeurs ne certifient pas l'accessibilité de l'application ni toutes les combinaisons. Tester états, focus et zoom navigateur sur rendu réel.

## Porte de réalisation et qualification

1. Approbation explicite du propriétaire de la maquette et des choix (navigation, palette, libellés de statut). Aucun remplacement d'interface effectué dans ce lot préparatoire.
2. Diffs courts : navigation, composants, vérité du statut (contrat natif minimum), preuves par périmètre. Reproduire défauts avant correction, préserver API, refus, données, garde démo et build/CSP. Pas d'extraction générale ni modification de moteur.
3. Vérifier 24 destinations via les vrais parcours et deep links, focus/Tab/Entrée/Espace, fermeture/repli, absence de débordement global à 390/1440/1920 et zoom navigateur, labels et champs Objectifs/Prospection/Business (texte,date,nombre,recherche,fichier,erreur/disabled) ; tester les états moteur sur fixtures isolées, refus/alertes inchangés, pas de prochain cycle fictif. Tester le véritable lanceur Linux et Windows, conserver UX-001 (zoom carte), B2–B8, G4, P4 et protections historiques. Tests additionnels seulement si nécessaires, compte exact justifié. Qualification neuf journaux, 4410 historiques plus nouveaux tests justifiés, zéro skip, sept ZIP indépendants.
4. Captures réelles de la nouvelle coque sur profil fictif et contre-essai propriétaire, sans session/chemin privé dans captures. Clôture uniquement après preuve fonctionnelle et acceptation utilisateur. 08.03 non engagée.

Restrictions : exclusivement integration-command-hq-v3, PR #9 brouillon, aucun tag/règle/force push/fusion/main/source, activation, envoi, appel payant, publication, migration/restauration réelle, rendu réservé, installateur final. Aucun changement de runtime dans cette préparation. Les phases 08.03 et suivantes gardent leurs exigences.
