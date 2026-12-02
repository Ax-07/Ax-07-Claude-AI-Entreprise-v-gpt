# Parcours manuel Windows / VS Code — Command HQ V3
Statut : plan de recette, aucun résultat utilisateur enregistré. Avant tout essai, la tête retenue doit avoir une CI verte et le parcours Windows doit être vérifié. Utiliser uniquement le profil neuf de `outils.demo_locale` et les adresses .invalid. Ne jamais copier de secrets, données réelles ou médias tiers. Ne jamais partager le lien de session. Ne pas utiliser main, un installateur ni les commandes de démarrage du moteur.
    
## Préparation et fiche de résultat
Suivre [RECETTE_LOCALE.md](RECETTE_LOCALE.md) : dépôt séparé, Python 3.11 x64, venv et dépendances verrouillées, FFmpeg et FFprobe réels, VS Code. Exécuter la tâche « Command HQ V3 — recette locale fictive » ou la commande du guide. Noter SHA Git, version Python/FFmpeg/FFprobe, OS, écran, date, chemin privé (à conserver localement), identifiant de session de recette non secret. Ne jamais noter l'URL de connexion. Pour chaque ligne : OK / KO / BLOQUÉ / NON DISPONIBLE, observation, étapes de reproduction, capture expurgée. Un refus prévu n'est pas un échec. Aucun passage à la production n'est déduit.

## A — Pilotage et ressources
| ID | Interface / manipulation | Attendu |
|---|---|---|
| A01 | Vue d'ensemble, ville de l'entreprise ; changer de page, retour navigateur et rechargement | Carte, activité et navigation cohérentes ; aucun moteur démarré |
| A02 | Équipe IA : carte/table, fiche agent, tâches, états | Données locales, aucun lancement d'agent |
| A03 | Objectifs : créer un objectif fictif et critères, relire, consulter tâches | Mutation locale autorisée, historique et mission visibles |
| A04 | Missions : ouvrir mission fictive et commande, examiner progression, consigne locale | État persistant, aucune exécution agent |
| A05 | Centre de décisions : ouvrir la décision de brief fictif, traiter la décision sans effet externe | Décision locale ; jamais valider un paiement, envoi ou publication |
| A06 | Tâches et recherche/tri, tâche Diagnostic fictif | État bloqué explicite ; pas de relance moteur |
| A07 | Clients et commandes : afficher commande fictive, étapes et références | Lecture locale, montant de test, aucune livraison réelle |
| A08 | Prospection : En cours, Clos, Tous, recherche, fiche | Deux fixtures, STOP dans Clos et Tous, aucun contact externe |
| A09 | Messagerie : ouvrir message fictif, navigation et recherche | Aucun accès IMAP ni envoi |
| A10 | Finances : indicateurs, coûts et reçus disponibles | Zéro dépense réelle ; aucune autorisation positive |
| A11 | Documents : ouvrir rapport-demo.txt, explorer dossiers de recette | Seulement données fictives ; pas de fichier réel importé |
| A12 | Journal d'activité : recherche/filtre, erreurs et historique | Pas de secret ni de lien de connexion dans les preuves |
| A13 | Intégrations : consulter fournisseurs, voix et chaînes | Clés absentes ; consultation externe et modifications sensibles refusées |
| A14 | IA locales : état des moteurs, dépendances, files | Aucun ComfyUI/TTS ou agent démarré |
| A15 | Maintenance : état et sauvegardes disponibles | Aucune restauration ou migration réelle ; contrôles P0/P2 via recettes dédiées |
| A16 | Paramètres et retour au cockpit, fenêtre étroite / 1440 px, clavier, focus | Navigation lisible ; changements non autorisés refusés |
| A17 | Conversation / chat : ouvrir historique ; créer fil fictif si disponible | Aucun appel IA ; ne pas demander de génération réelle |

## B — Studio ordinaire et Creative
| ID | Interface / manipulation | Attendu |
|---|---|---|
| B01 | Studio vidéo > Montage natif · démo isolée > Montage fictif | Projet révision 2 et média bleu local ; aucun média réservé dans ce projet |
| B02 | Ouvrir montage, moniteur, lecture, pause, recherche temporelle, plein écran | Aperçu réel du clip synthétique |
| B03 | Sélectionner clip, inspecteur, déplacement, scission à 1 s | Modifications natives, nouvelle révision |
| B04 | Undo, redo, historique et rechargement | Révisions conservées, aucune perte |
| B05 | Ajouter piste vidéo/audio/texte/sous-titres, verrouiller/masquer/muet, modifier uniquement une copie ou le montage ordinaire | Commandes valides ou refus explicite |
| B06 | Nouveau projet, dupliquer, nom, format, bibliothèque, import du seul fichier synthétique du profil | Pas de média tiers ; références exactes et états persistants |
| B07 | Arrangements, modèles, historique et révisions | Utiliser un modèle fictif ; aucun droit positif sur une source Creative |
| B08 | Exports FFmpeg locaux : voir export validé, ouvrir fichier MP4 exact imprimé au terminal | Véritable export ordinaire déjà calculé ; lecture du fichier local |
| B09 | Mettre en file puis annuler un nouvel export ordinaire | Transition native ; aucun worker permanent ni traitement réel supplémentaire |
| B10 | Creative Cloud : sélectionner Demo, texte→vidéo, devis, préparer, confirmer simulation, soumettre, suivre, récupérer, historique | Devis payable zéro, média vérifié et identifiant job |
| B11 | Répéter avec image, voix fixture et transcription fixture ; tester annulation ou état incertain si disponible | Aucun appel Runway/ElevenLabs réel ; pas de lecteur générique réservé |
| B12 | Studio / Creative — espace propriétaire : sélectionner projet et jobs affichés au terminal ; consentement, transfert, placement et plage | Identités et versions natives, aucun droit d'exploitation |
| B13 | Éditeur scoped : moniteur vidéo/image/audio, modifier plage, undo/redo et historique | Aperçu autorisé seulement, octets vérifiés ; pas d'export Creative |
| B14 | Révoquer un consentement puis tenter lecture du média concerné ; recharger | Refus persistant ; aucune réintroduction d'accès générique |
| B15 | Essayer de mettre en file un rendu Creative réservé, ou action financière réelle indisponible | Refus attendu ; ne pas contourner ni saisir de vraie clé |
| B16 | Revenir aux projets puis au cockpit | Navigation et état cohérents |

