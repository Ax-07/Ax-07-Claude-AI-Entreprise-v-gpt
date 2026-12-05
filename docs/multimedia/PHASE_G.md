# Phase G — ElevenLabs exclusivement simulé
Prérequis F : 635ecc8 / 46454426799, 9/9 jobs, 446 tests par configuration,
32 contrats par OS et Chromium PNG/R05 positifs. F clôturée.
## Sources et frontière
Documentation publique consultée le 30 novembre 2026 :
- https://elevenlabs.io/docs/overview/intro/
- https://elevenlabs.io/docs/overview/capabilities/text-to-speech
- https://elevenlabs.io/docs/overview/capabilities/sound-effects
- https://elevenlabs.io/docs/overview/capabilities/music
- https://elevenlabs.io/docs/overview/capabilities/dubbing
- https://elevenlabs.io/docs/overview/capabilities/speech-to-text
- https://elevenlabs.io/pricing/api
Ces pages décrivent les capacités réelles, pas des droits d'accès acquis.
Tarifs commerciaux non intégrés : aucun plafond réel certifié par ce chantier.
La synthèse existante ai_studio/tts.py a été relue : réutilisation de la
référence EL_MODEL en métadonnée, sans modification de ce module. speaker,
_key, _get, _post et BudgetGuard historique ne sont jamais appelés par G ;
le parcours existant possède un transport et une réservation réels, interdits
pour cette recette. Pas de second moteur de synthèse réelle. Aucun SDK ajouté.
## Catalogue simulé
Fournisseur elevenlabs, identifiants fictifs fermés : fixture-tts
(text_to_speech), fixture-sfx (sound_effects), fixture-music (text_to_music),
fixture-dubbing (dubbing), fixture-dialogue (text_to_dialogue). Toutes les
entrées ont enabled=False dans le catalogue réel. Seul estimate_local et
le fournisseur ElevenLabsFixtureProvider acceptent les couples modèle/mode
fermés ; coût fictif 0, coût commercial inconnu, live_enabled=False.
Référence voix A/B fictive, source audio fixe ou dialogue A/B selon mode.
Aucune voix réelle, aucun clonage, aucun import local/externe, aucune URL.
Transcription explicitement indisponible : contrat de sortie textuelle
distinct encore à développer. Image/vidéo ElevenLabs facultatives désactivées.
## Production des WAV et sécurité
WAV PCM16 LE, mono 16 kHz, 2/5/10 secondes, en-tête RIFF canonique,
taille 44+32000*durée ; signaux sonores déterministes entiers, non vocaux,
sans imitation de voix ni de musique existante. Pas de modèle IA ou synthèse
réelle. Le texte intervient dans une graine de motif, pas en clair dans le WAV.
Même file, verrou, version G indépendante, confirmation humaine, états,
scénarios de refus/attente/incertitude, annulation et réconciliation fictive,
même stockage et quotas. Aucune nouvelle table ni moteur financier.
Validation taille/en-tête/format/durée, SHA-256, publication sans écrasement,
réessai transfert indépendant, preview audio/wav authentifiée et ranges,
nosniff/no-store. Lecteur HTML audio sans autoplay ; lecture par action humaine.
Sauvegarde commune prend en compte fixture.wav/result.wav et vérifie structure
et empreinte avant restauration du stockage manquant ; registre R05 préservé.
## Recette
Huit tests Python supplémentaires : catalogue fermé, PCM décodé par wave,
validation structure, persistance, transfert/incertitude, concurrence audio
image vidéo, API consentement/ranges/secret/absence de dépenses et refus
clonage/références externes. Test contractuel WAV restauré octet pour octet et
corruption refusée. Chromium lecture réelle, persistance, responsive, recettes
PNG/MP4/R05 maintenues. Attendus 454 tests par configuration, 33 contrats par OS.
G reste ouverte jusqu'à validation intégrale ; transcription et raccordement
bibliothèque Studio restent à traiter selon périmètre, pas de qualification
commerciale ni activation réelle.

