# Architecture et gouvernance — 08.01, première intervention
Référence d'audit `ed3f4c2276c7ff20bd3c288c521c1509253d0134`, base V2 `fa5af3acaec2b3f052a983c94bb463eaa9db0a3b`. Cahier directeur V1.0 blob c076b49a58059d629e2ca4693b5955f4e364f971 inchangé. 08.00 code qualifié 3f3c23a, CI 46851869162, 4410/4410, sept ZIP indépendants. CI documentaire 46855476879 : neuf journaux, 4410/4410, zéro skip, 18 S6 et 6 anciens timeouts, P4 35+39, B2–B8, G4, FFmpeg/FFprobe. Merge de test 633abe512ce30c0f1b31e630e7240c482a729551, deux parents base V2 et ed3f4c2, arbre 16428d3977723997c84a7c27e24e38a8470f91a2 identique à la tête. Sept ZIP disponibles ; ce relevé ne les requalifie pas indépendamment. Aucun runtime modifié dans la présente intervention.

## A1 — Revue par domaines et provenance
Deux arbres Git récursifs non tronqués : 118 puis 562 blobs ; 444 ajouts, 49 modifications, aucune suppression, 493 chemins. Le compare GitHub plafonnait à 300 lignes : ne pas l'utiliser comme inventaire exhaustif. [DIFF_DOMAINES_08_01.tsv](DIFF_DOMAINES_08_01.tsv) conserve modes et blobs base/hôte de chaque chemin, rapprochements exacts de blobs avec l'inventaire historique des 513 écarts sources. Une correspondance exacte n'implique pas que la fonctionnalité soit raccordée ; '-' signifie aucune correspondance trouvée dans cet inventaire, pas une absence de provenance. Comparer les préimages et les contrats natifs dans INVENTAIRE_CONSOLIDATION.tsv, INVENTAIRE_BLOBS.tsv, CONTRATS_NATIFS.md et CONTRAT_B4–B8.md. Aucun découpage destructif ni réécriture.

| Domaine | Ajoutés | Modifiés | Supprimés |
|---|---:|---:|---:|
| .github | 0 | 1 | 0 |
| .vscode | 1 | 0 | 0 |
| ai_studio/automation | 30 | 0 | 0 |
| ai_studio/business | 35 | 0 | 0 |
| ai_studio/modules | 3 | 0 | 0 |
| ai_studio/multimedia | 26 | 0 | 0 |
| ai_studio/socle | 14 | 24 | 0 |
| ai_studio/studio | 51 | 0 | 0 |
| ai_studio/tools | 0 | 5 | 0 |
| ai_studio/web | 28 | 1 | 0 |
| docs | 113 | 1 | 0 |
| outils | 28 | 3 | 0 |
| qualification/adapted | 3 | 0 | 0 |
| qualification/automation | 21 | 0 | 0 |
| qualification/business | 23 | 0 | 0 |
| qualification/cloud | 20 | 0 | 0 |
| qualification/distribution-crypto | 2 | 0 | 0 |
| qualification/requirements-crypto.txt | 1 | 0 | 0 |
| qualification/requirements-recette.txt | 1 | 0 | 0 |
| qualification/studio | 24 | 0 | 0 |
| racine | 1 | 1 | 0 |
| tests | 19 | 13 | 0 |

