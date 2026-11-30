# Phase E1 — raccordement R04/R05 dormant, 30 novembre 2026

Prérequis D validé : 35ce0e1 / 46438155354, 7/7, 435 tests par environnement.
Contrat et implémentation consultés en lecture seule sur consolidation-socle-v3
@1f2512645ff2e3b1ca947ed784af8c01b60ca7ba : docs/socle/CONTRATS.md, ai_studio/llm.py, db.py, tests R04/R05.
La branche cloud historique est incompatible (TTL 15 min). FinanceAdapter refuse
avant toute écriture si signatures R05, tables ou identité de base manquent.
Il ne s'agit pas d'une certification de toute future version du socle.

## Architecture
finance.py est un raccordement interne, non enregistré dans Creative, agents,
serveur HTTP ou transport. Aucun appel payant ni secret. Les devis immuables
sont dérivés de la demande persistante Runway simulée, empreinte SHA-256,
version/date tarifaire, modèle, montant entier micro-USD, identité de tâche et
mission. Le devis n'est pas une facture. La validation de simulation ne vaut pas
consentement financier. prepare puis authorize (confirmation explicite et hash)
puis reserve ; les appels internes devront être protégés par le futur point
d'entrée authentifié propriétaire. confirmed=True seul n'authentifie personne.

Le KV de la base commune stocke seulement métadonnées de devis et consentement
(prepared/authorized/consumed), une clé déterministe creative:r05:<job_id>.
Aucun autre registre de soldes, dépenses, réservations, usages ou reçus ; pas de
migration de schéma. L'adaptateur délègue intégralement reserve_fixed, settle_fixed,
mark_uncertain, release, reconcile au BudgetGuard R05. Le reçu est relu dans
budget_operations, jamais recopié. Aucun montant payable de la file de simulation
n'est modifié. R04 calcule les quatre plafonds et compte les dépenses et réserves
communes ; zéro recherche web. Decimal à l'interface, micro-USD entiers en entrée.

Consentement consommé sous BEGIN IMMEDIATE avant reserve_fixed (qui possède sa
propre transaction). Cette séparation est volontaire : crash entre les commits,
refus plafond ou exception => consentement définitivement consommé, pas de
rejeu. Si reçu absent, statut consumed sans état financier : intervention et
audit nécessaires, pas de réservation fictive inventée ni remise à zéro.
Toute opération existante, y compris settled/released, bloque une nouvelle
réservation dans l'adaptateur. La clé est stable à travers les redémarrages.
Ce verrou couvre les appels coopératifs via FinanceAdapter ; le socle historique
R05 seul autorise encore la réutilisation d'une clé terminale. Ne pas utiliser
directement BudgetGuard pour le namespace creative:r05. Avant production, revue
du contrat commun de non-réutilisation globale et coordination maintenance/backup
requises. La vérification de l'état de la tâche et son rattachement n'est pas une
transaction unique avec les mutations externes de la tâche ou de la file cloud ;
pas d'activation avant intégration du verrou de mission/maintenance commun.

## Incertitude et réconciliation
État financier exclusivement issu du reçu R05. Une réponse perdue doit devenir
uncertain ; aucune libération sans refus confirmé, aucune déduction de remboursement
sur annulation. Après redémarrage, seul le rapprochement exclusif du socle peut
résoudre un orphelin. Facture vérifiée + consentement explicite ; montant réel
même supérieur au devis enregistré par R05, divergence refusée, règlement idempotent.
Aucun transport réel ne peut être atteint par cette classe ; le verrou HTTPS
reste inchangé. Pas de déclenchement automatique de réservation dans Creative.

## Recette
CI normale teste le refus du BudgetGuard historique. Deux jobs supplémentaires
Linux/Windows Python 3.11 extraient le commit exact du socle dans un checkout
séparé, copient le module cloud et la recette (sans commit ni fusion), exécutent
les tests sur des TemporaryDirectory. Les tests appellent le véritable BudgetGuard
R04/R05, pas une imitation du registre : quatre plafonds, coût/réserve d'un autre
module, devis immuable, consentement distinct, concurrence, incertitude, crash
entre commits, réconciliation, non-réutilisation terminale, dépassement réel.
Aucune clé, fournisseur, requête métier payante ou données utilisateur.
La CI E1 reste à valider. Avant clôture E : revue contrat et intégration à la
frontière propriétaire, tests interprocessus supplémentaires, coordination avec
le socle et réévaluation de la protection commune contre rejeu terminal.

