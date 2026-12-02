# Recette utilisateur locale — Command HQ V3 (contre-essai 08.00)
Ce guide concerne la branche d'intégration et un nouveau profil fictif, pas main ni un installateur final. Référence de code qualifiée de stabilisation 08.00 : 3f3c23ac11dd981fbd033bc2eb49eb347eb5add8 (CI 46851869162, 4410/4410, neuf jobs, sept ZIP contrôlés). L'ancien contre-essai UX-001 sur référence prévue 66991bb est conservé comme preuve déclarative, pas comme validation du nouveau SHA sur le PC. Ne pas utiliser une tête mouvante ni une autre référence non qualifiée. Les commandes ci-dessous ne font aucune fusion et ne réutilisent pas le profil existant. Ne pas importer de vrais documents, clés, adresses ou médias. Pas d'appel API, worker automatique, publication, achat, activation, restauration réelle ou rendu Creative.

## Préparer Windows / VS Code
Ouvrir PowerShell dans un dossier de travail distinct de l'application actuelle :
```powershell
git clone --branch integration-command-hq-v3 --single-branch https://github.com/Ax-07/Ax-07-Claude-AI-Entreprise-v-gpt.git CommandHQ-V3-Recette-0800-S6
cd CommandHQ-V3-Recette-0800-S6
git checkout --detach 3f3c23ac11dd981fbd033bc2eb49eb347eb5add8
if ((git rev-parse HEAD).Trim() -ne '3f3c23ac11dd981fbd033bc2eb49eb347eb5add8') { throw 'Référence incorrecte' }
git status --short
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip --isolated install --index-url https://pypi.org/simple --require-hashes --only-binary=:all: -r qualification/integration-v3/requirements-recette.txt
.\.venv\Scripts\python.exe -c "from zoneinfo import ZoneInfo; print(ZoneInfo('Europe/Paris'),ZoneInfo('America/New_York'))"
Get-Command ffmpeg,ffprobe
ffmpeg -version
ffprobe -version
code .
```
Le verrou recette inclut le verrou crypto existant sans le modifier et tzdata 2025.2 (version de la branche Automation, empreinte wheel PyPI). Le téléchargement des dépendances Python et l'installation éventuelle de FFmpeg sont des opérations locales à faire explicitement. Aucun fournisseur IA n'est nécessaire. Si Git ou Python 3.11, FFmpeg/FFprobe ou VS Code manquent, installer depuis une source de confiance avant le test ; le lanceur ne les installe pas. Ne jamais copier .env ou config.json réel. Sélectionner .venv/Scripts/python.exe comme interpréteur VS Code. L'extension Python/Python Debugger est facultative ; le terminal intégré suffit.

## Démarrer
```powershell
.\.venv\Scripts\python.exe -m outils.demo_locale
```
Alternative dans VS Code : Terminal > Exécuter la tâche > Command HQ V3 — recette locale fictive (interpréteur .venv créé au préalable ; aucun démarrage automatique). Copier le lien personnel local affiché dans le navigateur (ne pas le partager). Port libre, 127.0.0.1 uniquement. Le lanceur crée un profil neuf sous le dossier temporaire Windows, avec création et vérification de la DACL privée native Distribution (aucune réécriture d'ACL existante), conserve son chemin après arrêt et n'ouvre jamais l'installation actuelle. Le CRM et ses données commerciales utilisent un store fictif temporaire appartenant au serveur (perdu à l'arrêt), créé dans le nouveau répertoire privé hors data/. Pas de reprise d'un ancien profil dans ce candidat. Ctrl+C pour arrêter. Ne pas lancer demarrer.bat, run, video-nouvelle, installer-ffmpeg, youtube-connexion ou une commande de restauration. Le réseau sortant du processus Python est refusé ; ce n'est pas un pare-feu système, ne pas naviguer vers des liens externes ni importer de fichiers réels.

## Parcours manuel
Pour chaque ligne, noter OK / échec / non disponible avec capture (sans URL contenant la clé de session), étapes et message. Les accès nouveaux sont des candidats tant que la CI et le test PC ne sont pas verts. Les opérations purement internes restent à qualifier par les recettes, pas par simulation visuelle.