## C — Automation Center
| ID | Interface / manipulation | Attendu |
|---|---|---|
| C01 | Ouvrir Conception fictive, créer brouillon désactivé | Aucun workflow activé réellement |
| C02 | Ajouter/relier blocs, déplacer, modifier paramètres, vérifier graphe invalide puis corriger | Validation et version CAS natives |
| C03 | Enregistrer, révisions, comparer/dupliquer, recharger | Brouillon et historique conservés |
| C04 | Simuler, avancer explicitement, lire étapes et diagnostic, annuler si proposé | Aucune tâche agent réelle ; résultats fictifs |
| C05 | Registre agents/équipes et affectations, modèles et instances si présents | Paramètres fictifs et versionnés |
| C06 | Calendrier/événements : choisir Europe/Paris, calculer occurrence ou déclenchement fictif explicite | IANA disponible ; aucun scheduler permanent |
| C07 | Connecteurs/dossiers et reçus : inspecter simulation, lien et refus | Aucun envoi, achat, publication ni coût réel |

## D — CRM et cycle commercial
| ID | Interface / manipulation | Attendu |
|---|---|---|
| D01 | Sales Center CRM : deux prospects projetés, contact démo, référence historique, filtre Opposés | STOP préservé ; identifiants locaux au store, pas de synchronisation commune |
| D02 | Créer contact test@example.invalid, modifier nom/profil, tags et entreprise fictive | Révisions natives, historique ; adresse non fictive refusée |
| D03 | Recherche, filtres, pagination, tri, lookup exact, édition de fiche suivante | Résultat et compteurs cohérents |
| D04 | Fusionner deux nouvelles fiches fictives, opposition et archivage selon confirmations | Preuves et alias conservés ; opposition irréversible |
| D05 | Import/export CSV et XLSX de petites données .invalid, versions disponibles, dossier droits et références | Aucun transfert extérieur ; refuser colonnes/adresses invalides |
| D06 | Preuves déclaratives et conservation, revue, retirer preuve fictive | Déclaration locale ≠ consentement réel ; opposition conservée |
| D07 | Pipeline : opportunité montage fictif, créer autre opportunité, déplacer étape, montant, priorité, rappels | Versions cohérentes, aucun envoi ; étapes terminales protégées |
| D08 | Pipeline : filtres, indicateurs, horizons, cohortes, historique | Valeurs calculées à partir des données fictives |
| D09 | Catalogue : créer brouillon d'offre, dupliquer/versionner, examiner avis et décision locale | Aucun produit réellement publié |
| D10 | Devis : contact, lignes et montants, sauvegarde/version, aperçu/qualité PDF si disponible, conversion fictive | Documents et centimes cohérents, aucune transaction |
| D11 | Commande fictive : mission, soumission livrable texte fictif, revue qualité et historique | Aucun envoi ; ne pas confondre décision de démo et autorisation réelle |
| D12 | Facturation : plan, événement simulé, facture/document, états et export si disponibles | Aucun Stripe, aucune facture réelle ; euros fictifs |
| D13 | Indicateurs commerciaux, filtres périodes, export JSON | Calculs locaux, pas de données réelles |
| D14 | Support : ticket fictif, transitions, retour client, réclamation, rectification, redélivrance simulée et historique | Traçabilité versionnée ; aucune communication externe |
| D15 | Marketing : marque préparée, campagne, contenu, calendrier et filtres | Brouillon sans publication |
| D16 | Marketing : préparer contenu, enregistrer texte, approuver texte local avec motif, prévisualiser dossier transfert | Relecture locale, aucune autorisation externe |
| D17 | Marketing : tester email, social, web et vidéo, historique | Dossiers distincts ; G4 composition native hors HTTP seulement, ne pas inventer de lien live |
| D18 | Passer CRM → Pipeline → Catalogue → Facturation → Support → Marketing puis revenir | Store Business temporaire commun aux écrans, état conservé pendant session |

