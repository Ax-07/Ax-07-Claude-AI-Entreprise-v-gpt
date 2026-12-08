# État du projet — en clair

Mis à jour le 08/12/2026. Une page pour savoir ce qui marche, ce qui est en démonstration et ce qui reste à faire. Le détail technique de chaque étape est dans [CONTINUITE.md](CONTINUITE.md).

## En résumé

L'application tourne sur ton PC (tableau de bord sur `http://127.0.0.1:8765`, lancé par `demarrer.bat` ou `demarrer.sh`). Une équipe de 14 agents IA travaille sur tes objectifs. Rien ne sort sans ta validation : emails, paiements, publications et envois de documents attendent dans **Décisions**. Le cycle de vente est réel de bout en bout : client, devis, facture, règlement, avoir, envoi par email et suivi URSSAF. Il n'y a pas encore de vrai client, et la clé Stripe est une clé de test.

## Ce qui fonctionne pour de vrai

| Domaine | Ce que tu peux faire | Où |
|---|---|---|
| Agents et missions | Donner un objectif ; le PDG le découpe en tâches pour les agents, dans les plafonds de budget | Objectifs, Missions, Agents |
| Validations | Relire, modifier, accepter ou refuser chaque action externe ; une issue incertaine n'est jamais rejouée à l'aveugle | Décisions |
| Budget de l'IA | Plafonds jour, mois, tâche et mission ; une dépense dont le coût est inconnu bloque la tâche jusqu'à ce que tu saisisses le montant vérifié | Finances → « Dépenses d'IA à vérifier » |
| Ventes Stripe | Offres versionnées, liens de paiement validés, suivi des commandes et des livraisons | Ventes → Commandes Stripe |
| Prospection et emails | Emails préparés par les agents, relus juridiquement, envoyés après ta validation ; boîte de réception lue ; oppositions (STOP) respectées partout | Prospection, Messagerie |
| CRM | Contacts et entreprises réels, registre d'opposition commun | Ventes → Contacts (CRM) |
| Marketing | Campagnes email vers les contacts du CRM d'une étiquette, sans opposition et avec une base légale marketing en cours ; texte écrit par toi ou proposé par l'agent Marketing ; une demande d'envoi par destinataire, validée par lots ; suivi des envois, rebonds, réponses et oppositions | Marketing et contenus → Marketing |
| Support client | Chaque email d'un client (ou d'un inconnu, jamais d'un prospect) ouvre un ticket relié au contact du CRM et à sa commande ; réponse préparée par l'agent Support, envoyée après ta validation, puis ticket fermé (rouvert si le client répond) ; délais de première réponse réels | Clients → Support client |
| Pipeline commercial | Opportunités sur tes vrais contacts, étapes réglables, rappels ; gagnée quand son devis est accepté, perdue quand il est refusé ; prévisions pondérées, conversions par cohorte, taux d'acceptation des devis | Ventes → Pipeline |
| Devis | Catalogue, devis numérotés DEV-000001, mentions légales de ton profil, PDF | Ventes → Devis et factures |
| Factures et avoirs | Factures FAC-000001 numérotées à l'émission, immuables ; factures d'acompte (pourcentage ou montant) et facture de solde qui les déduit ; règlement enregistré ; avoirs AV-000001 ; PDF | Ventes → Devis et factures |
| Envoi des documents | Devis, facture ou avoir envoyé au client par email, après ta validation | Bouton « Envoyer au client » |
| Finances | CA du mois (Stripe + factures réglées), bilan par offre, livre des recettes en CSV, cotisations URSSAF estimées, alerte de seuil de TVA | Finances |
| Profil légal | Identité, SIRET, régime de TVA, type de clientèle, délais, médiateur, CGV | Paramètres |
| Vidéo YouTube | Vidéos générées (voix, images, montage FFmpeg), publication après validation | Studio vidéo |
| Montage | Projets, médiathèque (fichiers du PC, et en un clic les vidéos de l'agent et les images validées), timeline (coupe, aimantation, raccourcis), formats 16:9, 9:16 et 1:1, exports rendus automatiquement par le moteur, envoi d'un export au Centre de décisions | Studio vidéo |
| Sauvegardes | Sauvegarde quotidienne vérifiée, restauration (`restaurer`), stores des modules inclus ; copie externe chiffrée (phrase secrète `BACKUP_PASSPHRASE` dans `.env`, relue par `dechiffrer-sauvegarde`) | Ligne de commande |

## Ce qui est encore en démonstration

Ces écrans affichent des données fictives (marquées « démo ») et n'agissent sur rien :

- **Automation Center** : workflows simulés, aucun déclencheur réel ;
- **Creative (vidéo par API Runway)** : branché mais en sommeil, à reprendre plus tard. Le pont vers le montage est prêt : un clip pourra aller dans n'importe quel projet (ADR-023).

## Ce qui reste à faire, dans l'ordre

Le plan d'audit du 04/12 est terminé (fiabilité, lint, couverture, routes en table, sauvegardes externes chiffrées) et les modes parallèle et isolé, jamais utilisés, ont été retirés. La suite est détaillée lot par lot dans la [feuille de route](FEUILLE_DE_ROUTE.md) :

0. **De ton côté, avant la première vente** : clé Stripe restreinte, profil légal, taux de cotisations, phrase secrète des sauvegardes, plateforme agréée de facturation électronique (réception obligatoire depuis le 01/09/2026), nom de domaine.
1. ~~Fiabiliser la CI~~ (fait le 06/12).
2. ~~Acomptes sur devis~~ (fait le 06/12).
3. ~~Retirer la facturation de démonstration~~ (fait le 06/12).
4. ~~Pipeline commercial réel~~, 5. ~~support client réel~~ et 6. ~~marketing réel~~ (faits le 06/12).
7. ~~Montage vidéo : refonte de l'interface, rendu automatique des exports, tests du studio~~ (fait les 07 et 08/12).
8. Facture électronique en émission (avant le 01/09/2027).
9. Vidéo par API avec Runway (à décider).

## Où vérifier

- Tests : 825 tests du socle, 432 tests des modules et les recettes natives tournent à chaque PR sous Linux et Windows (Python 3.10, 3.11 et 3.13), plus les parcours navigateur et l'exécutable de bureau. Lint Pyflakes bloquant.
- Couverture : 86,9 % des lignes de `ai_studio/` le 08/12, recettes natives comprises (socle 86,0 %, business 83,3 %, automation 93,4 %, multimedia 79,5 %, studio 92,7 %) ; affichée dans le résumé de chaque exécution de la CI, échec sous 78 % au total ou sous 70 % pour `studio/`.
- Reprendre le développement : [CONTINUITE.md](CONTINUITE.md). Conception : [CONCEPTION.md](CONCEPTION.md). Carte de toute la documentation : [README.md](README.md).