| Domaine | Essai manuel sur données fictives | Résultat attendu / limite |
|---|---|---|
| Socle | Carte, navigation, agents, objectifs, file, mission, décision fictive, fichiers, deux prospects fictifs dont un STOP (onglets En cours / Clos / Tous) | Affichage et mutations locales autorisées ; aucun agent lancé, aucune décision d'envoi ou paiement |
| Finance socle | Analyses, budget, reçus | Historique fictif et zéro dépense réelle ; autorisations positives et rapprochements externes non ouverts |
| Studio général | Studio vidéo > Montage natif · démo isolée ; projet fictif déjà muni d’un clip bleu sur la timeline native, ajouter piste/clip, déplacement, découpe, undo/redo, historique, modèles | API native studio-edit sur ce serveur uniquement, médiathèque locale, aucun worker de rendu lancé ; ne pas demander de traitement de fichier réel |
| Creative | Studio vidéo > Creative Cloud · simulation : choisir fournisseur, modèle, format et référence fictive, préparer, confirmer, soumettre, suivre, récupérer et consulter historique ; relever le job, puis Studio / Creative — espace propriétaire : consentement/transfert, placement et aperçu autorisé, révisions et retrait | Devis payable zéro, génération native fictive ; aucune route média générique ; MP4/PNG/WAV et transcription fixture, aucune voix réelle ; pas de licence, pas de rendu Creative ; après retrait refus des lectures concernées. Le devis financier réel et la récupération d’une soumission active restent fermés. |
| Automation | Automation Center ; ouvrir le brouillon de démonstration, créer un workflow désactivé, connecter des blocs, enregistrer, simuler, avancer explicitement, lire historique et diagnostic | CAS natif, mode simulation uniquement, aucun scheduler ou worker permanent, aucun appel fournisseur |
| CRM | Sales Center · CRM démo ; contact .invalid, organisation, recherche, édition, opposition, import/export fictifs | Store séparé : deux copies des prospects synthétiques projetées par le CRM natif, identifiants locaux au store, opposition et filtre vérifiables ; refus email réel, aucune modification des tables communes |
| Pipeline / commerce | Pipeline commercial démo ; opportunité, catalogue, devis et commandes fictives | Versions et contrôles natifs ; opportunité montage fictif liée au prospect projeté ; pas de paiement ni facturation réelle |
| Facturation | Facturation démo ; plan, événements simulés, indicateurs, export | Données et documents clairement fictifs, aucune transaction Stripe |
| Support | Support client démo ; ticket, transitions, livraison fictive | Pas de communication externe |
| Marketing | Marketing Hub démo ; marque/campagne fictives déjà préparées, contenu en brouillon, calendrier, revue et dossier de transfert | Aucun avis éditorial préaccordé, pas de publication ; composition G4 historique sur bundle P2 vérifié uniquement hors HTTP |
| IA locales / intégrations | Lire l'état et vérifier l'absence de clés | Aucun lancement ComfyUI, TTS, réseau ou fournisseur ; actions refusées dans ce profil |
| Sauvegardes / crypto | Lire maintenance et lancer les recettes P2/B8 depuis le dépôt | Aucun restore réel. L'inventaire des copies et la garde des clés opérationnelles ne sont pas qualifiés par ce test |
| Distribution | Aucun installateur à utiliser | Qualification P4 historique conservée ; nouveaux modules non certifiés dans le paquet natif |

## Recettes à partir du dépôt
Les recettes historiques restent inchangées. Nouveau banc Automation : `python -m outils.recette_automation_hote` ; nouveau banc CRM : `python -m outils.recette_business_hote`. Le premier adapte uniquement le fixture documentaire et les imports pour utiliser les sources réellement adoptées ; le second rejoue les 18 tests HTTP source avec le mode démo explicite. CI attendue : 4151 anciennes exécutions + 28 x 6 = 4319, zéro skip. Ne pas confondre exécution de ces recettes avec validation utilisateur sur PC. Voir INVENTAIRE_CONSOLIDATION.tsv et CONSOLIDATION_FONCTIONNELLE.md pour le reste des raccordements. Aucune clôture B, C ou commercialisation.

## État lot 2
CI 46662299162 (6442922) : 4319 tests réussis, neuf jobs, zéro skip ; les ajouts Creative du lot 2 nécessitent leur propre CI. Le nouveau parcours ne réutilise jamais l’installation courante. L’aperçu direct des jobs n’est pas adopté : les médias réservés restent exclusivement sous les autorisations du projet Studio/Creative. Les tests manuels PC ne sont pas effectués.