## E2 — autorisation propriétaire et protections transactionnelles (30 novembre 2026)
E1 validée : eaf4896 / 46440252804, neuf jobs verts, 436 tests par configuration
Python, 10 tests contractuels sur chaque OS, Chromium H.264. Aucun correctif E1.
Socle revérifié et épinglé à a8151a09d65e75699863cf8e48b4ec08544b8f5f. Le contrat R05 seul ne bloque toujours pas
une clé terminale. E2 installe dans la base commune, uniquement après contrôle R05,
un index unique partiel du namespace creative:r05 et des triggers additifs :
insertion liée au consentement consommé et au rattachement courant, identité du
reçu conservée, changement de rattachement ou suppression de tâche avec reçu Creative
refusés (même après règlement pour conserver l'attribution historique). Aucune
nouvelle table comptable, aucune suppression ou correction des données historiques.
Si des doublons préexistent, installation refusée. Le verrou cloud couvre les deux
transactions ; le trigger vérifie le rattachement dans la transaction R05 elle-même.
DB doit conserver son verrou de maintenance commun ; réconciliation utilise le
finance_gate exclusif du socle. Tests de concurrence et d'arrêt brutal os._exit
avant/après réserve, réouverture et réconciliation, mutation intertransactionnelle.
Autorisation et réconciliation exigent la session propriétaire réelle (auth.valid),
confirmation explicite et empreinte ; preuve HMAC du devis liée à la clé locale,
clé jamais persistée dans le devis. Rotation invalide le consentement non consommé.
Révocation définitive possible avant consommation. Routes POST /api/creative/finance/
<job>/prepare|authorize|revoke|status|reconcile derrière cookie, Host, CSRF et Origin
exact obligatoire. Pas de route reserve ni transport ; branche actuelle refuse R05
avant toute écriture. Les tests de la route sur branche historique vérifient les refus.
Les tests contractuels utilisent le vrai socle, sur bases temporaires. Pas de connexion
fournisseur. L'installation des guards n'est pas une migration du socle publiée sur
sa branche ; aucune écriture autre branche. Limites : pas d'écran financier, pas de
recette positive HTTP sur serveur intégré R05, pas de garde contre administrateur SQL/
Python, pas de protection globale pour les clés des autres modules, suppression de
mission non encore protégée, sauvegarde/restauration cloud complète non intégrée.
La CI E2 et les limites de maintenance/restauration restent à vérifier avant clôture.

Première CI E2 46442366694 : les deux recettes contractuelles réelles sont vertes
(16 tests par OS). Les jobs classiques ont rencontré une erreur de syntaxe dans
le contrôle Origin de server.py (échappement de guillemets dans une f-string).
Correction ciblée par concaténation simple, comparaison stricte identique.
Nouvelle CI nécessaire ; pas de clôture E sur les seules recettes contractuelles.

## E2 complément — interface propriétaire et missions
CI 46442683482 / 76215c1 : 9/9 jobs, 437 tests par configuration, 16 R05 par OS ;
neuf journaux consultés. Aucun correctif de régression nécessaire.
Écran séparé de consentement financier par tâche Runway, devis/empreinte, confirmation,
révocation, consultation persistante et rapprochement explicite en micro-USD. Aucun
bouton de réservation ni transport ; refus R05 sur le socle historique testé dans
Chromium. Nouvelle opération view authentifiée sans divulguer preuve HMAC ni secret.
Les triggers protègent aussi les identifiants de tâches, objectifs et commandes et
la suppression des missions liées aux reçus, même terminaux. Recette sur le vrai
socle : serveur HTTP cloud et auth cloud copiés dans checkout CI séparé, DB/LLM/
process_lock du socle inchangés ; création, devis, autorisation, refus CSRF/origine,
révocation, état après redémarrage, rapprochement et idempotence. Réservation locale
fictive en test uniquement. Tests à valider avant clôture E.

## E2 complément — sauvegarde coordonnée hors ligne
backup_bridge.capture(cfg,name) : acquisition exclusive de studio.maintenance.lock
et queue_gate du socle ; accès SQLite en lecture seule ; verrou opération cloud ;
exécution de la vraie capture commune _make_backup(offline=True) dans un nouveau
répertoire de préparation (rétention limitée à ce répertoire) puis copie vérifiée
DB/médias Creative, manifeste SHA-256/taille des deux ensembles. Refus des états
financiers non résolus, des générations/transferts actifs ou incertains, des liens,
des entrées inconnues, des sidecars, des incohérences de devis et médias. Aucune
clé de session incluse par le pont ; les fichiers communs sont ceux du socle.
Publication par renommage sans écrasement ; stages incomplets conservés en cas
d'échec. Pas d'appel automatique ni de suppression d'une sauvegarde existante.
verify(cfg,name) vérifie les deux ensembles. restore_missing_media(cfg,name) ne
restaure QUE le stockage Creative absent, après vérification de l'identité de tout
l'historique financier R05 (réserves, reçus, coûts, consentements Creative). Le
registre commun vivant n'est JAMAIS restauré par cette méthode. Refus si le
stockage existe ou si un seul reçu/consentement diffère, même en cas de catastrophe.
Restauration intégrale du registre commun, restauration sur une autre machine,
intégration à la commande de restauration du socle et protection contre un retour
arrière effectué hors de ce pont restent à finaliser avant E. Les sauvegardes
historiques sont marquées creative_included=false ; restauration historique cloud
refusée si le dossier multimédia existe. Les autres branches restent intactes.
Recette réelle Linux/Windows : capture, restauration non destructive après perte
simulée, refus de maintenance concurrente, état non résolu, corruption, anti-rejeu
après restauration et refus de retour en arrière. CI à vérifier.

Le Repository canonique (data/multimedia/jobs.sqlite3) participe désormais à la
barrière commune de maintenance en lecture partagée pour chaque transaction et
pour toute opération média ; aucun accès coopératif pendant la capture/restauration.
L'ancienne branche sans process_lock conserve la simulation (pont backup refusé).
Tests : vrais MP4 FFmpeg récupérés puis comparés octet pour octet après restauration,
corruption refusée, processus distinct bloqué par maintenance, os._exit juste
avant publication (ancienne copie conservée), reprise avec nouvelle capture.
Commande locale explicite, sur socle compatible :
python -m ai_studio.multimedia.backup_bridge capture NOM
python -m ai_studio.multimedia.backup_bridge verify NOM
python -m ai_studio.multimedia.backup_bridge restore-missing-media NOM --confirm
Moteur et serveur arrêtés ; ne jamais déplacer le registre commun ni l'utiliser
pour recréer un ancien historique financier. Ancienne restauration cloud refusée,
sauvegarde historique explicitement incomplète. Les commandes restent hors HTTP.

## Recette finale E2 — Windows et Chromium R05
46446277416 / a048281 : contrat Linux 25/25, contrat Windows 24/25 ; le seul
échec contractuel Windows est l'égalité de chemin court NTFS RUNNER~1 et chemin
long runneradmin. La restauration renvoie désormais live.resolve(strict=True),
comme Repository.path ; aucune assertion de média ou de reçu supprimée.
Ajout d'une recette Chromium positive dans le vrai checkout R05 épinglé :
devis, consentement distinct, persistance après actualisation, réconciliation
sur réserve fictive créée exclusivement dans le test local, révocation, responsive,
absence de réseau externe. Recette à vérifier avant clôture E.

## Coordination des commandes et récupération financière
Le raccordement CLI intervient avant ouverture/création de la DB. Commandes :
- python -m ai_studio sauvegarder --hors-ligne --creative --nom NOM
- python -m ai_studio sauvegardes --creative
- python -m ai_studio verifier-sauvegarde NOM --creative
- python -m ai_studio restaurer NOM --creative --confirmer
- python -m ai_studio recuperer-finances-creative NOM (inspection seule)
L'assemblage contractuel applique les points d'intégration explicites de
outils/assemble_finance_maintenance.py au checkout temporaire R05 : capture hors
ligne commune routée vers Creative, sauvegardes communes ordinaires marquées
incomplètes, restauration/rollback historiques refusés en présence de preuves
Creative, même si les médias ont disparu. Aucune modification du socle distant.
Une identité aléatoire de profil (pas un registre de montants) lie la base
commune à un marqueur local indépendant des archives. Création atomique sous
transaction ; perte/désaccord ou historique ancien non lié : refus fermé.
Le pont ne copie jamais ce marqueur ni ne recrée une DB financière. Si le
registre a disparu, seule l'inspection de l'archive est autorisée : conserver
les fichiers, rapprocher manuellement les factures et preuves avec le propriétaire,
ne jamais réinjecter un état ancien ni réautoriser automatiquement. Le marqueur
ne prouve pas l'absence de remplacement manuel par un ancien fichier portant la
même identité ; une perte simultanée de toutes les preuves ne peut pas être
résolue de manière automatique. Aucune reprise payante autorisée. Une procédure
de réconciliation externe et vérification de l'historique intégral reste
nécessaire avant activation réelle. Les anciennes installations E2 ayant déjà
des consentements sans marqueur nécessitent une migration contrôlée ; aucun
réamorçage automatique. Tests des commandes réelles, registre manquant/recréé,
marqueur manquant, préservation des reçus et refus force/rollback.
Socle actuel 85b2bf5 relu : réserve R05 et verrou commun restent présents ;
recette initiale conservée sur a8151a0 pour isoler les régressions.

### Compatibilité des archives et import interdit
Le format de capture passe en V2 : l'empreinte inclut l'identité de profil
commune. Les manifestes V1 restent vérifiables avec leur ancien calcul exact,
mais ne permettent plus de restauration automatique (inspection seule).
Aucune ancienne archive n'est supprimée ni réécrite. La garde des restaurations
historiques inspecte aussi le registre de l'archive entrante, même dans un
profil neuf : un registre Creative n'est jamais importé via restore commun.
Si des traces Creative subsistent et que studio.db manque, les commandes
ordinaires n'ouvrent pas une nouvelle base. Tests additionnels V1 et import
sur profil neuf, sans modification des preuves existantes.

## Clôture logicielle E — 30 novembre 2026
3f689d3 / 46449048693 : neuf jobs verts, 438 tests par configuration Python,
30 contrats par OS (17 R05, 2 HTTP, 7 backup, 4 maintenance), Chromium R05
positif. Neuf journaux consultés. Correction alias NTFS validée, aucune
régression nouvelle. E clôturée pour simulation et voies supportées ; F autorisée.
Socle 500f2a412fb9e59cdccc1c44f62d8078668ca4ca relu sans écriture :
réservation, règlement, réconciliation, adoption, table de reçus, verrou
queue_gate, _make_backup identiques ; ancres d'intégration uniques. verify_dir
a évolué ; nouvelle recette F épingle ce socle pour vérification effective.
Les protections E sont celles des interfaces et commandes supportées. Une
restauration manuelle du fichier DB et/ou du marqueur, perte simultanée de
preuves, contournement par code SQL/Python privilégié, réconciliation après
perte physique du registre ou protection globale des autres namespaces sont
des prérequis de production, non des raisons de retarder F simulée. Ne jamais
réinjecter d'anciens reçus ni réarmer une autorisation ; aucun paiement activé.
Écart identifié à la lecture : le serveur HTTP ouvrait DB avant la vérification
de récupération. F inclut contrôle avant ouverture sur HTTP et refus CLI si
marqueur absent avec historique, tests réels supplémentaires. Nouvelle CI
nécessaire pour ces compléments ; preuve E ci-dessus concerne 3f689d3.