| Domaine | Composition et frontières | Preuves / limites de revue |
|---|---|---|
| Socle et modules | __main__.py délègue automation-native avant config ; server.py hôte commun, DB, process_lock, schema_migrations, module_witness/maintenance/backup ; autorités et reçus R05 | P0/R05/R07/R09/P2, 550 socle ×6 et 9 P2 ×6, contrats natifs ; revue ciblée des hôtes composés, pas de remplacement des ports |
| Studio | ai_studio/studio, arrangement, templates, render, import et stream ; port studio-edit réservé au profil fictif | 107/108 historiques, B1–B8, vrais médias ; rendu Creative réservé interdit |
| Cloud/Creative | ai_studio/multimedia, native finance, consentement, source, préimages de conservation et autorisation | B2–B8, R05, anti-retour P2, révocation, G4 ; pas d'API générique réservée |
| Automation | ai_studio/automation, native_entry et native_cli ; store natif, verrou commun et contrat P2 | 10 recettes composées ; simulation, aucun worker permanent, aucun échange réel |
| Commerce | ai_studio/business, demo_api, CRM et opposition, store fictif, adoption garde STOP du socle | 18 recettes HTTP source, G4, P2 ; pas de synchronisation réelle ou vente |
| Distribution | pin P4, 27 fichiers et overlays ; port lecture seule et shell natifs, pas de nouvel installateur final | 2+33 et 2+37 tests, Chromium et Setup standard-user ; sources non modifiées |
| Web | index source + build, CSP hash ; Studio/Creative et assets natifs | UX-001, B2–B8, G4 ; design system 08.02 non engagé |
| Qualification/documentation | recettes sources conservées et adaptations explicites | preuves historiques, aucun ajout de tests artificiels |

Mode final d'intégration à faire décider par le propriétaire avant fusion : **proposition** conserver la PR #9 et l'historique, revue des sous-diffs par domaines à partir des SHA épinglés, puis seulement après les portes 08.09 une intégration sans squash destructif vers la cible approuvée. Alternative : intégrations par PR successives si explicitement demandées, sans découper ni réécrire la branche actuelle. Aucune fusion/tag/règle aujourd'hui. La revue détaillée des sous-diffs composés reste à terminer ; le TSV n'est pas une revue sémantique complète.

## A3 — Carte des frontières HTTP et des contrats
Lecture directe du serveur et des dispatchers, dans l'ordre réel du dispatch. Toutes les familles ci-dessous sont des routes existantes, pas de nouvelles API. Host exact (loopback et port), session navigateur distincte, X-AI-Studio pour POST, Origin si présent et Sec-Fetch-Site same-origin/none, encadrement du corps avant ports. Les exceptions ont leur politique propre.

