# Revue complémentaire 08.01 — preuves et arbitrages du 02/12/2026

Référence qualifiée du premier lot : `c0c86329aaad64a4ec5c5143927bec9c6157b461`, CI [46858046839](https://github.com/Ax-07/Ax-07-Claude-AI-Entreprise-v-gpt/actions/runs/46858046839). Code 08.00 `3f3c23ac11dd981fbd033bc2eb49eb347eb5add8`. Cahier V1.0 inchangé. Le propriétaire valide les orientations A1 (historique intact et intégration après 08.09 avec autorisation), D2 (exception et séparation runtime/recette/build), C1 (conservation branches et pins, préparation de protection). Il n'autorise ni fusion ni création de tags ou règles. Cette décision n'autorise aucune activation commerciale.

## Qualification complète et indépendante du premier lot
Neuf journaux : Linux 3.10/3.11/3.13 143379640579/143379640718/143379640802, Windows 3.10/3.11/3.13 143379640690/143379640661/143379640484 ; P4 Linux 143379640664, P4 Windows 143379640633, UX 143379640089. 550 socle ×6, 9 P2 + B1–B8 + historiques + 10 Automation +18 CRM, 722×3 Linux, 723×3 Windows, P4 2+33 et 2+37, G4 1 : 4410/4410, zéro skip unittest. FFmpeg/FFprobe réels dans les neuf journaux, B2–B8 Chromium, G4, lanceurs fictifs, crypto réelle P4, menus/tray et Setup standard-user. 18 nouveaux S6 et 6 anciens timeouts réussis. Les sept checkouts source sont le merge de test dfa8b380107f4c3e92623a8e286afa4150b09df8 (parents base V2 et tête de PR), arbre 8190c4eb1d8757e21f1d0b0ae6db7998566344cb égal à la tête ; les deux P4 sont la tête exacte, même arbre. Neuf contrôles C2 réussis. Aucun nouveau comptage artificiel.

| Artefact | ID | SHA-256 recalculé |
|---|---:|---|
| Bundle Linux | 15593090795 | 60c5885f4bfa8dbfcfab5ea89ea575e4134b0f23eebaaac50918331e4136362f |
| Composition Linux | 15593080221 | 2467d463157a02288beaad5c24e976b851f13ee39b4ff7335a5501107f5b860a |
| Bundle Windows | 15592506128 | 937fcc6b38d00fc7c6ee44a5cbba7f209dcf35c7f2babd7b72a108698bbbf4ca |
| Composition Windows | 15591952963 | e127409aab71ae15a54929f1a9a352ad9e467d86e90ba7e7eb3606a35b55ded9 |
| Payload Windows | 15592796014 | 9fd4801dd73b72328323fd191d89a6bc298349a4b07c1ca60f6568f0d8218f4b |
| Setup | 15591907988 | d9931a0447de586ad86de49b5cd0348ebb359b84692e07eea93df5b8e87981ba |
| UX/G4 | 15591523103 | 9bb79fe16998db10ee83966af26b88d9f339df9507fe3660af3e6db3263a12c9 |

Sept ZIP téléchargés, CRC et SHA-256 recalculés sur octets. Linux 125 + Windows 82 : 207 chemins, tailles, hashes et entrées fichier du SBOM conformes, 24 notices (16+8) ; CSP cockpit recalculée après LF canonique. Payload imbriqué SHA-256 f1d0e88120398302e6d2c129f7454227cd35bd429f4e646a868c5e63e4508669, CRC et 84 fichiers strictement identiques au bundle Windows (82 + 2 manifestes). Setup af73a9e61779f46866d9c3d0a0b5cde0072fcf5b79ec7f0754f7a14de48e4672, 8 contrôles vrais, 3 données avant/après identiques selon rapport ; douze ressources ICO extraites et comparées à la source déjà qualifiée. Les compositions Linux et Windows sont identiques, 27 préimages, 5 overlays et verrou identiques à 08.00 hors host ; pas de recomposition nouvelle des dérivations inchangées. G4 : 18 fichiers, 5 preuves, 4 handoffs, préimages de 2 chaînes Automation, P2 manifeste exporté et préimages Studio/Cloud, digests recalculés ; FFprobe sur trois MP4 : Studio G4 852×480 1s, Cloud 160×90 2s, export ordinaire 852×480 2s. B8 rapport : range, décodages, révocation, annulation et refus droits/rendu. Limites : pas de nouvelle exécution indépendante Setup, reconstruction reproductible, revalidation des stores P2 absents ni certification juridique. L'inventaire AST UX a été téléchargé et contrôlé (SHA-256 70ec8baaa4527a7b1a65719022616c1af59244d311c4554889af910b75b34ad4).

## A1/A2 — Revue par sous-diffs et provenance
Les 493 chemins de DIFF_DOMAINES_08_01.tsv restent inventoriés : 373 correspondances exactes avec les blobs des 513 écarts sources historiques, 120 sans correspondance exacte. [RECONCILIATION_08_01.tsv](RECONCILIATION_08_01.tsv) rapproche chaque ligne restante de la préimage lot6 réelle `bc169c086fa77e8043831689614e05c8430686e0` (arbre complet) et des sources de même chemin, décisions historiques et contrats. 48 chemins ai_studio, 72 hors runtime ; ces lignes ne sont pas 120 fonctionnalités manquantes. La revue historique REVUE_ECARTS_LOT6.md avait traité les 111 écarts résiduels (63 divergences/48 absences) et documenté la limite des suites source non rejouées. On ne la remplace pas par une affirmation d'équivalence intégrale.

Contrôle exhaustif des arbres non tronqués : entre préimage lot6 et code 08.00, 39 chemins changés dont exactement 9 sous ai_studio ; entre code 08.00 et premier lot 08.01, 13 chemins, aucun ai_studio. Les neuf sous-diffs runtime tardifs sont rapprochés des preuves S1–S7 et UX-001 :
| Fichier | Préimage lot6 → code 08.00 (blobs abrégés, complets dans TSV/arbres) | Décision |
|---|---|---|
| auth.py | b9719ac → 27cdf71 | session native adaptée : maître séparé du navigateur, bootstrap 120 s, durée 8 h, challenge et révocation ; ancien cookie annuel remplacé |
| captures.py | edc1705 → bf19647 | login_url au lieu du maître dans l'URL |
| multimedia/finance.py | 261f5a7 → b21926e | revérification propriétaire sous verrou, HMAC du maître historique sur le fingerprint, pas de changement de format R05 |
| server.py | e88ae85 → d76e90b | diagnostic expurgé, numérique 400, confinement, CSP hash, Host, sessions, encadrement et échéances S6 |
| studio/creative_evidence.py | 6ff145d → ddd813e | veto de réutilisation credential_bytes étendu aux clés et déchiffrements |
| studio/creative_review_history.py | 354768a → 5062e63 | cfg propagé à la vérification de récupération |
| web/index.html | ff727cd → c773b96 | scène zoom commune, aria, scroll local, suppression polices distantes ; même sous-diff dans index_source.html |
| web/studio/montage.html | 0e0ef67 → d173558 | consigne export fictif isolé au lieu d'un chemin data générique |
| web/dashboard-csp.sha256 | absent → 052affed | empreinte CSP produite et vérifiée |

Comparaison des noms de fonctions et sélecteurs textuels server.py sur les cinq têtes source S/V/C/A/M : 57/56/61/56/57 fonctions recensées, hôte 69 noms distincts. Aucune fonction nommée source S/V/A/M absente ; différences de sélecteurs bootstrap/cockpit voulues. C : _creative_body, unique, reject_constant, _creative_preview, _creative non reprises sous ces noms, sélecteurs génériques jobs/preview/history/settings/estimate/finance différents : ports owner_http, demo_http et creative_api bornés selon B7/B8 ; pas de réintroduction du preview générique ou de droits d'effet. Comparaison textuelle indicative, pas une preuve d'équivalence des actions internes. Revue des lignes modifiées post-lot6 et des contrats B7/B8, des gardes P0/R05/R07/R09/P2, preuves natives et historique maintenus ; ni clôture B/C, ni nouvelle adoption d'effets réels. Les futures revues détaillées des actions métier et validations manuelles sont conservées dans leurs phases, sans présumer que toutes les routes sources ou toutes les variantes ont été rejouées.

A1 : orientation approuvée, conserver historique et PR #9 ; fusion finale seulement après 08.09 et autorisation distincte. A2 : convention et journal de décisions, preuve du diff de style séparé, puis du lock/CI ; revue humaine des choix A1/D2/C1 acquise, revue humaine finale du lot reste distincte. Pas de reformatage, quota de commits, suppression de branches ni réécriture.

## A3/C2/C3 — Politiques et contrôles
Rapport statique réel 238 fichiers Python, 284 conditions : server 80, automation 65, business 96, Studio API 19, arrangements 6, templates 7, Creative API 4, Cloud demo 5, native_entry 1, owner_http 1. Carte ARCHITECTURE_08_01.md maintenue. Les politiques ne sont pas uniformisées : POST socle Origin si présent, ports Automation et Studio/Creative explicites, finance propriétaire et certaines actions Business exigent Origin exact ; P4 son propre port et session/allowlist. Les tests existants sont la preuve de parité du runtime inchangé entre code 08.00 et premier lot ; tests de refus et scopes, 18 nouveaux S6 et historiques. Ne pas extraire de dispatcher sans motif démontré. Rapport AST = conditions, pas liste exhaustive des routes atteignables ou preuve de sécurité de toutes les actions. 11 positifs et 11 négatifs git check-ignore dans véritable checkout, zéro sortie suivie. Sept contrôles source et deux P4 sur arbre exact, aucune nouvelle matrice, aucun déclencheur ajouté. C2/C3 acquis pour c0c8632 ; prochaine tête à requalifier.

## A4 — Revue des candidats statiques
Les 35 candidats ont été relus dans leurs fichiers exacts sur c0c8632 ; pas d'usage direct trouvé hors déclaration/commentaire/texte. L'analyse n'exclut pas les réexports ni les effets indirects. Décision ciblée : conserver runtime et imports natifs, ne pas toucher aux recettes/fixtures ni aux générateurs graphiques hors périmètre, retirer uniquement Path du script CLI de préparation P4 (préimage 6d9db0a89d4ac7d97d100539409b0c2b7198ec90, une occurrence, aucun appel ni référence dynamique ; pathlib déjà utilisé indirectement par composition). Diff séparé `fa9acef9576a346fdec4c9afc098e37129462161` : une ligne supprimée, aucune autre modification. Qualification P4 requise. Ceci n'est pas une garantie de non-usage de chaque import par un module tiers.
| Fichier:ligne | Import | Constat | Décision |
|---|---|---|---|
| ai_studio/aftercare.py:6 | datetime | Pas d'usage direct trouvé dans le fichier | Conservé : runtime qualifié et exports/effets indirects non exclus |
| ai_studio/automation/offline_recovery.py:16 | require | Pas d'usage direct trouvé dans le fichier | Conservé : runtime qualifié et exports/effets indirects non exclus |
| ai_studio/automation/offline_recovery.py:16 | integer | Pas d'usage direct trouvé dans le fichier | Conservé : runtime qualifié et exports/effets indirects non exclus |
| ai_studio/business/crm/rights.py:4 | evidence | Pas d'usage direct trouvé dans le fichier | Conservé : runtime qualifié et exports/effets indirects non exclus |
| ai_studio/business/demo_api.py:6 | Conflict | Pas d'usage direct trouvé dans le fichier | Conservé : runtime qualifié et exports/effets indirects non exclus |
| ai_studio/llm.py:13 | time | Pas d'usage direct trouvé dans le fichier | Conservé : runtime qualifié et exports/effets indirects non exclus |
| ai_studio/local_ai_worker.py:10 | time | Pas d'usage direct trouvé dans le fichier | Conservé : runtime qualifié et exports/effets indirects non exclus |
| ai_studio/mail_watch.py:11 | time | Pas d'usage direct trouvé dans le fichier | Conservé : runtime qualifié et exports/effets indirects non exclus |
| ai_studio/missions.py:5 | timedelta | Pas d'usage direct trouvé dans le fichier | Conservé : runtime qualifié et exports/effets indirects non exclus |
| ai_studio/multimedia/creative.py:3 | asdict | Pas d'usage direct trouvé dans le fichier | Conservé : runtime qualifié et exports/effets indirects non exclus |
| ai_studio/multimedia/creative.py:15 | State | Pas d'usage direct trouvé dans le fichier | Conservé : runtime qualifié et exports/effets indirects non exclus |
| ai_studio/multimedia/media.py:5 | Path | Pas d'usage direct trouvé dans le fichier | Conservé : runtime qualifié et exports/effets indirects non exclus |
| ai_studio/multimedia/runway_download.py:7 | re | Pas d'usage direct trouvé dans le fichier | Conservé : runtime qualifié et exports/effets indirects non exclus |
| ai_studio/orchestrator.py:6 | timezone | Pas d'usage direct trouvé dans le fichier | Conservé : runtime qualifié et exports/effets indirects non exclus |
| ai_studio/studio/creative_evidence.py:11 | stat | Pas d'usage direct trouvé dans le fichier | Conservé : runtime qualifié et exports/effets indirects non exclus |
| ai_studio/studio/creative_owner.py:2 | integer | Pas d'usage direct trouvé dans le fichier | Conservé : runtime qualifié et exports/effets indirects non exclus |
| ai_studio/studio/guard.py:5 | StudioError | Pas d'usage direct trouvé dans le fichier | Conservé : runtime qualifié et exports/effets indirects non exclus |
| ai_studio/studio/media.py:8 | shutil | Pas d'usage direct trouvé dans le fichier | Conservé : runtime qualifié et exports/effets indirects non exclus |
| ai_studio/studio/native_policy.py:9 | StudioError | Pas d'usage direct trouvé dans le fichier | Conservé : runtime qualifié et exports/effets indirects non exclus |
| ai_studio/studio/provenance.py:4 | Missing | Pas d'usage direct trouvé dans le fichier | Conservé : runtime qualifié et exports/effets indirects non exclus |
| ai_studio/studio/render/worker.py:7 | directory | Pas d'usage direct trouvé dans le fichier | Conservé : runtime qualifié et exports/effets indirects non exclus |
| ai_studio/tts.py:21 | time | Pas d'usage direct trouvé dans le fichier | Conservé : runtime qualifié et exports/effets indirects non exclus |
| outils/carte/bld.py:1 | json | Pas d'usage direct trouvé dans le fichier | Conservé : générateur hors parcours de refonte 08.01 |
| outils/carte/gen_carte.py:10 | os | Pas d'usage direct trouvé dans le fichier | Conservé : générateur hors parcours de refonte 08.01 |
| outils/demo_locale.py:9 | io | Pas d'usage direct trouvé dans le fichier | Conservé : recettes et fixtures historiques, pas de suppression sans preuve d'absence de dépendance externe |
| outils/recette_automation_hote.py:27 | auth | Pas d'usage direct trouvé dans le fichier | Conservé : recettes et fixtures historiques, pas de suppression sans preuve d'absence de dépendance externe |
| outils/recette_automation_hote.py:37 | DB | Pas d'usage direct trouvé dans le fichier | Conservé : recettes et fixtures historiques, pas de suppression sans preuve d'absence de dépendance externe |
| outils/recette_integration_b.py:14 | MaintenanceBusy | Pas d'usage direct trouvé dans le fichier | Conservé : recettes et fixtures historiques, pas de suppression sans preuve d'absence de dépendance externe |
| outils/recette_integration_b.py:20 | archive | Pas d'usage direct trouvé dans le fichier | Conservé : recettes et fixtures historiques, pas de suppression sans preuve d'absence de dépendance externe |
| outils/recette_integration_b2.py:13 | PNG | Pas d'usage direct trouvé dans le fichier | Conservé : recettes et fixtures historiques, pas de suppression sans preuve d'absence de dépendance externe |
| outils/recette_integration_b3.py:3 | deepcopy | Pas d'usage direct trouvé dans le fichier | Conservé : recettes et fixtures historiques, pas de suppression sans preuve d'absence de dépendance externe |
| outils/recette_marketing_hote.py:7 | sys | Pas d'usage direct trouvé dans le fichier | Conservé : recettes et fixtures historiques, pas de suppression sans preuve d'absence de dépendance externe |
| outils/recette_marketing_hote.py:11 | os | Pas d'usage direct trouvé dans le fichier | Conservé : recettes et fixtures historiques, pas de suppression sans preuve d'absence de dépendance externe |
| outils/recette_native_p2.py:6 | hashlib | Pas d'usage direct trouvé dans le fichier | Conservé : recettes et fixtures historiques, pas de suppression sans preuve d'absence de dépendance externe |
| outils/tableau/stage_installer_p4.py:4 | Path | Pas d'usage direct trouvé dans le fichier | Retiré dans le diff de style isolé |

Quinze fonctions longues, revue par risque : conserver la séquence des protections/recettes ; ne pas modifier la sémantique pour une métrique. Les extractions éventuelles doivent être motivées, distinctes et qualifiées.
| Fichier:ligne | Fonction | Lignes | Motif de conservation |
|---|---|---:|---|
| ai_studio/server.py:805 | make_handler | 554 | garde S1–S7, extraction non justifiée |
| outils/recette_integration_b8.py:30 | test_b8_versioned_review_recheck_and_bundle | 517 | séquence de preuve et refus à conserver |
| ai_studio/server.py:925 | _dispatch | 395 | ordre des ports et refus distincts |
| ai_studio/business/demo_api.py:30 | dispatch | 236 | actions fictives et contrats métiers |
| ai_studio/automation/http_api.py:145 | dispatch | 214 | ports natifs et simulation |
| ai_studio/studio/creative_review_history.py:471 | known_copy_inventory | 203 | diagnostic borné et gel |
| outils/tableau/smoke_recette_locale.py:17 | main | 189 | parcours de qualification |
| outils/tableau/smoke_browser.py:78 | main | 166 | parcours navigateur |
| outils/recette_marketing_hote.py:166 | test_native_historical_composition_and_refusals | 143 | preuve G4 intégrale |
| ai_studio/runner.py:116 | _run_claimed | 141 | chaîne budget/autorisation |
| ai_studio/__main__.py:688 | main | 137 | dispatch CLI et maintenance |
| outils/demo_locale.py:36 | prepare | 125 | isolation profil neuf |
| ai_studio/approvals.py:445 | _decide | 120 | décision/STOP/réconciliation |
| ai_studio/seo.py:185 | check_site | 119 | contrat lecture réseau |
| ai_studio/backup.py:372 | _make_backup | 109 | barrières P0/P2 et preuve |

Le texte brut de l'audit indépendant initial n'est toujours pas disponible ; ne pas prétendre avoir reproduit ses chiffres. Style progressif de CONTRIBUTION.md, sans linter imposé.

## D2 — Décision approuvée et verrou source candidat
Les versions observées Linux/Windows source étaient Playwright 1.65.3 et Greenlet 3.5.6. Source officielle PyPI (https://pypi.org/project/playwright/1.65.3/#files et https://pypi.org/project/greenlet/3.5.6/#files) : quatre SHA-256 exacts des wheels x86-64, CPython 3.11 pour Greenlet. Métadonnées officielles lues sur les tags https://github.com/microsoft/playwright-python/blob/v1.65.3/pyproject.toml (blob e638b30ed44dda877199d8033c96f3628f0f3ee6, greenlet>=3.1.1,<4.0.0 seul) et https://github.com/python-greenlet/greenlet/blob/3.5.6/pyproject.toml (blob 2f77ada8b26bf2dbde39ba600636f191d338e2de, pas de dépendance runtime, extras non utilisés). Pyee retiré par upstream à partir de 1.65 ; pas de transitive supplémentaire supposée. La consultation directe JSON PyPI n'a pas répondu, les détails officiels indexés de release et les métadonnées des tags ont été lus ; aucun hash inventé. Verrou [requirements-browser-source.txt](../../qualification/integration-v3/requirements-browser-source.txt) : deux packages, quatre empreintes. Remplacement des deux installations libres par pip isolé, index officiel, require-hashes, wheels uniquement, force-reinstall, pip check et contrôle des versions + Requires-Dist. Conserver exactement les mêmes parcours Chromium, pas de bypass, pas de no-deps ni fallback non verrouillé. La résolution et les octets des wheels seront vérifiés lors de la CI candidate sur les deux plateformes ; aucun téléchargement ni installation indépendante locale de ces wheels revendiqué. La version du package pilote le navigateur, les binaires Chromium et dépendances système ne sont pas verrouillés bit-à-bit.

Aucune modification de cryptography 50.0.2/cffi/pycparser/typing-extensions, tzdata 2025.2, Playwright P4 1.51.0 ni PyInstaller 6.11.1 Linux et 6.16.0 Windows, ni des verrous natifs P4 (empreintes dans ARCHITECTURE_08_01.md et fichiers originaux). L'exception de dépendances et la séparation runtime/recette/build sont approuvées par le propriétaire dans leur périmètre. Aucun chiffrement optionnel ajouté, aucun ajout au runtime. Aucun appel payant. D2 nécessite encore qualification effective de ce verrou ; ne pas prétendre à reproductibilité bit-à-bit.

## C1 — Conservation approuvée, sans création effective
Les 13 références de l'inventaire vérifiées accessibles. PR #3–8 toujours brouillons, têtes égales aux références historiques. Comparaisons pin→tête avec merge_base égal au pin et behind=0 : Studio P2 +3, Automation P2 +20, Cloud P2 +9, CRM P2 +17, P3→socle +6, P4→Distribution +23 ; crypto est tête de la PR #8. Stratégie approuvée : préserver les branches et ancêtres, conserver les SHA et preuves. Projet de règles futures : interdire force push et suppression sur branches sources/qualifiées, autorisations de fusion explicites, préserver les tags qualifiés éventuels ; faire vérifier droits et règles existantes puis soumettre portée exacte et effets avant application. Aucune règle/tag/branche créée, aucune présomption de protection configurée, aucune garantie de conservation à perpétuité. Les pins checkouts actuels restent identiques.

## D1/D3/D4 — Lisibilité et état
README/CONTINUITE : 14 rôles et plafonds réels de DEFAULTS/exemple, dérogations, Python et recette séparés du réel ; liens et glossaire. Contrôle documentaire interne de lecture : ETAT_DU_PROJET indique en tête la référence code et la qualification ; section Comment essayer indique profil neuf et lanceur fictif ; sections restantes/risques indiquent ce qui est interdit, 65 contrôles manuels et phase suivante ; liens vers guide et preuves. Une personne non spécialiste doit encore confirmer qu'elle sait identifier la référence à utiliser et les restrictions ; cette revue interne ne remplace pas un test de lecture humain. Convention française appliquée aux deux commits. 
08.01 **ouverte** : nouveau SHA (style isolé + lock et preuves) à qualifier intégralement, sept nouveaux ZIP à contrôler et lecture D3 à confirmer. A1/D2/C1 approuvés dans le périmètre ci-dessus, aucune autorisation de fusion, tag ou règle. 08.00 référence code intacte, 08.02 non engagée. PR #9 reste brouillon, B/C non clôturées, aucun effet réel.
