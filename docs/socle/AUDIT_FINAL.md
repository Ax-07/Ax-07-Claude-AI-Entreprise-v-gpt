# Audit comparatif de sortie — Command HQ V3

Date : 30 novembre 2026. PR #3 brouillon, branche consolidation-socle-v3, base refonte-ux-ui-v2 à fa5af3acaec2b3f052a983c94bb463eaa9db0a3b. Référence logicielle qualifiée 25fe9f223c578e9210f1780dbb2ee553ed29eca2. Comparaison GitHub base/candidat avant ce commit documentaire : 38 commits d'avance, 0 retard, 98 fichiers modifiés/ajoutés/supprimés. Aucun merge. Référence initiale ETAT_FONCTIONNEL.md et RISQUES.md ; les scores subjectifs initiaux ne sont pas réévalués sans protocole.

| Lot | Avant (V2, constat initial) | Après (preuve logicielle) | Limites maintenues |
|---|---|---|---|
| P0 R01/R02/R06 | Restauration estimée, WAL supprimé, journaux bruts, périmètre médias incomplet | Verrou coopératif, journal récupérable P0 v2, refus sidecars et divergence, minimisation ciblée, archives v4 ; 43 tests sauvegarde par suite et neuf recettes natives | Pas de garantie panne électrique, accès hors contrat, chiffrement et rétention réelle à vérifier |
| P1 R03/R04/R05/R07/R08/R09 | Acquisition non atomique, réserve non bornée, rejeu, migrations répétées | Acquisition atomique, registre commun, réconciliation sans double dépense, permissions par défaut refusées, reprise contrôlée, registres migrations versionnés ; 21 R05, 25 autorisation/relecture, 10 migrations par suite | Facturation/transport réels, anciennes bases propriétaire, délais fournisseurs et GPU non testés |
| P2 | Contrats métiers non unifiés | Configuration versionnée, fournisseur commun, ports de module lecture/écriture/proposition, autorisations exactes, témoin, coordination native Studio/Cloud/Automation/CRM ; 9 recettes natives par suite, 54/54 | Modules épinglés en CI, pas de produit multi-entreprises ni fusion des chantiers ; code Python de confiance, pas sandbox |
| P3 | Lectures SQL répétitives, UX mobile comprimée | Six réponses égales et gains mesurés ; 5 tests par suite ; 375/768/1440 Chromium et captures contrôlées | Données fictives et runners, aucune mesure PC propriétaire, gros volumes navigateur non qualifiés |
| P4 | Pas de distribution professionnelle | Véritables paquets isolés Windows/Linux, Chromium empaqueté, Setup per-user, manifestes, notices, SBOM, provenance et refus d'écriture. 4/4 croisées, 70/70 tests natifs applicables après relance | Développement non-production ; licence F, signature, redistribution, mise à jour, première configuration E empaquetée et validation Windows client distinctes |

## Performance

CI 46478959999, même fixture de 250 objectifs / 20 000 tâches, cinq répétitions, référence P2 7e714b4. Réponses complètes égales.
| Fonction | Médiane avant ms | Médiane après ms | SQL avant/après |
|---|---:|---:|---:|
| Objectifs | 1872.684 | 8.589 | 501/1 |
| Statistiques 7j | 147.709 | 9.864 | 52/18 |
| Statistiques 30j | 633.038 | 12.880 | 190/41 |
| Agents | 387.399 | 38.248 | 126/5 |
| Missions | 977.759 | 75.000 | 255/5 |
| Missions commande | 976.528 | 88.591 | 255/5 |

UX petit profil, accueil 248.443/229.211/301.250 ms (375/768/1440) ; aucune promesse de gain uniforme navigateur. 20 PNG vérifiés, deux JSON, SHA et CRC. Voir PHASE_P3.md et CLOTURE_P4.md.

## Décision de sortie et risques résiduels

P0 à P4 clôturés **logiciellement sur leurs périmètres et références de preuve**. Qualification CI historique 3264/3264, zéro skip, Chromium, FFmpeg/FFprobe réels ; distribution 9/9 après relance ciblée, incident 10053 documenté et non reproduit. L'audit comparatif est publié ; la nouvelle tête documentaire doit être reconfirmée (CI et PR), aucun merge demandé ni réalisé. Le projet global n'est pas déclaré prêt au lancement.

