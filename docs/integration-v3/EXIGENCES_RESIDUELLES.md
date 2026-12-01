# Registre des exigences ouvertes
| Sujet | État | Porte |
|---|---|---|
| Preuves A (journaux, artefacts, CI propre) | qualifiées sur 982ad5a ; CLOTURE_A.md | A clôturée (périmètre documenté) |
| Exhaustivité des cahiers originaux non retrouvés | ouverte, rapprochement si documents fournis ; aucune certification des exigences absentes | avant qualification métier correspondante / F |
| Provenance Creative, autorisation et transfert natifs | bloquant I Studio/H Cloud | B |
| Adoption permanente Automation, worker et distribution | bloquant L | C/G |
| Adoption Marketing et preuve hôte/distribution | bloquant G Commerce | D/G |
| E-commerce complet, emails/réseaux avancés, assistance GPT complète | fonctionnalités non clôturées, inventorier exigences exactes avant extension | après convergence |
| Ville/UI, historique, sécurité, sauvegardes globales, performance | non qualifié sur produit commun | E/F |
| Contrat de distribution global, droits et licences | bloquant G ; J 06 verrouillée | G |
| Installation PC, validation utilisateur, matériel/GPU | non autorisées/non qualifiées | H |
| Conformité, prix, vente, appels payants | non approuvés, hors préparation | décision distincte |
Ne pas assimiler maturité indicative à couverture mesurée. Aucun droit ou effet réel dérivé des preuves simulées. Les cahiers des charges originaux absents et critères non couverts restent explicitement ouverts ; rapprocher ces documents de l'inventaire dès disponibilité, avant qualification des fonctions concernées. A clôturée sur les seuls critères documentés, pas sur une couverture exhaustive.

