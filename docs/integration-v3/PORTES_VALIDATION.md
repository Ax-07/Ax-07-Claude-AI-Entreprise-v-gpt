# Portes de validation
A ouverte : branche depuis SHA exact, références, inventaire et matrice, contrats, PR brouillon, aucun changement runtime. À vérifier : CI propre 9/9, six matrices 535 + 9 recettes natives (3264 exécutions), FFmpeg/FFprobe réels, Chromium, deux jobs P4, 37 Windows + 33 Linux applicables et quatre recettes croisées, vrais binaires, Setup huit contrôles et empreintes. Lire chaque journal ; télécharger et vérifier sept artefacts propres, provenance, SHA/CRC, manifestes, notices, SBOM, ressources ICO, payload exact ; vérifier compteurs et différences de checkout PR. Contrôler aussi les journaux historiques et artefacts nécessaires non vérifiés dans AUDIT.md. Toute preuve indisponible reste ouverte. Ne pas conclure sur CI verte seule.
B : import natif autorisé, refus et révocation, provenance persistée et vérifiée multibase, reprise/idempotence, Chromium, vrai FFmpeg ; tests historiques préservés.
C : adoption réelle des 32 sources et raccordements, vérificateur de transfert, HTTP/CLI/worker, CAS, P0 et R05/R07/R09/P2, recettes historiques sur vrai hôte.
D : CRM/MVP et Marketing sur vrai hôte, ports natifs, quatre canaux, refus profil/confirmation/reçu, empreintes et agrégats, sans effets externes.
E : ville, menus, source/généré concordants, Chromium 375/768/1440, pas de régression des parcours.
F : matrice complète, garanties socle, vrais outils, sauvegarde/restauration de fixtures, concurrence et performance comparées ; tests autonomes adaptés explicitement et traçables, pas d'exclusion cachée.
G : autorisation distincte de 06 J, contrat produit explicite, build Windows/Linux et Setup intégré, preuve de provenance, SBOM/notices, refus licence et autorisation ; pas de publication.
H : autorisation utilisateur, recette sur PC isolé et preuve réelle. Jamais de migration/restauration de données réelles sans autorisation.
Chaque porte a état ouvert tant qu'une preuve obligatoire manque. Aucune clôture métier globale déduite d'une recette isolée.

## Relevé du premier candidat A
7fe1f3e : 46531511411, 3264 réussites et Chromium, P4 skipped pour filtre de branche ; une archive UX vérifiée. Le correctif du filtre ne change pas les tests ni les pins historiques. Les 62 journaux historiques et 26 archives ont été vérifiés (PREUVES_A.md). La porte A exige encore neuf jobs effectifs sur le commit correctif, les sept archives de cette CI et leur vérification indépendante, et revue des limites documentaires. Les cahiers originaux ne sont pas retrouvés dans les fichiers disponibles, ne pas annoncer un inventaire exhaustif. La clôture de préparation A ne pourra pas valider une exigence métier non fournie. B demeure interdite avant décision A.

## Décision actuelle (01/12/2026)
A : **clôturée dans le périmètre de préparation documenté**, référence 982ad5a2acc74eb931f70012202da3b4bc6e9485, CI 46532943393. Les neuf jobs, neuf journaux et sept artefacts ont satisfait les critères ci-dessus, voir CLOTURE_A.md. L'exhaustivité des cahiers originaux reste non démontrée et séparée des preuves disponibles. B : non engagée, exige prochaine intervention autorisée ; toutes les autres portes inchangées, aucune autorisation dérivée. Les états ouverts historiques ci-dessus sont remplacés pour A uniquement par cette décision.

B engagée (B1). Aucun passage C. Le transfert réservé et le contrôle de bundle doivent être qualifiés, puis l'adoption hôte et les usages sûrs ainsi que les critères résiduels de PHASE_B.md. La porte A historique reste acquise sauf régression démontrée.

B1 qualifiée dans son périmètre d'import réservé. B2 doit démontrer les nouveaux tests, le port brouillon et les refus, la restauration de fixtures et la qualification historique sélectionnée, puis poursuivre les raccordements et usages restants. A maintenue, B ouverte, C non engagée.

B2 qualifiée sur son périmètre. B3 exige six matrices 535+9+6+6+6+67, P4 74, Chromium B2/B3 et sept ZIP contrôlés ; pas de clôture B sans critères métier restants. C non engagée.

B3 non clôturée : 46605409250 échec partiel. Exiger nouvelle qualification complète du correctif, même compteurs 3848, deux suites historiques adaptées sans contourner P0/P2 et preuve Chromium B3. PREUVES_B3_CI.md. B ouverte, C non engagée.

Nouvelle porte candidat B3 correctif + B4 initial : six matrices 535+9+6+6+6+3+67=632 chacune, plus P4 74 =3866 ; Chromium B2/B3/B4 et sept archives. Le B4 montage complet/rendu sous droits distincts et les qualifications historiques restantes ne sont pas clôturés.

Candidat B5 : conserver 535+9+6+6+6+3+2 et 83 historiques Linux/84 Windows, soit 650/651 par environnement, 74 P4 et Chromium B2/B3/B4/B5, 3977 exécutions attendues, sept artefacts indépendants. Aucun skip. Rendu Creative et clôture B non acquis.

Porte B3 correctif/B4 initial franchie sur 46608005924 (PREUVES_B4_CI.md). Porte B5 distincte et exigences résiduelles de B non satisfaites ; aucun C.

Porte B6 : 535+9+6+6+6+3+2+3 et 100 historiques Linux/101 Windows =670/671, 4097 exécutions avec 74 P4 ; neuf journaux, sept ZIP, Chromium B2/B3/B4/B5/B6. Aucun skip. Ne pas clôturer B sur la seule réussite du précontrôle technique de pièces.

Porte B5 franchie sur 46610148498, PREUVES_B5_CI.md. B6 4097 exécutions attendues, qualification et droits de rendu restent ouverts.

Porte B7 : 677 Linux/678 Windows, 4139 exécutions dont P4 74, neuf journaux, sept ZIP, Chromium B2-B6, trois historiques finance HTTP et quatre maintenance adaptés, aucune exclusion nouvelle. B ouverte.

Porte B7 finale de ce candidat : 535+9+6+6+6+3+2+3+1 et 107/108 historiques, 678/679 par environnement, 4145 avec P4 74. Chromium B2/B3/B4/B5/B6/B7, sept ZIP, zéro skip. Le montage composé et les droits distincts restent ouverts.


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