## Finalisation G — transcription et correction WAV
CI 46456985398 / 09f697f : 33 contrats par OS et Chromium WAV/PNG/R05 réussis.
Le test test_real_pcm_for_each_mode_and_duration révèle 4 empreintes pour 5
modes. Doublage et dialogue partageaient une formule de période ; dialogue
utilise maintenant une plage distincte. Assertion originale conservée,
anciens médias vérifiés jamais réécrits.
Transcription fixture-stt : format json_transcript_v1, durée source fixe 2 s,
références audio A et B fermées, version tarifaire distincte, zéro payable.
Contrat creative.transcript.fixture.v1 : simulated=true, recognized_speech=false,
source id/sha256/taille/durée/MIME (WAV de référence effectivement rendu),
langue fr/en, texte prédéfini et deux segments bornés en millisecondes.
Ce texte ne résulte pas d'une reconnaissance vocale ; le prompt ne devient
jamais le résultat. Aucun upload, URL, chemin, transport ni secret.
JSON canonique borné à 4096 octets, vérification exacte du contrat, SHA-256,
publication dans le même media_attempts et même stockage, aperçu authentifié,
texte affiché via noeuds DOM, pas d'injection HTML. Sauvegarde/restauration
avec contrôle du résultat et de sa référence. Tests de concurrence, retry,
corruption, idempotence, API et Chromium. 458 tests Python et 34 contrats/OS
attendus ; clôture G conditionnée à la CI corrective. H non engagée.

## Correction de la préparation CI Windows
46459057868 / 2943f47, tentative 1 : Linux 3.10/3.11/3.13 à 458/458,
correction collision WAV et quatre tests transcription réussis ; contrat Linux
34/34 et Chromium WAV/JSON/PNG/R05 positifs. Windows 3.11 et contrat Windows :
choco install ffmpeg exit 1. Windows 3.13 : installation apparente mais
ffmpeg/ffprobe None ; 458 tests lancés, 7 failures, 2 errors et 12 skips média,
causés par l'absence des exécutables (ffmpeg_unavailable / WinError 2).
Les recettes audio/transcription passent dans ce job. Aucun code métier changé.
Reprise du principe de garde CI du Studio 67d4234, lecture seule : PATH
Chocolatey explicite exporté, trois tentatives maximum, erreurs visibles,
vérification réelle de FFmpeg et FFprobe, génération H.264 et sondage local,
refus de skips média dans les suites et la recette de sauvegarde. Même tests,
aucun mock média, aucune modification du socle ou du Studio. La concurrence CI
Cloud conserve la relance active plutôt que de l'annuler lors d'un correctif.
Clôture G uniquement après preuves suffisantes, H conditionnelle.

Bilan définitif tentative 1 : Windows 3.10 également 458/458 ; 6/9 jobs
verts, trois échecs Windows liés à FFmpeg. Neuf journaux lus. Relance des
jobs échoués acceptée sur le même SHA, tentative 2 en cours au relevé.
Studio 67d4234 relu : import_locked, transfer_media et provenance v2 limités
au transfert d'image socle approuvée ; aucune licence implicite. Socle
57b09b0 relu : module_coordination en précontrôle, module_maintenance refuse
les stores dédiés non couverts, require_safe_restore vérifie témoin P2.
H devra respecter ces frontières ; pas de transfert ni capture globale
engagés avant clôture G. Aucune écriture sur ces branches.

## Clôture logicielle G — 30 novembre 2026
46459057868 / 2943f47 (tentative finale) et 46461405333 / acd6310 :
18/18 jobs réussis, 18 journaux récupérés, six suites de 458 tests chacune
pour chaque workflow, 34 contrats R05 par OS et par workflow (17+3+10+4),
zéro skip média dans les suites finales. Garde H.264 réel exécuté sur la CI
corrective ; versions FFmpeg/FFprobe 8.0.1 Linux et 9.1 Windows.
Chromium : PNG réel décodé, WAV réellement lu, transcription JSON fictive
persistante, réconciliation R05 ; artefact correctif 15398822853.
G clôturée sur le périmètre fictif. Aucun appel payant ni activation réelle.
H engagée sur le contrat source, sans modification des branches voisines.