## Traçabilité détaillée des exigences disponibles
Sources de référence exactes : REFERENCES.md et les fichiers suivants sur leurs SHA. Rapprochement des critères documentés, pas équivalence automatique à un cahier original exhaustif.
| ID | Source | Critère de convergence / limite | Porte |
|---|---|---|---|
| S-P0 | socle/ROADMAP.md, CONTRATS.md, RISQUES.md, AUDIT_FINAL.md | R01/R02/R06 : barrière coopérative, journal v2, refus sidecars/divergence, rétention et minimisation, récupération avant/après publication sur fixtures | B,F |
| S-P1 | mêmes | R03 claim_task CAS ; R04 plafonds atomiques micro-USD ; R05 active/uncertain/settled/released, aucun rejeu aveugle ; R07 décision exacte et usage unique ; R08 reprise contrôlée ; R09 registre et migrations versionnées atomiques | B,C,D,F |
| S-P2 | socle/CONTRATS.md, ROADMAP.md | configuration versionnée, registre fournisseurs, ModuleManifest/Registry/Services, services fermés et témoin, sauvegarde commune ; aucun chargement dynamique | B,C,D,F |
| S-P3 | socle/ROADMAP.md | réponses SQL égales, mesure comparative, UX 375/768/1440, pas de garantie PC | E,F,H |
| S-P4 | socle/ROADMAP.md, PHASE_P4.md | vrai binaire Windows/Linux, profil isolé, Chromium, Setup, notices/SBOM, refus et provenance. P4 historique ne couvre pas produit intégré | A,G |
| ST-B/C | studio/ARCHITECTURE.md, TESTS.md | store natif dédié, CAS et undo/redo historique, média immuable SHA-256, quota et chemins bornés, timeline ticks rationnels, interface éditoriale ; préserver droits déclaratifs | B,E,F |
| ST-D/E/F/G | studio/ARCHITECTURE.md, TESTS.md, PHASE_I.md | aperçu, rendu FFmpeg réel et contrôles FFprobe, audio, titres/transitions, templates, portabilité ZIP et restauration séparée ; coordonner P0 et préserver exports historiques | B,F |
| ST-H/I | studio/PHASE_I.md | propositions/approbations exactes H/E1, refus après révocation, mission/commande/projet actifs, registre de provenance Creative distinct de socle_image v2, vérification native multibase ; aucun droit positif implicite | B |
| CR-A/G | multimedia/PHASE_A.md, PHASE_G.md | catalogue et adaptateurs multifournisseurs, Request borné/estimé, états incertains, vidéo/image/audio/transcription, MP4/PNG/WAV/JSON et Range ; transport de démonstration ; pas d'appel payant | B,F |
| CR-H | multimedia/PHASE_H.md | source exacte consentie et versionnée, CAS concurrent, revalidation des octets sous verrou, révocation, refus de replay, provenance vérifiable par Studio et coordinateur ; assistance GPT complète non démontrée | B, après convergence |
| AU-A/K | automation/ROADMAP.md, CONTRATS.md, FORMAT_WORKFLOW.md | workflows versionnés, éditeur, blocs fermés, simulation pure, budgets et approbations, scheduler désactivé, création agents, templates, connecteurs, supervision, assistant ; aucune exécution réelle | C,E,F |
| AU-L | automation/INTEGRATION_NATIVE.md, ROADMAP.md | 32 sources et trois raccordements, worker existant borné, reprise et CAS, pas de boucle automatique, témoin P2 et contrat commercial explicite distinct licence | C,G |
| CO-B/C/D | business/ROADMAP.md, CONTRACTS.md | CRM organisations/contacts/opposition, imports/exports/fusion et projections ; pipeline/cohortes ; catalogue/devis PDF versionnés, commande non payée et mission en pause | D |
| CO-E/F/I essentiel | business/ROADMAP.md | factures/acomptes/avoirs/règlement et remboursement fictifs, rapprochement exact, indicateurs, 303 métriques, livraison/livrable qualité, tickets et satisfaction fictive ; aucune facture/paiement réels | D,F |
| CO-G | business/MARKETING_HOST_ACCEPTANCE.md, PHASE_G.md | calendrier/marque/campagne/segment, approbation dossier exact, compose_linked email avec reçu simulé, compose_media web/social/video sans reçu ; profils isolés, refus et preuve native | D,G |
| CO-H/I avancé/J/K/L | business/ROADMAP.md | emails/social simulés avancés, support avancé, e-commerce, GPT/workflows et audit intégré : restent à inventorier/développer selon ordre officiel, H non engagée dans branche source | après D, autorisation distincte |
| DI-B/C/D | commercialisation/AUDIT.md, clôtures B/C/D | diagnostic, runtime et paquet, Setup per-user, cycle de vie, unicité et préservation de données ; référence séparée, aucune installation PC | G,H |
| DI-E/F/G/H | commercialisation/clôtures E/F/G/H | onboarding, licence Ed25519 distincte des permissions, mise à jour signée simulée, démo et assistance ; ne pas déduire une autorisation métier | G |
| DI-I/J/K/L | commercialisation/CLOTURE_I.md, PORTES_I.md | dossier I préparatoire seulement, 9 portes production ouvertes/bloquantes, droit/licence/signature et décisions métier non approuvés ; J verrouillée, K PC distinct, L commercialisation distincte | G,H, décisions séparées |
| X-UI | état fonctionnel historique et matrice des conflits | préserver ville interactive, bâtiments, navigation, agents, outils, écrans historiques, source/généré concordants et parcours historiques | E,F |

Le périmètre exact des cahiers originaux n'a pas été retrouvé par deux recherches dans les fichiers du projet ; ne pas déclarer une couverture exhaustive. Les sources Git utilisées sont les critères disponibles de pilotage et doivent être rapprochées des documents originaux si ceux-ci sont fournis. Les fonctions avancées non engagées ne deviennent pas qualifiées par convergence. Ne pas modifier le périmètre autorisé ou les portes existantes.

