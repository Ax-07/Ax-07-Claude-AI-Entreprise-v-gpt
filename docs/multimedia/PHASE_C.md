# Phase C1 — Runway, contrat simulé (2026-11-30)

Prérequis : phase B clôturée sur f90e566 (workflow 46426752284, 7/7).
Sources officielles consultées le 30 novembre 2026 :
- https://docs.dev.runwayml.com/api/
- https://docs.dev.runwayml.com/guides/pricing/
- https://docs.dev.runwayml.com/guides/models/
- https://docs.dev.runwayml.com/assets/inputs/
- https://docs.dev.runwayml.com/assets/outputs/
- https://docs.dev.runwayml.com/api-details/sdks/
- https://docs.dev.runwayml.com/errors/task-failures/
- https://dev.runwayml.com/endpoints/image_to_video?modelId=gen4_turbo

API HTTPS officielle api.dev.runwayml.com, Authorization Bearer, X-Runway-Version
2024-11-06 ; SDK runwayml / @runwayml/sdk. Aucun SDK ni secret ni HTTP réel installé.
GET /v1/organization : diagnostic sans génération ; POST /v1/text_to_video,
POST /v1/image_to_video : identifiant UUID ; GET /v1/tasks/{id} : statut/éventuelle
progression, poll au moins 5 s ; DELETE /v1/tasks/{id} : annulation ou suppression.
204 ne garantit ni arrêt effectif ni remboursement. Un GET actif ne supprime pas
la course avec DELETE. Aucun DELETE réel ici ; refus d'annuler un état terminal
connu et nouvelle lecture avant demande. État financier inconnu après annulation,
échec ou réponse perdue ; ne jamais déduire une dépense nulle. Pas de POST rejoué.

## Catalogue tarifaire standard
1 crédit API = 0,01 USD (hors taxes). Gen-4.5 : 12 crédits/s (0,12 USD/s),
texte ou image, 2–10 s ; Gen-4 Turbo : 5 crédits/s (0,05 USD/s),
image uniquement, sous-ensemble prudent 5/10 s. Formats 1280:720 et 720:1280,
960:960 seulement image. Pas de format HDR/pro, routeur, audio ou supplément.
Gen-4.5 5 s = 60 crédits/0,60 USD ; Turbo 5 s = 25 crédits/0,25 USD.
Tarifs datés, en micro-USD entiers, estimation non contractuelle, non facture.
Autres ratios et durées non exposés dans ce lot. Les entrées Runway restent
enabled=False dans le catalogue et Service refuse toujours toute demande Runway.
La version de devis démo reste inchangée pour préserver les demandes existantes.
Le catalogue Runway n'est pas une autorisation de dépense.

## Adaptateur
RunwayAdapter exige exactement FixtureTransport, aucun transport réel ou SDK.
build_request valide le modèle, les paramètres, la taille du prompt en UTF-16 ;
seule la référence fictive autorisée fixture-image est admise (URL .invalid
non résolue, aucune image privée). La fixture scriptée reproduit les réponses REST.
PENDING/THROTTLED -> accepted, RUNNING -> running (progression réelle de la fixture
seulement), SUCCEEDED -> succeeded si URL valide, FAILED/CANCELED -> terminal.
Réponse inconnue ou incohérente -> uncertain, 429/5xx poll -> refus temporaire
sans POST ; pas de boucle de retry. Le délai de poll est local à l'instance.
Pas de clés, pas de sortie brute ou URL signée dans Task. Pas de réconciliation réelle.

## Téléchargement
L'URL officielle de résultat est temporaire (24–48 h). Politique C1 en simulation :
HTTPS exclusivement, hôte exact de l'exemple officiel, port 443, pas d'identifiants,
fragments ni redirections ; tous les IP simulés publics, pair simulé dans la liste,
type video/mp4, taille annoncée et réelle <=4 Mio, chunks <=64 Kio, quota 128 Mio,
répertoire privé et noms opaques, fichier partiel conservé, FFprobe CPU H.264
dimensions/durée, empreinte SHA-256 et publication sans écrasement. Les tests
produisent un vrai MP4 avec FFmpeg et simulent les réponses réseau. Aucune DNS
ou connexion réelle ; ce contrôle ne constitue PAS une preuve de pinning réseau
effectif. Le CDN officiel peut utiliser d'autres hôtes : ne pas élargir à *.cloudfront.net
sans politique approuvée. Avant activation : transport TLS réel avec résolution
et pinning avant connexion, contrôle du pair et du certificat, délais, taille
et redirections, sandbox FFprobe, limite totale de stockage et restauration commune.

## Limites / suite
C1 est la bibliothèque contractuelle ; C2 raccorde explicitement la simulation
à la file B (voir ci-dessous). Ne pas exposer aux agents.
Les URL ne sont pas persistées, une nouvelle lecture GET est nécessaire.
Le futur transport sécurisé réel reste désactivé et non implémenté.
Aucune génération réelle avant E, validation humaine et autorisation explicite.
Pas de frais API, pas de facture observée, pas de validation production.
Tests : python -m unittest discover -s tests -p "test_multimedia*.py" -v.