## E — Sécurité, arrêt et critères de non-régression
| ID | Interface / manipulation | Attendu |
|---|---|---|
| E01 | Ouvrir 127.0.0.1 sans session dans une fenêtre privée, ne pas transmettre URL d'origine | Authentification exigée |
| E02 | Vérifier intégrations sans clé et refus des fonctions d'envoi/paiement/publication | Aucun effet externe ; ne pas entrer de clé |
| E03 | Vérifier que les vues et références de médias réservés suivent la révocation (B14) | Pas d'octets via route générique |
| E04 | Vérifier refus ou indisponibilité sauvegarde/restauration réelle, activation, worker permanent, migration | Protections non contournées |
| E05 | Arrêter par Ctrl+C ; vérifier arrêt serveur, profil synthétique conservé et store commercial temporaire supprimé lors d'un arrêt normal | Aucun service persistant ; ne pas supprimer un dossier réel |
| E06 | Relancer tâche : nouveau répertoire privé, données fixtures neuves, pas de réutilisation | Pas de synchronisation ancienne ni restauration |
| E07 | Relever erreurs console éventuelles sans copier de secrets ou clés | Dossier de défauts reproductibles et priorisés |

## F — Hors recette interactive
Les ports autonomes Distribution (première configuration, licence fixture, update simulé, support et shell desktop) sont qualifiés séparément dans leur périmètre lecture seule ; pas de lancement d'installateur, ni d'activation. Les protections P0/R05/R07/R09/P2, l'intégrité cryptographique, les refus rollback et les préimages G4 sont examinés dans les recettes natives sur fixtures, pas par une simulation visuelle. Les fonctions verrouillées (dépenses, transports, moteur permanent, migration/restauration réelle, droits et rendu Creative réservé, mise à jour ou activation commerciale) sont exclues de toute exécution réelle. Leur disponibilité commerciale nécessitera validation du propriétaire et exigences opérationnelles distinctes. Les limites éventuelles de chaque écran doivent être notées NON DISPONIBLE, pas dissimulées par un succès général.

## Décision de sortie
Aucune ligne n'est précochée. Les anomalies bloquantes sont corrigées avant nouvelle qualification, et les fonctions indisponibles sont distinguées des refus intentionnels. Ce parcours ne clôture pas le chantier ; il sert à valider l'ergonomie et la cohérence sur le PC du propriétaire avant tout installateur définitif.

### Anomalies constatées pendant la recette utilisateur
- UX-001 (A01) : « Agrandir la carte » sans effet attendu, dix autres sous-contrôles de la vue d'ensemble déclarés réussis. Correctif : zoom proportionnel et calque des étiquettes commun. Contre-essai propriétaire déclaré réussi le 02/12 ; voir résultat ci-dessous.

## Contre-essai ciblé 08.00 — A01 / UX-001

Référence de code : `66991bb085cf0e3bc1919501b38d1b21563fa3c7`, CI 46761695351 (9/9, 4392 unittest, sept ZIP vérifiés). La recette réelle Linux et Windows 3.11 vérifie 1920/1440/390, agrandissement >=1,49×, scroll local sans débordement global, étiquettes alignées à 1 px sur ordinateur, réduction et scroll remis à zéro. Le contre-essai propriétaire déclaré réussi le 02/12 est consigné ci-dessous. Suivre RECETTE_LOCALE.md, profil neuf uniquement.

| Largeur utile | Agrandir / aligner / défilement local | Réduire / retour normal | Clavier / sélection | Résultat propriétaire |
|---|---|---|---|---|
| 1920 px | à tester | à tester | à tester | non testé |
| 1440 px | à tester | à tester | à tester | non testé |
| 390 px | à tester | à tester | à tester si applicable | non testé |

Noter navigateur, résolution, SHA, captures expurgées et symptômes. Le premier test A01 antérieur reste historique (10/11 sous-contrôles déclarés OK, zoom non conforme). Aucune validation présumée des 65 points. Historique du contre-essai ; décision 08.00 ci-dessous.

### Résultat propriétaire du 02/12/2026
Le propriétaire déclare 11/11 contrôles UX-001 OK : cockpit, boutons agrandir/réduire, bâtiments réellement agrandis, étiquettes alignées, défilement interne, absence de débordement global, sélection, retour normal, clavier et rechargement. Aucun défaut signalé. Largeurs manuelles et SHA exécuté non précisés ; tableau par largeur conservé non testé faute de détail. Déclaration enregistrée dans PR #9 commentaire 7340908914. Pas de validation des autres contrôles. Le correctif S6 a ensuite été qualifié sur 3f3c23ac11dd981fbd033bc2eb49eb347eb5add8 (CI 46851869162, 4410/4410, 9/9, 7 ZIP). Les smokes de carte 1920/1440/390 sont requalifiés sur ce SHA. 08.00 clôturée dans son périmètre technique le 02/12/2026, 08.01 non engagée. Pas de nouveau test manuel du SHA S6 présumé, aucun autre contrôle coché ; conserver l'ancien dossier et suivre le guide épinglé pour une recette ultérieure.