| Famille | Méthode et politique spécifique | Port / refus |
|---|---|---|
| /session/challenge, /session/bootstrap | GET/POST CLI, sans Origin/cookie/contexte navigateur ni corps ; challenge HMAC | auth.py ; 403 si preuve refusée, 400 encadrement |
| /?cle=…, /, /index.html et alias | GET bootstrap unique 120 s, 303 cookie, accès cockpit 401 sans session ; alias contrôlés | auth.py, server.py ; CSP et 304 |
| /session/revoke | POST session + Origin explicite, aucun corps/query | 204 et révocation, 401/403/400 |
| /module-finance(.html), /studio-creative(.html), /studio/montage.html?creative=1 | GET session ; Creative CSP isolée, pas de route média générique | statiques confinés ; 401/404 |
| Autres statiques non API | GET chemins résolus sous web ; pas de session universelle pour les actifs non protégés | _static ; 404 hors racine |
| /api/status, agents, approvals, costs, objectives, files, map, integrations, sales, inbox, activities, studio, maintenance, queue, tasks, chat, report, agent-rules, prospects, missions, library, insights, events, download, file, video, local-ai | GET session ; sous-routes id/paramètres, fichiers et empreintes confinés ; demo interdit voix fournisseur | server.py ; 400 numérique, 401/403/404/409/503 ; diagnostic 500 expurgé |
| POST socle (objectives, map, chat, approvals, missions, video, local-ai, tasks, etc.) | gardes communes ; allowlist de démo stricte, certaines routes ont Origin explicite | décision humaine et protections historiques ; pas de mutation réelle |
| /api/module-finance[/id] | GET session ; POST id exige Origin explicite, reçus natifs | module_authorization ; refus si reçu/cohérence invalide |
| /api/automation/... | GET/POST session et Host répétés ; Origin exact obligatoire sur POST et en-tête unique ; GET Origin si fourni ; corps JSON borné | automation/http_api.py, native_entry.py ; avant ouverture DB commune, native_profile ; catalogue, templates, connecteurs, design, échanges, annuaire, horaires, supervision, workflows, runs ; 403/404/409/413/415/503 ; simulation |
| /api/business/demo | GET/POST opt-in demo_path, store isolé ; Origin exact pour POST billing_, support_, marketing_ | business/demo_api.py ; actions CRM, pipeline, commerce, facturation, support, marketing ; 400/403/503 selon contrat, aucun effet réel |
| /api/studio-edit/... | GET/POST uniquement demo_path ; POST Origin exact, JSON ou upload natif borné ; GET Range | studio/api.py, arrangement/api.py, templates/api.py, stream.py ; 400/403/404/408/409/503 ; 256 Mio upload et S6 600 s |
| /api/creative-demo/... | GET/POST opt-in double demo_path/creative_demo ; POST Origin exact ; auth revalidée, liste/historique/estimation/jobs/actions autorisés | multimedia/demo_http.py ; 400/403/404/409, métadonnées sans preview_url |
| /api/creative/... | POST propriétaire et Origin explicite, session revalidée sous garde ; opérations financières Runway et jobs seulement selon contrat | multimedia/owner_http.py ; 403/409, aucun droit implicite |
| /api/studio-creative/draft, inspect, authorize, transfer, revoke, reconcile, preview, preview-range, recover-consent, history, editor-context | POST Origin exact, autorisation et vérification source/portée par contrat ; lecture range, retrait et révocation | studio/creative_api.py ; erreurs natives, pas de relâchement CSP/rendu |
| P4 natif | port séparé en lecture seule, session/allowlist du runtime Distribution, méthodes et lifecycle natifs | composition épinglée ; tests native exposure/runtime/desktop/tray, pas de fusion des politiques |

Décision A3 : ne pas extraire les dispatchers dans ce lot ; aucun défaut de parité démontré et refactorer maintenant augmenterait le risque. Le contrôle AST génère conditions statiques par chemin/ligne pour 10 fichiers de dispatch (y compris sous-ports Studio) dans architecture-08-01.json ; compléter la revue des sélecteurs et cas de refus à partir de cette preuve et des tests existants. Pas de prétention à une preuve d'accessibilité exhaustive à partir d'AST.

## A4 — Style progressif
Rapport indépendant initial référencé dans le cahier mais texte brut non disponible dans ce fil ; pas de reproduction fictive de ses nombres AST. Sur source actuelle, server.py 1493 lignes et dispatch _dispatch à partir de 925 : complexité réelle justifiant une revue, pas une réécriture. Le nouvel inventaire utilise ast.parse sur les fichiers Python suivis ai_studio/outils (aucun import application), fonctions >=100 lignes, candidats imports module non référencés, conditions de dispatch. Faux positifs/négatifs possibles (exports, effets de bord, références dynamiques) ; aucun retrait automatique. Les corrections de style futures seront distinctes, testées et ciblées ; utiliser stdlib, noms explicites, fonctions courtes quand cela apporte une amélioration démontrée, pas de nouveau formateur global. Rapport réel attendu dans le prochain artefact UX. Test local du script sur dépôt synthétique : merge d'arbre identique accepté, P4 exact accepté, mauvais checkout refusé ; inventaire des fixtures non revendiquées comme tests applicatifs. 

## D1–D4 — Documentation et dépendances
README et CONTINUITE : état actuel séparé de l'historique, 14 rôles, plafonds par défaut et exemple, exceptions de rôle, Python, procédure fictive. Aucune lecture des valeurs privées. [ETAT_DU_PROJET.md](ETAT_DU_PROJET.md) est le point d'entrée non technique. Convention [CONTRIBUTION.md](../CONTRIBUTION.md). Lecture utilisateur non spécialiste reste à confirmer.

