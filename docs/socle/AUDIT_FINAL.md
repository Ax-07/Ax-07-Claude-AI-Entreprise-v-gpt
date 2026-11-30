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