- R10-R14 : politique de branche/protection et revue avant fusion à vérifier par propriétaire ; dépendances de build 06 verrouillées, couverture SBOM limitée à inventaire et imports, pas audit CVE exhaustif ni chaîne de signature/attestation de production ; frontend concentré, multi-entreprises non démontré.
- Qualification propriétaire distincte, sur copie isolée avec sauvegarde vérifiée et consentement explicite : matériel Windows 10/11 client et Linux cible, accès disque et permissions, restauration sur copie, vérification des historiques et secrets, capacité de stockage, performance navigateur. Aucun test sur données d'entreprise réelles dans cette intervention.
- Contrats métiers ultérieurs et leurs intégrations restent soumis à leurs propres preuves ; aucun appel payant, achat, activation, migration réelle ni publication.
- Commercialisation : signature, droits du code et composants, licences F, mises à jour, conformité juridique, fiscalité et audit indépendant à traiter par chantier 06 et propriétaire ; notices ne sont pas un droit de redistribution.
- Incident Windows de connexion initial : conserver la première tentative ; si récurrence, diagnostic natif avec 06, aucune acceptation d'un reset comme preuve de statut HTTP.

Têtes métiers consultées en lecture seule : Studio 1ea79384df4c3581407ce39901c950066e959e9d, Automation 2b0b285852824c10039cb019c65e4ff35081ba92, CRM 7438cfd4bc69a05648ede1fd66df7c15f658b789, Cloud 8abd1e5d4d791326dc67f47f64990756c019a891, Commercialisation e01586efe109cd18d8185005f3e928d35ee99372, ComfyUI 671a4a72f63cc19b89fcf8728d131a83a981c96b. Pin 06 maintenu 6af61d2a, D clôturée sur ses propres preuves ; E première configuration (état local fictif, consentement, pas de DB modifiée), CI source 46478784188 7/7, pas de qualification empaquetée E démontrée à cette tête. F licences/modules Ed25519 annoncée dans AUDIT.md, clé privée hors client, licence distincte des autorisations, export accessible après expiration : aucun mécanisme F qualifié, aucun droit commercial inféré des notices. Les branches métiers et nouvelles fonctions ne sont ni intégrées ni clôturées par cette CI. Aucun moteur parallèle, fusion, force push, appel payant, activation ou migration réelle.

Sources : ROADMAP.md, RISQUES.md, AUDIT_P0.md, PHASE_P3.md, PHASE_P4.md, CLOTURE_P4.md, CI 46478959999, PR #3. Les artefacts sont temporaires et doivent être conservés dans un stockage de preuves autorisé avant expiration. Ne pas déployer sur profil d'entreprise.

## Qualification finale de sortie — 30 novembre 2026

Référence de clôture logicielle : `2c5d1a89bfedb2973859f3a873bef7d37a6805f7`, PR #3 ouverte, brouillon et non fusionnée vers `refonte-ux-ui-v2` (`fa5af3acaec2b3f052a983c94bb463eaa9db0a3b`). CI [46482830470](https://github.com/Ax-07/Ax-07-Claude-AI-Entreprise-v-gpt/actions/runs/46482830470), événement pull_request, tentative 1, head_sha exact, 9/9 jobs success. Comparaison GitHub V2/tête qualifiée : 39 commits d'avance, 0 retard, 100 fichiers concernés ; le diff depuis 25fe9f223c578e9210f1780dbb2ee553ed29eca2 contient seulement les onze documents de clôture. Aucun changement de code, tests, permissions, workflow ou pin. Les preuves ci-dessous qualifient cette référence précise, pas un futur assemblage de branches.

### Journaux et critères de sortie

Les neuf journaux ont été récupérés ; les six suites historiques attestent chacune 535+9 tests OK (3210 tests socle + 54 recettes natives = 3264) ; P4 Linux 2+33 et Windows 2+37, soit 74 exécutions supplémentaires, total 3338. Aucun skip dans les suites applicables ; les quatre cas Windows-only sont hors périmètre Linux. FFmpeg/FFprobe effectivement exécutés sur les six matrices et les deux jobs P4. Les parcours Chromium historique et des véritables exécutables sont réussis. L'incident WinError 10053 initial de 46478959999 ne s'est pas reproduit, ni lors de la relance ni sur 46482830470 ; cause interne toujours non démontrée, pas de correction ni d'assouplissement de test. Jobs : Linux P4 142074434943, Windows P4 142074435743, UX 142074435761 ; Linux 3.10/3.11/3.13 142074435837/142074435845/142074435675, Windows 3.10/3.11/3.13 142074435835/142074436082/142074435625. Les gardes natives, profils scellés, refus DML, isolation des secrets, réouverture sécurisée, récupération après crash et menus natifs sont attestés par les journaux. Inno Setup 6.7.1, installation compte standard 8/8. Pas d'affirmation que Chromium est livré comme dépendance du client : les recettes exécutent Chromium contre le véritable paquet.

### Artefacts — contrôle indépendant hors CI