| Dépendance | Rôle | Version et provenance actuelle | Décision proposée |
|---|---|---|---|
| cryptography, cffi, pycparser, typing-extensions (Python <3.11) | runtime Creative là où requis ; vérification licence/recette/P4 | 50.0.2 / 2.0.0 / 2.23 / 4.15.0 ; qualification/integration-v3/requirements-crypto.txt blob d'origine vérifié dans le fichier exact (empreintes wheel, verrou distinct du verrou recette), hashes wheel ; pin crypto b6f1ce19 ; P4 OpenSSL 4.0.3 | maintenir sans fallback non chiffré, conserver version/empreintes et verrou |
| tzdata | recette et runtime Automation quand zoneinfo système absent | 2025.2, hash wheel dans requirements-recette.txt (blob 71ccb51d6ae0a7dfa6749bad827905409cd1aaa4), source Automation | maintenir, ne pas introduire dans P4 sans besoin |
| Playwright source | recette navigateur Linux et Windows 3.11, pas runtime | 1.65.3 et greenlet 3.5.6 observés dans les deux journaux 46855476879 ; installation non verrouillée, dépendances transitives et wheels à verrouiller | conserver temporairement la version de recette existante, préparer verrou complet x64 des deux plateformes à partir des empreintes officielles et requalifier ; pas de downgrade implicite |
| Playwright P4 | recette du paquet, pas runtime | 1.51.0, pyee 12.0.0, greenlet 3.1.1, typing-extensions 4.12.2, verrou source c974573e67b09f7c4daa700bed3638c4797db75e (Linux 3.11 / Windows harness 3.13), hashes exacts | préserver verrou distinct |
| PyInstaller | build P4 uniquement | Linux 6.11.1 (3.11.18), verrou fcc54fc0d4e159cda044930e12afc1420e6c6a8f ; Windows 6.16.0 (3.14.10), verrou 6af1ec0293975b96eaf5a6d0fca8c50d06c8802a ; hooks et transitive hashes | préserver ces deux builds natifs |
| FFmpeg/FFprobe, Chromium, Inno Setup | outils externes de recette/build ; FFmpeg runtime vidéo | FFmpeg/FFprobe réellement exécutés, Chromium P4 distinct du Chromium Playwright source, Inno Setup développement seulement | inventorier versions des runners ; ne pas prétendre à reproductibilité bit-à-bit du runner ou de ses dépendances système |

Les verrous existants utilisent --require-hashes et --only-binary=:all: ; pas de changement dans les quatre dépendances à ce stade. Empreintes par wheel dans les fichiers, pas de recopie manuelle non vérifiée. Le lock source Playwright manque, Actions @v4/@v5 sur source et dépendances OS demeurent variables ; P4 actions épinglées au commit. L'exception de dépendances (bibliothèque standard historique → dépendances nécessaires, et séparation runtime/recette/build) doit être approuvée explicitement par le propriétaire avant clôture D2 ; aucune installation nouvelle ni appel à un fournisseur réel autorisé.

