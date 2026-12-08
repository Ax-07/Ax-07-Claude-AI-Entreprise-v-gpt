# Feuille de route du développement

Mise à jour le 08/12/2026. L'ordre ci-dessous est celui dans lequel les lots sont développés. Chaque lot fait l'objet d'une PR vers `main`, fusionnée après CI verte, avec son entrée dans [CONTINUITE.md](CONTINUITE.md). Un lot marqué « décision » attend l'accord du propriétaire avant de commencer.

Ce qui est déjà fait est résumé dans [ETAT.md](ETAT.md). Le plan d'audit du 04/12 (fiabilité, lint, couverture, routes en table, sauvegardes chiffrées) est terminé, et les modes parallèle et isolé ont été retirés (ADR-019).

## Lot 0 — Avant la première vente (côté propriétaire, sans code)

Rien de ce qui suit ne se règle dans le code ; l'application est prête à s'en servir.

| Action | Où | Pourquoi |
|---|---|---|
| Remplacer la clé Stripe complète par une clé restreinte | Stripe, puis `.env` | Limiter ce que l'application peut faire (voir `.env.example`) |
| Relire le profil légal (SIRET, adresse, régime de TVA, type de clientèle, médiateur, CGV) | Paramètres | Mentions des devis, factures et pages |
| Choisir le taux de cotisations | `config.json` → `offers.social_rate` | 25,6 % en libéral (BNC), 21,2 % en prestations commerciales ou artisanales (BIC) |
| Phrase secrète et dossier de copie externe | `.env` → `BACKUP_PASSPHRASE` ; `config.json` → `backup.external_dir` | Sans elle, aucune copie hors du PC n'est faite |
| Choisir une plateforme agréée de facturation électronique | Hors application | Réception obligatoire pour toutes les entreprises depuis le 01/09/2026 ; émission obligatoire pour les micro-entreprises au 01/09/2027 |
| Nom de domaine et adresse email professionnelle | Hors application | Délivrabilité de la prospection (question ouverte depuis la conception) |
| Couper le mode test | `python -m ai_studio mode-test off` | Seulement au moment de vendre pour de vrai |

## Lot 1 — Fiabiliser la CI (fait le 06/12/2026)

- Fait : le test Automation des quatre validations concurrentes (503 sous Windows) venait d'une attente de 1 s sur la réservation de la base commune ; portée à 15 s, maintenance toujours refusée aussitôt ; même cause pour les écritures concurrentes de plusieurs processus (« database is locked »), attente portée de 5 à 30 s.
- Surveiller la génération PDF au démarrage (délai du parcours porté à 120 s).

**Fin du lot** : trois exécutions complètes de la CI (9 jobs) vertes sans relance.

## Lot 2 — Acomptes sur devis (fait le 06/12/2026)

- Facture d'acompte depuis un devis accepté (montant ou pourcentage), numérotée dans la même série FAC continue ; facture de solde qui déduit les acomptes ; mentions légales correspondantes.
- Règlement, avoirs, livre des recettes et récapitulatif URSSAF tiennent compte des acomptes (encaissés à leur date).
- Envoi au client par la file de validation, comme les autres documents.

**Fin du lot** : un devis accepté donne un acompte puis un solde, avec PDF, envoi validé et recettes justes ; tests et parcours navigateur.

## Lot 3 — Retirer la facturation de démonstration (fait le 06/12/2026, ADR-020)

L'ancien module de facturation fictive (`business/billing*.py`, sa partie de `demo_api.py` et son écran) est remplacé par les vraies factures depuis le 05/12. Le retirer évite la confusion entre les deux. Données fictives seulement : rien de réel n'est perdu.

**Fin du lot** : plus d'écran ni de route de facturation fictive ; ADR ; tests des modules mis à jour.

## Lot 4 — Pipeline commercial réel (fait le 06/12/2026)

- Opportunités sur la vraie base, reliées aux contacts du CRM et aux devis (une opportunité gagnée = devis accepté).
- Prévisions et indicateurs calculés sur les vraies données ; démonstration conservée pour le lanceur isolé.

