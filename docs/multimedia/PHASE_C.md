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
C1 est une bibliothèque contractuelle isolée, pas encore intégrée à la file SQLite B :
les IDs et états Runway sont en mémoire de l'adaptateur ; pas de persistance,
pas de reprise durable, pas de déduplication des appels explicites submit ni
download, pas de cache durable des URL. Ne pas exposer l'adaptateur aux agents.
Prochain lot C2 : raccorder une simulation Runway à la file persistante avec
devis séparé, idempotence, stockage des états et récupération après crash,
puis raccordement de la politique réseau au transport sécurisé (toujours désactivé).
Aucune génération réelle avant E, validation humaine et autorisation explicite.
Pas de frais API, pas de facture observée, pas de validation production.
Tests : python -m unittest discover -s tests -p "test_multimedia*.py" -v.