## Lot 3 — candidat
La recette de navigation Creative de 4d7255a a réussi. Le lanceur du lot 3 initialise un montage ordinaire et deux prospects historiques fictifs, ainsi qu’un dossier Marketing dans le store commercial neuf. La scission et undo/redo sont vérifiés dans la recette Chromium existante étendue. Le banc G4 source est rejoué sur l’arbre réellement consolidé, et son vérificateur de médias/préimages est conservé sans modification. Les 4319 tests historiques restent exigés, plus cette recette G4 (4320 exécutions unittest). Aucun droit réel, aucun rendu Creative, aucune migration R09 ; ce candidat nécessite qualification et validation manuelle PC.

## Lot 4 — candidat
La CI 46668673879 confirme le démarrage du lanceur après le correctif des identités Marketing ; 4319 tests historiques et B2-B8 réussis. L'échec UX est dû au filtre « En cours » qui masque correctement le STOP. La recette passe désormais par « Clos » puis « Tous », avec vérification des deux filtres et conservation de l'assertion STOP. G4 n'avait pas été exécutée ; son étape et son vérificateur peuvent désormais s'exécuter même si le parcours du lanceur échoue, après succès de B8, sans masquer aucun échec.

La garde commerciale native B3 est installée transactionnellement uniquement dans le profil neuf de recette et le store Business isolé existant. Les bases historiques R09 sans registre continuent à lire les STOP historiques ; un registre CRM incomplet est refusé. Les contrôles d'opposition sont raccordés aux brouillons, à la décision avant exécution et au dernier DATA SMTP via le verrou SQLite natif, sans modification de l'autorisation humaine, du mode test, de la pièce jointe figée ou de la réconciliation. Aucun transport réel n'est exercé. La restauration historique qui perdrait un STOP est refusée même sans tables CRM. Aucun changement de version R09, aucune installation du registre sur un profil existant ; les oppositions inconnues et les alias ne disposent de la persistance B3 que lorsque le registre est adopté. Le CRM temporaire reste distinct, aucun transfert automatique entre les bases.

Deux tests ciblés s'ajoutent aux 535 historiques du socle : garde finale SMTP simulée (alias, original, STOP tardif, registre partiel) et veto de restauration d'un STOP historique sur profil jetable. Cible 4332 unittest = 4319 + 12 + 1 G4, sans exclusion, neuf jobs, sept archives. Le candidat doit être qualifié avant la recette sur PC. Ni installateur final, ni activation, ni migration/restauration réelle.

## Lot 5 — candidat
La CI 46673137011 (81fef07) est entièrement réussie : 4332 unittest, neuf jobs, zéro skip, véritable lanceur Linux et G4, sept artefacts vérifiés. Dans le candidat suivant, ouvrir Prospection (En cours/Clos/Tous), puis CRM : les deux mêmes exemples synthétiques sont projetés dans son store indépendant via project_legacy ; voir le numéro historique et filtrer Opposés. Le numéro CRM historique désigne une ligne de ce store, pas une référence commune à deux bases. Le pipeline présente une opportunité fictive liée au prospect projeté. Le lanceur ne lit ni ne copie une base historique existante ; aucune synchronisation implicite entre les stores, aucune migration R09 réelle. Le store Business temporaire du véritable lanceur est placé sous son répertoire privé (hors data/). La recette Chromium existante est étendue à ces fonctions, sans nouveau test unittest ni suppression. Cible 4332 inchangée. CI de la nouvelle tête et validation manuelle Windows restent nécessaires.

## Lot 6 — candidat
La CI 46675124315 de bc169c0 est entièrement réussie : 4332 unittest, neuf jobs, zéro skip, sept ZIP contrôlés, projection CRM et G4 réussies. Le nouveau candidat crée un véritable export MP4 du clip ordinaire synthétique avant toute création de média Creative ; un seul run natif puis aucun worker permanent. Le terminal indique le fichier exact, sans exposer de route média générique. Vérifier Exports FFmpeg locaux, puis file/annulation sur ce seul montage. Ne jamais utiliser un chemin data générique, ni lancer un worker sur une installation existante. Le veto Creative demeure intact. Le même parcours Chromium est ajouté à Windows Python 3.11 dans la matrice existante, sans augmenter les 4332 unittest. Nouvelle CI requise. Le [parcours manuel détaillé](PARCOURS_MANUEL_WINDOWS.md) couvre les menus et sous-fonctions accessibles, et sépare explicitement les refus et les prérequis opérationnels. Les preuves de l'ancien lot ne qualifient pas les changements du lot 6.

### Sessions de la référence de code 08.00 (CI qualifiée)

