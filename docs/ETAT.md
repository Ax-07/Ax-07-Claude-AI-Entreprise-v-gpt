# État du projet — en clair

Mis à jour le 06/12/2026. Une page pour savoir ce qui marche, ce qui est en démonstration et ce qui reste à faire. Le détail technique de chaque étape est dans [CONTINUITE.md](CONTINUITE.md).

## En résumé

L'application tourne sur ton PC (tableau de bord sur `http://127.0.0.1:8765`, lancé par `demarrer.bat` ou `demarrer.sh`). Une équipe de 14 agents IA travaille sur tes objectifs. Rien ne sort sans ta validation : emails, paiements, publications et envois de documents attendent dans **Décisions**. Le cycle de vente est réel de bout en bout : client, devis, facture, règlement, avoir, envoi par email et suivi URSSAF. Il n'y a pas encore de vrai client, et la clé Stripe est une clé de test.

## Ce qui fonctionne pour de vrai

| Domaine | Ce que tu peux faire | Où |
|---|---|---|
| Agents et missions | Donner un objectif ; le PDG le découpe en tâches pour les agents, dans les plafonds de budget | Objectifs, Missions, Agents |
| Validations | Relire, modifier, accepter ou refuser chaque action externe ; une issue incertaine n'est jamais rejouée à l'aveugle | Décisions |
| Budget de l'IA | Plafonds jour, mois, tâche et mission ; une dépense dont le coût est inconnu bloque la tâche jusqu'à ce que tu saisisses le montant vérifié | Finances → « Dépenses d'IA à vérifier » |
| Ventes Stripe | Offres versionnées, liens de paiement validés, suivi des commandes et des livraisons | Clients et commandes |
| Prospection et emails | Emails préparés par les agents, relus juridiquement, envoyés après ta validation ; boîte de réception lue ; oppositions (STOP) respectées partout | Prospection, Messagerie |
| CRM | Contacts et entreprises réels, registre d'opposition commun | Sales Center · CRM |
| Devis | Catalogue, devis numérotés DEV-000001, mentions légales de ton profil, PDF | Catalogue et devis |
| Factures et avoirs | Factures FAC-000001 numérotées à l'émission, immuables ; règlement enregistré ; avoirs AV-000001 ; PDF | Catalogue et devis → Factures |
| Envoi des documents | Devis, facture ou avoir envoyé au client par email, après ta validation | Bouton « Envoyer au client » |
| Finances | CA du mois (Stripe + factures réglées), bilan par offre, livre des recettes en CSV, cotisations URSSAF estimées, alerte de seuil de TVA | Finances |
| Profil légal | Identité, SIRET, régime de TVA, type de clientèle, délais, médiateur, CGV | Paramètres |
| Vidéo YouTube | Vidéos générées (voix, images, montage FFmpeg), publication après validation | Studio vidéo |
| Montage | Projets, médiathèque, arrangements, exports (rendu lancé à la main) | Studio vidéo → montage |
| Sauvegardes | Sauvegarde quotidienne vérifiée, restauration (`restaurer`), stores des modules inclus ; copie externe chiffrée (phrase secrète `BACKUP_PASSPHRASE` dans `.env`, relue par `dechiffrer-sauvegarde`) | Ligne de commande |

## Ce qui est encore en démonstration

Ces écrans affichent des données fictives (marquées « démo ») et n'agissent sur rien :

- **Facturation démo** : ancien module, remplacé par les factures réelles ;
- **Support client démo**, **Marketing Hub démo** et **Pipeline commercial démo** ;
- **Automation Center** : workflows simulés, aucun déclencheur réel ;
- **Creative (vidéo par API Runway)** : branché mais en sommeil, à reprendre plus tard.

## Ce qui reste à faire, dans l'ordre

1. **Étape 3 du plan d'audit** : routes POST en table avec Origin exacte par défaut, liste des fichiers accélérée, suivis de mission bornés (faits le 06/12) ; sauvegardes externes chiffrées (fait le 06/12) ; restent les routes GET en table.
2. **Avant de vrais clients** : clé Stripe restreinte (pas la clé secrète complète) ; vérifier le profil légal ; ajuster le taux de cotisations (`offers.social_rate` : 25,6 % en libéral BNC, 21,2 % en prestations BIC).
3. **Modules** : acomptes sur devis ; support, marketing et pipeline en réel ; rendu automatique des exports du montage ; Runway.
4. **Obligation légale** : facture électronique pour les micro-entreprises au 01/09/2027.

## Où vérifier

- Tests : 916 tests du socle et 434 tests des modules tournent à chaque PR sous Linux et Windows (Python 3.10, 3.11 et 3.13), plus les parcours navigateur et l'exécutable de bureau. Lint Pyflakes bloquant.
- Couverture : 80,6 % des lignes de `ai_studio/` le 06/12 (socle 85,7 %, business 86,9 %, automation 93,3 %, multimedia 73,7 %, studio 53,7 %) ; affichée dans le résumé de chaque exécution de la CI, échec sous 78 %.
- Historique détaillé : [CONTINUITE.md](CONTINUITE.md). Conception : [CONCEPTION.md](CONCEPTION.md).
- L'ancienne page [integration-v3/ETAT_DU_PROJET.md](integration-v3/ETAT_DU_PROJET.md) décrit l'état au 02/12 (stabilisation 08.00/08.01) ; elle est conservée pour l'historique.