| Archive | ID | Octets | SHA-256 recalculé |
|---|---:|---:|---|
| Windows | 15407358823 | 11483536 | dd512a300131d9ae76f8af2e8b40ab0ccb727ecd21d9d1612c8ecb798959adf0 |
| Linux | 15408467416 | 20853112 | 2de442613d6ee4fb1eab7540c93da6015df7ca5011eee4e45166b0c703411759 |
| Composition Windows | 15407284687 | 2280 | ecb687256fe504d5944db3fd6d29b7cd4eb93dd7f915b869c6fda7d4e987feda |
| Composition Linux | 15407059326 | 2274 | baf9d62d31e9718e07774608eb1dece8aa981b85d9032b7ff7e0f4f00d7c44af |
| Setup | 15409296019 | 10376119 | 0b56ff3f1d0e699cc3ad5cb59c9bce6fa54fc159eb815d04c807267c274d9235 |
| Entrée Setup | 15408402192 | 11199941 | 7a0ff2ef52a6c93574027333d70626fd487e963e8785762044db633ef7a88004 |
| UX/P3 | 15408616951 | 5011306 | b80b6ab00619c72beea608366e8ebddc92f0388201f72e2e8706440fbd0d2eae |

Sept archives téléchargées : SHA-256 et CRC conformes aux métadonnées et journaux. Inventaires exacts (aucun fichier manquant/supplémentaire) : Windows 36 fichiers, 341 composants, 49 entrées de dépendances, 2 notices ; Linux 77 fichiers, 368 composants, 62 entrées de dépendances, 9 notices ; vérification tailles, SHA-256, composants file:, références de dépendances et notices. Total 113 fichiers et 709 composants. Les deux manifestes de composition sont égaux en JSON ; différence binaire limitée aux 142 fins de lignes CRLF Windows/LF Linux. Les 27 blobs et leurs SHA-256 ont été relus et recalculés à partir des octets Git (référence native 6af61d2a29a8a6649d5dba1e06d808fa3b84d5a0), tous concordants. L'assertion initiale du banc hors CI exigeait l'égalité binaire des JSON inter-OS ; corrigée dans le banc seul après constat CRLF, sans différence sémantique ni source modifiée. Les deux ICO reconstruits indépendamment depuis les ressources PE RT_GROUP_ICON et RT_ICON contiennent chacun 16/32/48/64/128/256 px et ont le SHA-256 exact de la source : 8f1d0fb4e02c6792675e773e157fc922f492b8f335e93e63182bb17d2dfef68c.

ZIP interne du payload : a7544f3f03773d5839d5506c8be0abfe2109a21a4ac3ccfaf97f321ceab9343a ; CRC et 38 fichiers strictement identiques au paquet Windows (36 fichiers + manifeste/SBOM). Setup 11216815 octets, SHA-256 c464bdde2fac680728d2ae60cddf2b26cf9100975e6acbf6a9a2c29a0a20a742 ; rapport compte standard dbf1ce4bd77ed3b847d504e915377b0cc30db648f6688df5b0b99bd1eb6e6a29 ; double provenance exacte, manifeste/SBOM identiques au payload. Huit booléens vrais : installation Unicode, HKCU/raccourcis, préservation après désinstallation, refus dossier data/non marqué/jonction, réinstallation et seconde désinstallation préservées. Trois SHA avant/après égaux : DB 4e9c3cf45f7f33bff7c9bd0be8d98f02aaf1e7c068204fd5259027bf9e050c59, reçu 0e1b3543f796d6f3dfd660a638a961e0695dad70e0358282a26a8e5b3067803d, témoin 08febc9461f848f345b91b1549bce0aa37626912fc39f95959d84e269f423a27. Ces huit contrôles et les 36 fichiers installés sont attestés par le rapport natif et la CI, pas une exécution Windows indépendante sur Linux.

Exécution indépendante de l'ELF téléchargé dans un profil temporaire : diagnostic et deux --self-test réussis, DB et reçu identiques entre les deux autotests (5f698989d59aba81997279d62cdcf2b98b262c95a4d7675b837a5e4c31b80b46 et 3f73c95394cdb10180e503c0bffec5da5d4dabaeb28b3f29619fcda201e7e8b9), secret fictif absent du diagnostic et AI_STUDIO_HOME extérieur non créé. gpu_required=false, local_ai_enabled=false, external_operations_enabled=false. Pas de nouveau test GPU, données d'entreprise, Windows client ni résistance à coupure électrique.

### Mesures P3 reconfirmées

Vingt PNG intégralement décodés et deux JSON lus ; médianes recalculées sur cinq répétitions, référence P2 7e714b45ac0c1a68dae3f1456f0faa60b060e40e, 250 objectifs / 20000 tâches fictives, égalité complète des six réponses attestée par le banc CI. Les nombres ci-dessous sont ceux de la CI 46482830470 et non de la précédente mesure.