## Décision A (01/12/2026)
Qualification de référence acquise, voir CLOTURE_A.md. Aucun des critères métiers B-H ni des décisions externes n'est clôturé par cette décision. B non engagée.

## Actualisation B3/B4 initial, 01/12/2026
| Exigence | Preuve / état |
|---|---|
| CR-H, ST-H/I : import réservé, brouillon et aperçu par projet | B1/B2/B3 qualifiés sur références ; B4 initial, 3866/3866 et sept archives ; pas de droits positifs |
| ST-B/C : placement natif et plages | B4 initial qualifié ; B5 rognage, scission, récupération et lecture navigateur candidate |
| R07 : concurrence de création de clé | écart préexistant reproduit sur copie fictive ; adoption native Creative B5, cinq historiques à qualifier |
| ST-D/E/F/G : rendu, droits distincts, UI complète, archive/propositions/templates | 67 historiques qualifiés sur B4 initial, 11/12 E1 supplémentaires candidats ; autres suites et intégration du rendu Creative ouvertes |
| CR-A/G : historique HTTP/finance/maintenance | partie R05 et backup P2 qualifiée sur B4, reste à rapprocher ; aucune activation ni dépense |
A/B1/B2 restent qualifiées sur références. B3 et premier B4 qualifiés, B5 non qualifiée, B ouverte, C non engagée. Voir PREUVES_B4_CI.md et CONTRAT_B5.md. Les exigences originales absentes et décisions externes restent ouvertes.

B6 candidat : ST-B/C historique natif undo/redo exact, ST-D/E/F/G précontrôle technique du dossier de rendu, pas de licence ni d'effet, CR-A/G 17 historiques media/reprise/migrations fictives et simulation Runway. Reste notamment éditeur complet, autorité de droits et revalidation du cycle de rendu, tests HTTP et finance/maintenance ; aucune équivalence à couverture exhaustive.

B5 qualifiée : montage rognage/scission, lecture par 3 plages WAV et récupération restrictive, session atomique et E1, 3977/3977. B6 trois recettes et 17 historiques supplémentaires candidats ; autres contrats finance HTTP et CLI/maintenance non adoptés, aucun contournement P0.

B7 candidat : CR-A/G finance HTTP R05 et CLI maintenance P2 raccordées, 7 historiques à qualifier. ST-B/C montage complet et ST-D/E autorité de droits distincte et conservation versionnée encore ouvertes. Aucune activation ni droits implicites.

ST-B/C B7 : vraie timeline, bibliothèque bornée, inspecteur, titres et undo/redo raccordés en mode Creative, qualification candidate. Moniteur composé sécurisé, autres ports Studio/Creative et droits de rendu restent ouverts ; aucune autorité de licence ni conservation de pièces réelles dans cette intervention.


## Décision B6 (01/12/2026)
CI 46612436389, fe35938eba8859865465cc0fa8de1b05cd3389ad : neuf jobs/journaux, 4097/4097, zéro skip, 102/102 historiques supplémentaires, 18/18 B6 et sept archives indépendantes. Voir PREUVES_B6_CI.md. B6 qualifiée dans son périmètre. B7 reste candidat (4145 attendues). Le montage composé avec aperçu, la conservation versionnée distincte des justificatifs, leur validation juridique et la revalidation multibase du cycle de rendu restent ouverts. Le veto rendu reste inchangé. B ouverte, C non engagée.


## Décision B7 et candidat B8 — 01/12/2026
PREUVES_B7_CI.md : 46616189700, neuf journaux, 4127/4145, 18 erreurs maintenance (3 x6), zéro skip ; finance HTTP originaux 18/18, B7 contexte 6/6, Chromium B2-B7 et P4 réussis ; sept archives contrôlées indépendamment. B7 non qualifiée globalement. Correctif ciblé des prélectures créant WAL/SHM avant garde P0 ; aucune suppression des fichiers auxiliaires. B8 candidat : moniteur natif à sources vérifiées bornées, revalidation et fermeture ; dossier technique versionné dans KV commun avec recontrôle des originaux représentés et vérification de bundle. CONTRAT_B8.md. 4151 exécutions attendues, aucune qualification anticipée. Conservation durable des pièces originales, autorité juridique et raccordement du cycle de rendu restent ouverts ; aucun droit positif. A/B1-B6 maintenues, B ouverte, C non engagée.