Le lien imprimé par le lanceur est désormais à usage unique et valable 120 secondes. La session expire après huit heures côté serveur, sans prolongation silencieuse ; échanger un nouveau lien révoque la précédente, et arrêter le serveur invalide tous les jetons. Ne pas copier le secret de bootstrap ou le cookie dans un rapport. Pour renouveler sans perdre le store fictif, ouvrir un **second** terminal dans le même dépôt, avec le profil temporaire exact et le port affichés (le premier terminal reste actif) :

```powershell
.\.venv\Scripts\python.exe -c "from pathlib import Path; from types import SimpleNamespace; from ai_studio.auth import login_url; import sys; print(login_url(SimpleNamespace(data_dir=Path(sys.argv[1])/'data'),sys.argv[2]))" "<chemin exact du profil fictif>" "http://127.0.0.1:<port>"
```

Remplacer les deux valeurs entre chevrons, ne jamais viser l'installation réelle. Le CLI utilise un challenge HMAC local sans transmettre la clé maîtresse, sans ouvrir de DB et sans effet externe. Sur un serveur commun ordinaire démarré, la commande native `python -m ai_studio lien` fournit le même type de lien. Aucun changement de clé maîtresse ni migration réelle effectué.

## Contre-essai propriétaire UX-001 (08.00)

Ne pas remplacer ni supprimer l'ancien dossier de recette, ne pas utiliser l'installation réelle. Si le nouveau nom de dossier existe déjà, choisir un autre dossier neuf ; si Git réclame des droits, utiliser le mécanisme de connexion GitHub habituel sans partager de jeton. Lancer uniquement le profil créé par outils.demo_locale, aucun installateur. Le nouveau profil est distinct à chaque lancement, l'ancien reste intact.

1. Noter la référence exacte du terminal (pas de secret), Windows, navigateur, résolution ou largeur utile. Vérifier la vue d'ensemble et les six tuiles, moteur arrêté.
2. Sur la carte à taille normale, relever le bouton « Agrandir la carte » et un bâtiment/son étiquette.
3. Cliquer : le bouton devient « Réduire la carte », la scène SVG s'agrandit visiblement (la recette exige largeur >= 1,49× la largeur normale ; max(150%,1000px)), scroll local de la carte, pas de débordement horizontal global. Vérifier l'alignement des étiquettes aux bâtiments sur ordinateur, la possibilité de sélectionner et de naviguer ; sur mobile, vérifier le comportement prévu des étiquettes.
4. Réduire : bouton initial, dimensions initiales, scroll interne revenu à zéro. Refaire une fois par clavier (Tab puis Entrée/Espace) et vérifier le retour du focus.
5. Avec Edge/Chrome DevTools (F12, Ctrl+Maj+M puis mode responsive) ou redimensionnement de la fenêtre, répéter sur 1920, 1440 et 390 px de largeur utile si réalisables. Noter précisément les tailles non testées, pas de validation présumée. Captures avant/après/réduction sans URL bootstrap, sans contenu de cookie, sans chemin privé.
6. Recharger la page (session existante), naviguer puis revenir au cockpit. Ne pas rouvrir le lien initial à usage unique. En cas d'expiration utiliser le renouvellement documenté dans un deuxième terminal. Arrêter par Ctrl+C uniquement.
7. Renseigner A01/UX-001 dans PARCOURS_MANUEL_WINDOWS.md : OK/échec/non testé, largeur, symptôme et captures. Aucune autre case propriétaire n'est validée par la CI. S6 corrigé et qualifié sur le nouveau SHA ; échéances d'entrée 15/60/600 s, aucun délai global des traitements/réponses. Ne pas effectuer de test agressif sur un profil réel.

Ce contre-essai ne clôture pas à lui seul l'ensemble des 65 contrôles manuels ni ne rend le logiciel exploitable en production.

## Clôture de stabilisation 08.00 — 02/12/2026
La CI du SHA épinglé est complète, P4 Linux et Windows réussis, sept artefacts indépendamment contrôlés. Le propriétaire a déclaré 11/11 UX-001 réussis lors du contre-essai précédent ; aucun nouveau test manuel du SHA S6 n'est présumé. Garder l'ancien dossier et créer le dossier neuf indiqué uniquement si une nouvelle recette est demandée. Aucun installateur définitif, profil réel, migration/restauration ou activation. Les 65 contrôles restent à parcourir dans la recette générale. 08.01 non engagée.