## C2 — simulation persistante, migration additive v3
RunwaySimulationService accepte exactement RunwayAdapter à transport fixture.
create_runway_simulation est une entrée locale explicite ; Service.create continue
de refuser Runway et le worker démo ne peut acquérir les tâches Runway.
Même jobs/events et même verrou OS que B ; table runway_simulations (FK) pour
devis indicatif, version, progression, horodatage du dernier GET et annulation.
upper_microusd reste zéro (aucun montant payable). Aucun solde ni comptabilité.
Validation démo obligatoire, identité propriétaire non authentifiée à ce stade.
Une seule tâche active ou incertaine pour les deux workers ; aucun POST rejoué
après interruption. Les appels explicites submit de l'adaptateur sont aussi
dédupliqués en mémoire ; la vraie frontière persistante est le service.
Le délai de 5 s est conservé en SQLite, refus si horloge recule. Après redémarrage,
le transport simulé doit être réinjecté ; les réponses fixtures ne sont pas persistées.
Annulation : marque uncertain avant lecture/DELETE, une seule tentative durable,
204 n'indique ni arrêt ni remboursement ; résolution explicite de simulation
uniquement via resolve_demo_uncertain. Aucun DELETE réel.
Téléchargement : refresh GET du résultat, mêmes media_attempts, trois essais,
token opaque de la tentative, quota partagé, vérification du média déjà publié
sans re-téléchargement ; fichiers partiels conservés. Une coupure ne rejoue pas POST.
Les URL signées et données d'erreur brutes restent hors SQLite. Pas de cache durable
des URL ; actual_microusd reste inconnu/non applicable. Arrêter anciennes versions
avant migration ; sauvegarde, finance, auth et transport réel restent bloquants.

Le transport fixture vérifie le contrat des en-têtes (version, JSON, marqueur
Bearer fictif fixe, qui n'est pas une clé API). La résolution d'une incertitude
utilise également le verrou OS ; aucun règlement pendant une annulation active.
Un test de bout en bout FFmpeg/FFprobe contrôle le résultat persistant et la
réouverture sans requête supplémentaire.

## C3 — transport HTTPS préparé, verrouillé (2026-11-30)
C2 validée sur 530daed / workflow 46429629810 : 7/7, 401 tests par configuration
Python, 46 tests cloud. Les journaux des six jobs Python sont OK.
Nouveau module runway_https.py : transport dormant, exclu de RunwayAdapter et
non enregistré dans le service. Les entrées publiques refusent AVANT lecture
de secret ou DNS. Aucun drapeau, booléen ni clé ne peut l'activer.
Implémentation privée testée exclusivement par mocks : routes API fixes et UUID
validés, DNS du socle net.resolve avec validation stricte de toutes les IP,
connexion socket directe à une seule IP numérique, contrôle du pair avant/après
TLS, SNI du nom attendu, vérification certificat/hostname par SSLContext standard,
TLS >=1.2, aucun proxy ni redirection, aucun retry automatique. Délais totaux
20 s API / 30 s média, délais socket restants, watchdog de shutdown, un seul
thread DNS bloqué possible par processus (la résolution OS n'est pas annulable).
Taille JSON 256 Kio / vidéo 4 Mio, Content-Length unique obligatoire pour 200,
encodage identity, refus des réponses chunked/compressées/partielles, MIME attendu,
lecture en blocs <=64 Kio, JSON strict (clés dupliquées et NaN refusés).
Les erreurs HTTP ne renvoient pas de corps fournisseur, les exceptions sont
normalisées. Secret seulement RUNWAYML_API_SECRET au dernier moment, jamais
persisté ni envoyé au CDN, aucun cookie ou Authorization sur téléchargement.
Aucun certificat, DNS, socket ou requête réelle testés ; pas de secret réel utilisé.
Le transport n'est PAS activable par l'interface ni par la configuration.
Limites : restrictions Content-Length, taille et CDN à revalider avant production ;
aucune preuve réelle de compatibilité TLS/CDN, aucun streaming de gros médias,
secret en mémoire Python non effaçable de manière garantie ; watchdog dépend du
système OS ; DNS bloqué peut monopoliser le créneau jusqu'au retour système.
La phase E et l'autorisation humaine restent des prérequis absolus à toute
activation ; raccordement réel uniquement après revue distincte de ce verrou.
Tests : python -m unittest discover -s tests -p test_multimedia_https.py -v.
Clôture C conditionnée à la CI C3, pas de phase D avant sa validation.

## Clôture logicielle et audit — 2026-11-30
CI 46431084353 / 2dfd98a : 7/7 réussis ; 419 tests sur chaque configuration Python,
18 tests HTTPS mockés dans chacun des six journaux. Aucun échec. Phase C clôturée
pour le périmètre simulé, pas pour l'activation réelle. Audit : appels directs aux
fonctions privées pouvaient contourner le verrou public ; défense en profondeur
ajoutée aux trois points wire (_api_request, _download, _exchange) et test étendu.
Les mocks neutralisent explicitement le verrou seulement dans les tests internes.
Aucun chemin réseau enregistré dans Creative. Revalidation CI de ce durcissement
avec D1 ; aucun droit d'activation, même par configuration ou secret présent.