## Audit du premier candidat B8 — 01/12/2026
PREUVES_B8_CI.md : CI 46621930498, neuf journaux, 2/9 jobs réussis, 3338 exécutions comptabilisées / 4151 attendues, 3308 réussies, 30 erreurs P2, 813 non atteintes. Chromium B2-B7 et P4 réussis ; B8 erreur d'import uid, aucun rapport B8. Sept ZIP intègres contrôlés sur octets. Deux correctifs ciblés : import du vérificateur B8 uniquement en présence d'une preuve KV avec refus si absent, et uid importé depuis repository. Pas de changement des recettes historiques ou des compteurs. Maintenance B7 et B8 restent à qualifier. CONTRAT_DROITS_RESIDUELS.md : audit du coffre pieces_validees, relecture legal, témoin P2 et effets E1 ; politique candidate, aucune conservation d'originaux opérationnelle ni droit positif. A/B1-B6 restent références historiques ; régression P2 sur candidat, B ouverte, C non engagée. Nouvelle qualification intégrale 4151 obligatoire.


## Décision de qualification P2/B7/B8 et candidat anti-recul — 01/12/2026
CI 46623465788, 38beca9272bc34b6c17de3d2f83e6e4f3dea1a5d : 9/9 jobs, neuf journaux, 4151/4151, zéro skip, FFmpeg/FFprobe réels, Chromium B2-B8 et P4, 18/18 anciennes erreurs maintenance résolues et 24/24 maintenance ; sept archives indépendamment contrôlées, deux ICO et 27 fichiers sources vérifiés sur octets. PREUVES_B8_CI.md. Référence technique acquise. Candidat suivant : ancrer le KV B8 dans le témoin P2 existant sous CAS/transaction et renforcer la recette B8 sans augmenter le compteur. CONTRAT_DROITS_RESIDUELS.md. Aucun original en clair ou conservation opérationnelle, aucun droit, pas de migration ; historiques non scellés refusés. Nouvelle qualification intégrale 4151 obligatoire ; B ouverte, C non engagée.


## Ancrage B8 qualifié et candidat conservation chiffrée — 01/12/2026
CI 46626367459 / 382b4600d1ec18e063dac5a8c1bb98f95d730a0d : neuf journaux, 4151/4151, zéro skip, FFmpeg/FFprobe et Chromium B2-B8/P4 réels, sept ZIP, deux ICO et 27 références contrôlées (PREUVES_B8_CI.md). Témoin B8 qualifié, compatibilité des historiques sur cette référence. Audit six branches : réemploi de cryptography verrouillé de Distribution, ACL D épinglée, coffre commun, P2, identités par descripteur, aucun autre moteur. Candidat local AESGCM avec clé séparée en mémoire, ciphertexts seulement, échéance, inventaire commun archivé et refus de coffre divergent, recette B8 renforcée sans changement de compteur. Contrat et limites dans CONTRAT_DROITS_RESIDUELS.md. Aucun document réel, aucune clé persistée, politique de clés/conservation et effacement, paquet crypto, autorité juridique et effets restent ouverts. Nouvelle qualification intégrale 4151 requise ; veto rendu, B ouverte, C non engagée.