## C1 — Pins et conservation
Accessibilité par GitHub Git commits contrôlée le 02/12, 13 références sources/techniques (V2 à V3, crypto commun aux listes). Références historiques supplémentaires dans REFERENCES.md. 
| Usage | SHA commit | SHA arbre |
|---|---|---|
| Studio P2 | 812958fb44689ad86e571c6076d87bfe0cc25128 | 067cbe1a5d256e3c2a65dd6bb997d267f13dcfc4 |
| Automation P2 | f51433c99926d530b975ccfdb6efc04546571dfc | 8c419519c142d39495785d86582960e164a46ec2 |
| Cloud P2 | 05ecf7c28542e627fd7b277e1daaacb265526d1a | c3b94c49854b4bebf25e459eefce971bb03b50ad |
| CRM P2 | 74ab7b468187671fae3a0ef519bedcd58be59634 | 0c5cf47673c8185644ac467fce2c0a77ee0238a7 |
| P3 référence | 7e714b45ac0c1a68dae3f1456f0faa60b060e40e | eb926101d1a85dbc928b5ddc75bd178504873814 |
| Distribution P4 | 6af61d2a29a8a6649d5dba1e06d808fa3b84d5a0 | b3a93dccdba9bd8e996cbf464a1a0b92316a3574 |
| Crypto / 06 | b6f1ce19a0cf5430aeca8cfd004669819b310cca | 1f1f051be4ced093019ecacae2ab293d70eec9da |
| V2 | fa5af3acaec2b3f052a983c94bb463eaa9db0a3b | d88bf20d9a851363bd47341ff19de81ec01e688a |
| 01 | decec1656121627c65d074d47e47991a8b130504 | 6d31a959375903bc34d78d1b01f30d911e60921c |
| 02 | 1ea79384df4c3581407ce39901c950066e959e9d | 0867ead0ac5fdabee93cfbd2167f422f8cae8f58 |
| 03 | ae5bf4c1e26639646c1a27c59b991c85c743ffeb | c6b7ecc4ad9a66405e5b6a6d6315b02ef378fed9 |
| 04 | ff29cc99973e57a75854d87f83cd016739860ef0 | ad0cbf4b71413ac3495ab71665490880a454aab1 |
| 05 | d1d0578a56b4cbda3b417225eb91f5bada42909a | 2bd2ed9c54ee62a2f8716a9aa553a2d0c649677a |

(13 lignes, dont 7 pins techniques et 6 autres sources.) Les scripts recette_native_p2, perf_socle, compose_distribution_p4 et les workflows vérifient les SHA/empreintes natifs ; ne pas substituer une tête mobile. Proposition : maintenir branches sources/ancêtres et références qualifiées, interdire suppression/force push par règles adaptées et éventuellement tags annotés des pins après approbation propriétaire. L'accès actuel aux objets Git ne garantit pas leur conservation future ; pas de création de tag, branche ou règle par cette intervention. Examiner permissions et règles avant toute décision ; aucune présomption de protection configurée.

## C2 — Qualification de la PR et du SHA exact
Un workflow Tests : push main, pull_request, workflow_dispatch ; neuf jobs pour PR internes consolidation-socle-v3 ou integration-command-hq-v3, P4 seulement sur ces deux noms exacts et même dépôt. Push main/manuelle = matrices et UX, pas de P4 ; ne pas attribuer une CI manuelle aux neuf jobs. Aucun workflow de release, droit contents:read, pas d'activation/publication automatique. Concurrency tests-ref annule une exécution antérieure du même ref : ne pas publier pendant CI de référence. Les quatre sources P2, P3 et P4 sont checkout en lecture seule. P4 checkout direct PR head et composition native déjà vérifiée.

Le candidat ajoute une preuve de checkout avant toute exécution : fetch-depth 2 et persist-credentials:false aux deux checkouts hôte source ; on conserve le merge de test, vérifie GITHUB_SHA, pour les PR d'intégration internes vérifie les deux parents événement et l'égalité d'arbre avec la tête exacte. Divergence = arrêt et revue d'intégration, jamais promotion par défaut ni fusion forcée. P4 vérifie la tête exacte sans remplacer son checkout. Les autres PR/push/manuels vérifient GITHUB_SHA sans imposer l'égalité d'arbre d'intégration. Inventaire AST et gitignore dans l'artefact UX existant, sans nouveau job, sans changement des 550 tests socle/4410 attendus ni du nombre de ZIP. Le script ne lit pas les secrets ni les données utilisateur. Pas de nouvelle qualification revendiquée avant CI.