**Fin du lot** : le Sales Center affiche le pipeline réel ; aucune donnée fictive dans le mode propriétaire.

## Lot 5 — Support client réel (fait le 06/12/2026)

- Tickets créés depuis la boîte mail existante (emails des clients), reliés aux contacts et aux commandes.
- Réponses préparées par l'agent Support, envoyées seulement après validation ; indicateurs de délai réels.

**Fin du lot** : un email client devient un ticket, la réponse validée part, le ticket se ferme.

## Lot 6 — Marketing réel (fait le 06/12/2026)

- Audiences construites depuis le CRM, en respectant le registre d'opposition (STOP) et la base légale de chaque contact.
- Contenus préparés par l'agent Marketing ; toute diffusion passe par la file de validation.

**Fin du lot** : une campagne réelle peut être préparée, validée et suivie, sans jamais écrire à un contact opposé.

## Lot 7 — Montage vidéo (fait les 07 et 08/12/2026)

Refonte en trois étapes, d'après la maquette validée par le propriétaire (artefact « Studio vidéo · refonte ») :
1. ~~Accueil unique du studio et disposition de l'éditeur en quatre zones~~ (fait le 07/12/2026).
2. ~~Timeline : glisser-déposer amélioré, poignées de coupe, raccourcis clavier~~ (fait le 07/12/2026).
3. ~~Export automatique, envoi au Centre de décisions depuis l'export, 9:16 de bout en bout~~ (faits le 07/12/2026).

~~Couverture de `studio/` au-dessus de 70 %~~ (fait le 08/12/2026 : 92,7 %, seuil de 70 % bloquant en CI).

- ~~Rendu automatique des exports du montage~~ (fait le 07/12/2026 : fil `exports-montage` du moteur). Ancien texte : rendu des exports (`studio-edit`), aujourd'hui lancé à la main (`python -m ai_studio.studio render-next`), dans la fenêtre du moteur et sous les plafonds.
- ~~Tests du module `studio/`~~ (fait le 08/12/2026). Les 53,7 % venaient surtout de la mesure : les recettes B1 à B8, qui testent la partie Creative du studio à chaque PR, tournaient hors mesure ; elles sont désormais comptées (`outils/ci/couverture_recette.py`). Ajouts : ligne de commande du montage, arrêt des processus FFmpeg, recette I1 reprise (relecture propriétaire, missions et commandes, transfert d'images, révocation). Restent hors mesure les branches propres à Windows (`render/process.py`, `file_identity.py`), exécutées par le job Windows.

**Fin du lot** : un export demandé dans l'écran de montage est rendu sans commande manuelle ; couverture de `studio/` au-dessus de 70 %.

## Lot 8 — Facture électronique (avant le 01/09/2027)

- Émission au format structuré (Factur-X ou celui demandé par la plateforme choisie au lot 0), à côté du PDF actuel.
- Transmission par la plateforme agréée et données d'e-reporting, selon ce qu'elle propose (API, dépôt).

**Fin du lot** : une facture émise part par la plateforme agréée, au format accepté, avant l'échéance. À commencer au plus tard au printemps 2027.

## Lot 9 — Vidéo par API avec Runway (décision)

Creative est branché mais en sommeil. L'activer demande un compte Runway, une clé dans `.env` et des plafonds de dépense dédiés. Le pont vers le montage est prêt depuis le 08/12/2026 : un clip peut aller dans n'importe quel projet (ADR-023).

**Fin du lot** : une génération réelle sous plafond, relue et validée avant toute publication.

## Lot 10 — Dette technique (au fil de l'eau ; trois premiers points faits le 06/12/2026)

- ~~Ranger `server.py` par domaine~~ (fait : gestionnaires dans `ai_studio/api/`, `server.py` passe de 2 037 à environ 900 lignes).
- ~~Planifications Automation compatibles avec la sauvegarde native~~ (fait : la copie sauvegardée remet les planifications prêtes en pause, la source n'est pas touchée).
- ~~Remettre à jour la version en ligne de la conception~~ (fait le 06/12/2026 ; à refaire à chaque évolution notable).