## Coffre chiffré qualifié et candidat enveloppes de clés / paquet P4 — 01/12/2026
CI 46630111942 / d8d539cda2eda33962c9d6523ba1987efe90d3d6 : neuf journaux, 4151/4151, zéro skip, FFmpeg/FFprobe, Chromium B2-B8/P4, 7 ZIP, 2 ICO et 27 références contrôlées ; B8 chiffrée sur six matrices qualifiée. Candidat : DEK par enveloppe AES-GCM, deux KEK distinctes via AES-KW, récupération et rotation versionnée sans renouvellement ni destruction, maintien format ancien et refus retour sans récupération, ACL négatives sur fixtures. Paquet P4 avec même verrou crypto, 27 références D de base plus quatre surcharges explicites et verrou, vrai smoke crypto, notices F réutilisées. Nouveau candidat à qualifier (4151, neuf journaux, sept ZIP, pas de skip). Gestion durable et destruction des KEK, effacement des copies/gel/rétention, autorité juridique et effets restent ouverts. Aucun original réel, aucune migration, aucun droit, B ouverte, C non engagée. Voir CONTRAT_DROITS_RESIDUELS.md.


## Candidat restrictions de conservation et historique des clés — 01/12/2026
CI 46633197604 / f1353f23647d4905339ebc8d3b4062397f9b0a92 : 4151/4151, neuf journaux, sept archives, deux ICO, composition v2 et paquet cryptographique qualifiés sur fixtures (PREUVES_B8_CI.md). Limites démontrées en lecture du code : require_fresh_keys ne contrôlait que la dernière enveloppe ; les clés de versions antérieures pouvaient redevenir candidates. remember acceptait une nouvelle conservation avec KEK fournies sans passer par le contrôle de rotation et pouvait prolonger le délai. Correction candidate : contrôler toutes les enveloppes du dossier, AES-KW pour v2, véritable authentification GCM pour v1 (seule InvalidTag signifie mauvaise clé), aucune clé brute ou empreinte de secret persistée ; après une première conservation, remember refuse une nouvelle inscription, seule la rotation exacte et sans prolongation est ouverte. Cette restriction prudente bloque également le nouveau dossier révisé après conservation, en attendant un circuit humain distinct de réautorisation. Pas de migration ni réécriture historique. Contrôle limité au dossier, pas de prétention à l'unicité globale des KEK. 

Réemploi du KV B8 scellé par le témoin P2 et du même CAS/transaction que withdraw : journal optionnel retention_policy, maximum deux événements restrictifs, référence au reçu exact, chaînage, horodatage et version. Demande d'effacement seulement après retrait et échéance de toutes les enveloppes ; aucun effacement, aucune autorisation de destruction, aucune clé détruite. Gel conservatoire prioritaire, peut supplanter une demande et est irréversible par ce candidat (aucune levée faute d'autorité indépendante qualifiée). Toute nouvelle inscription, rotation et relecture sont refusées après restriction ; le retrait reste possible, politique conservée ; vérification d'inventaire et sauvegarde des octets demeurent intactes. Pas de nouveau moteur, store ou port HTTP/CLI, aucune action réelle. Recette B8 renforcée sur fixtures : anciennes clés au-delà de la dernière génération, refus du contournement remember, confirmation, délai, retrait, CAS de politique, priorité du gel, rejeu P2, conservation identique des ciphertexts. Compteurs et workflow inchangés.

Le système juridique existant legal.py attribue la relecture à une tâche agent juridique, et ready_for_owner ne prouve ni identité humaine indépendante, ni mandat sur les originaux binaires, ni décision de destruction. L'audit ne confond pas cet avis avec une autorisation ; aucun branchement positif du rendu. Gestion durable des KEK externes, preuve de récupération réelle indépendante, destruction contrôlée et propagation aux copies, levée du gel par autorité humaine et contrôle du cycle d'effets restent ouverts. La demande d'effacement n'est pas un reçu d'effacement. Nouvelle qualification intégrale 4151 attendues, neuf journaux, sept archives, 27 références et quatre surcharges plus verrou. B ouverte, C non engagée.