| Fonction | Avant ms | Après ms | SQL avant/après |
|---|---:|---:|---:|
| Objectifs | 1160.517 | 4.862 | 501/1 |
| Statistiques 7j | 91.397 | 6.041 | 52/18 |
| Statistiques 30j | 387.730 | 7.819 | 190/41 |
| Agents | 232.365 | 21.378 | 126/5 |
| Missions | 589.163 | 47.015 | 255/5 |
| Missions commande | 622.563 | 71.530 | 255/5 |

UX 375/768/1440, accueil 172.386/141.800/147.274 ms. Pas de mesure PC propriétaire, de garantie de temps de réponse uniforme ni de certification de charge.

### Revue des têtes métier et passage de relais (lecture seule)

- Studio `1ea79384df4c3581407ce39901c950066e959e9d` (docs/studio/PHASE_I.md) : inspection Creative sans droit/transfert. Cloud `ae5bf4c1e26639646c1a27c59b991c85c743ffeb` (docs/multimedia/PHASE_H.md) : authorize_source/authorized_source/revoke_source et contrat de destination à composer. Lecture directe du coordinateur module_native_backup.py sur 2c5d1a8 : _studio_sources résout encore les medias.id/updated_at et ZIP commun, pas le store Creative vérifié du bundle. Le transfert natif et la restauration de cette nouvelle provenance restent BLOQUÉS pour 02/03 ; extension de contrat à qualifier ensemble (vrai store, autorisation exacte, révocation, refus divergences, atomicité/reprise interbases, P0 et témoin P2). Ne pas assimiler à socle_image, ni accorder des droits implicites.
- Automation `900a210146e6fd47780d2be5e804c5cd2012f26c` (docs/automation/INTEGRATION_NATIVE.md) : dossier de transfert des raccordements HTTP/CLI/web et 32 sources ; adoption permanente non effectuée dans le socle, le pin P4 ne contient pas Automation. Extension d'intégration à revoir explicitement sur sources et recettes exactes, préserver worker existant, réservation commune et P0/R05/R07/R09/P2, CAS, sans moteur parallèle. La confirmation E ne confère aucun droit Automation. Qualification commerciale native avec 06 distincte. L reste ouverte.
- CRM `309cee3a8e75731e5d7c102e292644990dafa42a` (docs/business/ROADMAP.md) : support fictif I3, labels visibles et CAS concurrent ; 476+1 attendus, I essentiel et MVP non déclarés clos ici. G non engagé à cette référence.
- Distribution `6ca81e9280868a58c729adb0b964d795cdd48b7a` (docs/commercialisation/PHASE_E.md) : E première configuration visible et sans écriture sur GET, nouveau lot 397+42 attendu ; les preuves 3ee5eba de 10 contrôles et quatre empreintes appartiennent au chantier 06. Le P4 composé reste épinglé à 6af61d2 (D), pas d'adoption E ou F ni de permission supplémentaire. F, signature, licences et redistribution ne sont pas certifiées.
- ComfyUI `671a4a72f63cc19b89fcf8728d131a83a981c96b` : profils FP16/GGUF et contrat loopback, aucune inférence réelle ni validation GPU dans P4.

Ces points sont des travaux d'intégration postérieurs aux pins validés P0-P4, et non une régression démontrée de leur périmètre initial. Ils sont bloquants pour l'intégration générale et les clôtures métier concernées ; ils ne sont ni adoptés ni déclarés qualifiés dans cette intervention. Aucune modification des branches métiers. Ne pas étendre le périmètre de la clôture pour masquer ces travaux.

### Décision

Les critères officiels de ROADMAP.md (P0 intégrité/confidentialité, P1 concurrence/idempotence/plafonds/bases historiques, P2 module fictif indépendant et compatibilité, P3 mesures et parcours 375/768/1440, P4 démarrage Windows/Linux sans GPU ni API payante, sortie audit comparatif/CI/risques/PR non fusionnée et validation PC distincte) sont satisfaits **sur le périmètre logiciel P0–P4 et la référence qualifiée 2c5d1a8**. Clôture de la consolidation logicielle de référence, non clôture de l'intégration globale : conserver la PR #3 en brouillon, aucun merge ni force push. Les extensions Creative/Automation et onboarding/licences restent ouvertes, avec coordination explicite avant adoption ; pas de déploiement ni de commercialisation. Le commit de consignation de ce rapport est documentaire et ne sera pas présenté comme qualifié par la CI de son parent. Validation PC, tests sur copie autorisée, sauvegarde/restauration réelle, signature, conformité juridique, licences et redistribution distincts. Aucune activation, migration/restauration réelle, appel API métier payant ni moteur parallèle. Les ZIP de CI sont temporaires : conservation durable des preuves dans un stockage autorisé à organiser par le propriétaire.