## C3 — Gitignore
Sorties avérées : .native-p2, .p3-baseline, .p4-distribution (checkouts), .venv (guide), artifacts (UX), build/dist (PyInstaller), dist-installer, p4-composition.json, p4-installer-input.json, p4-payload.zip (composition/stage). Règles à la racine uniquement, pas de p4-*.json générique. Aucun chemin suivi ne correspondait aux nouvelles sorties dans l'arbre de référence. Banc git check-ignore --no-index sur dépôt temporaire : 11 contrôles positifs, 11 négatifs (sources, preuves, chemins imbriqués et p4-proof.json) conformes. Exécution de la même vérification dans l'artefact UX attendue. Ne pas supprimer de preuves ou masquer les fichiers suivis.

## Porte de sortie
08.01 engagée, pas clôturée : qualification du nouveau SHA et des sept ZIP, examen rapport AST/conditions et sous-diffs, choix d'intégration A1, exception dépendances D2 et conservation C1 à faire approuver ; compléter verrou source Playwright sur empreintes vérifiées, vérifier la lisibilité D3. 08.00 code et preuves conservés. Pas de 08.02, pas de main, fusion, force push, modification des sources, activation, envoi, appel payant, rendu Creative réservé, migration/restauration réelle ou installateur final.

## Mise à jour du 02/12 — deuxième intervention
Voir [REVUE_08_01.md](REVUE_08_01.md) pour les neuf journaux, sept archives indépendantes, revue des 120 chemins et 35 imports, sous-diffs, choix approuvés A1/D2/C1 et verrou source candidat. Le statut de ce paragraphe prévaut sur les mentions historiques « à approuver » ou « à verrouiller » ci-dessus. La nouvelle CI doit prouver le verrou, la régression et les artefacts ; D3 lecture humaine reste à confirmer. 08.01 ouverte, 08.02 non engagée.

## Qualification finale technique du 02/12
La référence 037082f519eb0f941b20627fa42b33f7874cac9d est qualifiée : CI 46860571930, neuf journaux, 4410/4410, zéro skip, sept ZIP indépendants, verrou navigateur source Linux/Windows réussi ; rapport AST final 238/284/34/15, seul import Path retiré. C3 22/22, zéro sortie suivie, C2 9/9 ; code ai_studio et tests inchangés par rapport à 08.00. A1/D2/C1 approuvés sans fusion/tag/règle. Voir REVUE_08_01.md pour preuves et limites. 08.01 demeure ouverte pour le test de lecture humain D3, 08.02 non engagée. Ce paragraphe actualise les statuts historiques ci-dessus.

## Clôture définitive 08.01 — 02/12/2026
Le propriétaire confirme avoir lu ETAT_DU_PROJET.md et compris la version de recette PC, le lancement fictif et les restrictions (3/3 déclarés). [Déclaration D3](https://github.com/Ax-07/Ax-07-Claude-AI-Entreprise-v-gpt/pull/9#issuecomment-7342925323), page lue au SHA ce02853dd978becd3d3c70a4c8758153ddb0655f, blob 8d24654c96b0590e00888c045912537d6216ac80. D3 satisfaite ; pas de validation des 65 contrôles ni nouveau lancement PC. A1–A4, D1–D4, C1–C3 : 11/11 satisfaites dans leur périmètre. Décision de clôture déjà publiée dans la PR #9. La CI documentaire 46863558100 sur ce02853 est désormais 9/9 success : neuf journaux relus, 4410/4410, zéro skip, 550 socle ×6, FFmpeg/FFprobe réels, verrou source Linux/Windows 1.65.3/3.5.6 conforme, neuf checkouts exacts, arbre e5c3c58b0ee4f3d47c3a712602d0aa0d9f599c34 identique entre merge de test 6ff3dafff1e2ca928426e4561b58881bc0a0fe83 et tête. Les nouveaux ZIP de cette CI documentaire ne sont pas requalifiés indépendamment ici ; les sept ZIP de la référence technique 037082f restent les preuves indépendantes. La présente synchronisation est documentaire uniquement. 08.00 préservée, référence PC 3f3c23a. Aucune fusion/tag/règle/effet réel. 08.02 ne peut être engagée que dans son périmètre et avec approbation de maquette avant refonte extensive.
