# Registre initial (revue statique ciblée, non exhaustif)
| ID | Priorité | Constat au commit de référence | Validation attendue |
|---|---|---|---|
| R01 | P0 | backup.py:217-278 : arrêt estimé par heartbeat, restauration non atomique, WAL supprimé | Verrou réel, test interruption, état précédent récupérable |
| R02 | P0 | runner.py:161, chat.py:120, db.py:363-365 : contenu brut dans événements | Métadonnées seules, filtrage secret, tests |
| R06 | P0 | backup.py:53-85,150-171 : suppression avant remplacement, périmètre médias incomplet | Conservation d'une copie vérifiée après échec |
| R03 | P1 | db.py:404-405, orchestrator.py:31-35,209-242 : sélection/prise distinctes | Acquisition atomique et reprise |
| R04 | P1 | llm.py:302-343 : réserve non bornée au restant de la tâche | Refus/réduction avant appel |
| R05 | P1 | llm.py:42-62, runner.py:139-145 : nouvelles tentatives et libération après échec incertain | Réconciliation sans double dépense |
| R07 | P1 | tools/__init__.py:75-100 : sensibilité non imposée par le registre | Politique de refus par défaut |
| R08 | P1 | docs/IA_LOCALES.md:12-18 : jobs bloqués après arrêt | Reprise contrôlée |
| R09 | P1 | db.py:247-342 : migrations à chaque connexion | Versionnement et verrou |
| R10-R14 | P2-P4 | Branches non protégées déclarées, dépendances non verrouillées, frontend concentré, matériel, multi-entreprises | Vérifications et contrats dédiés |
Autres points : auth.py:55-60 session persistante ; server.py:934-935 erreurs internes exposées ; CSP inline. Aucun incident ni fuite réelle démontrés. Pas de test sur données réelles ni scan CVE exhaustif.

### Suivi R02
Première correction : événements d'outils sans arguments/résultats, filtrage de secrets configurés, formats connus et emails avant troncature. Risque résiduel : autres données personnelles dans messages libres, historiques antérieurs, sorties CLI, contenus métier et journaux workers à auditer. Ne pas déclarer R02 clos avant tests et revue complémentaire.

### Suivi R01 / R06
Première réduction du risque : conservation de l'ancienne copie locale/externe durant publication, récupération contrôlée après interruption avant publication, verrou de sauvegarde/restauration et refus de suppression WAL/SHM/journal. Base de restauration préparée avant remplacement. Tests fictifs ajoutés, CI non encore validée. Le verrou n'exclut pas les processus métier ; l'échange base/dossiers et la reprise après arrêt brutal restent à sécuriser. Périmètre média, cohérence inter-fichiers et durabilité disque à examiner. Ne pas clore ces P0.

### Suivi R01 — deuxième lot
Barrière coopérative DB/serveur et restauration exclusive ; journal de reprise et rollback préservant les versions déplacées. Commande : arrêter les processus, python -m ai_studio recuperer-restauration ; redémarrer après succès. Pas de contournement par --forcer. Non certifié tant que CI non verte, tests de crash réel et durabilité disque non réalisés. Les anciens exécutables et accès hors DB ne respectent pas la barrière ; cohérence fichiers/médias à traiter.

Tests complémentaires : processus distincts, reprise d'un rollback interrompu. La capacité Windows est bornée à 256 descripteurs coopératifs simultanés ; saturation = refus. Les fichiers de verrou persistants ne doivent pas être supprimés pendant l'exploitation. La récupération est explicite, pas un redémarrage automatique ; une ambiguïté de versions exige une intervention manuelle.

### Suivi R01/R02/R06 — médias et cohérence
Manifestes v2 incluent médias et vidéos, rollback compatible v1/v2 ; contrôle de changement par empreintes et data_version (non garantie atomique). Worker local et store soumis à la barrière de maintenance ; sous-processus sans sortie brute, erreurs HTTP fournisseur classifiées et erreurs IMAP/notification minimisées. Restent : engine.sqlite et outputs locaux à sauvegarder ensemble, processus externes non coopératifs, données métier libres dans autres logs (commerce, validations, tâches), historiques existants, test de coupure réelle. Les anciens manifestes ne contiennent pas les médias ; préserver et vérifier manuellement après restauration. Pas de clôture P0 avant CI et revue résiduelle.

### Suivi P0 — file et journaux commerciaux
File IA locale et outputs capturés ensemble sous verrou exclusif spécifique ; v3 compatible v1/v2, vérification des jobs terminés. Modèles/venv exclus, pas de relance automatique à la restauration ; jobs queued préservés et susceptibles d'être repris au lancement ultérieur du worker. Journaux commerciaux/approbations minimisés, résultats métier et historiques non purgés. CI précédente a détecté une perte de catégorie notification, corrigée sans affaiblir le test. R01/R02/R06 restent ouverts jusqu'à CI complète et validation des limites décrites dans AUDIT_P0.md.

### Revue de clôture complémentaire
R01 : tests d'arrêt réel de processus (os._exit), reprise via CLI et blocage si archive d'origine manque, à confirmer par CI. R02 : contrat notifications locales historique maintenu, option private_previews pour aperçus email/validation ; journaux persistants minimisés, autres notifications et événements libres (titres tâches/objectif/missions, chemins, alertes sécurité) à revoir. R06 : cohérence globale optimiste et durabilité électrique non démontrées ; aucune clôture définitive. P1 reporté tant que critères P0 non satisfaits.

### Revue P0 — capture exclusive et événements
R06 : option hors ligne exclusive pour processus coopératifs ; capture normale reste optimiste, contrôles total_changes et après vérification, refus des liens/jonctions/fichiers spéciaux. Pas de promesse de snapshot physique ni de protection des accès externes. R02 : minimisation des titres, notes et chemins dans événements ciblés ; historiques et alertes métier restant à examiner. R01 : CI Linux de 9a453fc réussie, validation Windows et nouvelle tête requises. P0 reste ouvert, P1 conditionné.

Complément : empreinte du fichier de configuration contrôlée pendant la capture, liens/configuration non ordinaire refusés, tests dédiés confidentialité titre/objectif. 9a453fc : cinq suites Python 387/387, Chromium vert, Windows 3.11 annulé ; aucune prétention de CI intégralement verte. Dernière tête à tester.

### Revue de validation 6ddca79
CI intégralement verte 7/7, six suites de 394 tests. R06 : défaut de rétention local/externe constaté (conservation par nom sans intégrité), garde conservatrice ajoutée, trois tests. R02 : outcome de decide recopié dans events, catégorie fixe substituée, deux tests. R01 : récupération sur arrêt de processus testée sous Windows/Linux ; durabilité électrique et recette réelle distinctes. Risques ouverts jusqu'à CI du correctif et décision de sortie, P1 non lancé. Voir AUDIT_P0.md pour recette propriétaire et limites. Aucun nettoyage de données réel.

### Validation 983a167
CI 1/7 (Chromium), six suites Python 398/399, unique erreur commune : copie locale nouvellement publiée supprimée par la rétention avant copie externe. R06 : garde du chemin publié local/externe, un test supplémentaire, anciens tests inchangés. R02 : les deux tests de confidentialité du dernier lot passent dans les six suites ; aucun changement de confidentialité supplémentaire. R01 : scénarios déjà testés. Clôture logicielle conditionnée à nouvelle CI complète, recette matérielle distincte, P1 non engagé.

### Clôture logicielle P0 — efca193
CI 7/7, 400/400 par environnement Python, aucune annulation ; R01/R02/R06 clos pour le périmètre logiciel vérifié. Conditions d'exploitation et recette matérielle restent ouvertes, pas de déploiement ni fusion. R03 P1 : claim atomique, protection cycle et récupération, blocage des tâches interrompues pour vérification humaine ; sept tests nouveaux en attente de CI. R03 reste ouvert jusqu'à preuve CI ; R04/R05/R07/R08/R09 non traités. Le mécanisme n'offre pas d'exécution exactement une fois des effets externes, notamment retries API et anciennes versions non coopératives.

### P1 R03 / R04
R03 : 1984a4c CI 7/7, 407/407 par suite ; validé pour concurrence coopérative et récupération testées, idempotence externe R05 distincte. R04 : soldes de quatre plafonds unifiés pour réservations LLM et fixes (TTS, Brave), mission avec/sans PM ; tests ajoutés, nouvelle CI requise. R05 reste ouvert : estimation et coût réel, retries, TTL de réservations, échecs incertains ; quota numérique de recherches et contrôle des tarifs distincts. Aucune réouverture P0.

### R04 / R05
R04 validé sur da76967 : 7/7, 416 tests par suite. R05 engagé : registre persistant, règlement idempotent, refus de rejouer transport ambigu, réconciliation manuelle sous verrou, alerte dépassement ; dix tests en attente. Réservations antérieures sans registre : TTL historique maintenu (recette de mise à niveau à faire moteur arrêté et factures vérifiées). Risques résiduels : coût fournisseur réel, imputations sur périodes de règlement, intégrité externe, cache et quota de recherches, autres outils payants éventuels, processus non coopératifs. Pas de garantie exactly-once externe. P0 inchangé.

Complément R05 : OpenAI usage absent non converti en zéro ; réserve active protégée contre règlement étranger ; aucune reprise payante d'une tâche ayant une réserve active/incertaine ; cache Brave publié avant règlement, même vide. Quatre tests complémentaires. Limites maintenues : anciennes réservations TTL, appels hors registre, fenêtre de reprise de discussion sans tâche (avant TTL), cache externe supprimé, quota numérique, facture fournisseur et période de comptabilisation manuelle. R05 non clos avant CI.

R05 : quota partagé entre Brave et recherche native, réservations conservées sans expiration y compris lignes héritées adoptées sans suppression, anciennes quantités inconnues bloquent nouvelles recherches jusqu'à réconciliation. Discussions : clé de fil pour éviter le rejeu immédiat d'un appel non résolu. Limites : fournisseur peut dépasser max_uses ou facturer différemment, factures manuelles et date de règlement UTC, cache supprimé, répétition d'une requête déjà réglée hors déduplication active. R05 non clos avant CI ; R07 conditionné. P0 inchangé.

### R05 / R07
R05 clôture logicielle sur f59b278, 7/7, 437 tests par suite ; limites d'estimation et facturation fournisseur distinctes. R07 engagé : intersection des droits, propositions sensibles explicitement classées, reçu de validation et contrôle de l'exécuteur, verrou de décision/reprise et protection des avis tardifs ; neuf tests, CI attendue. Risques résiduels : accès Python/SQLite direct et ancien binaire non coopératif, configuration fournisseur modifiable, autorisation locale non signature d'identité, circuit de mise en file juridique conservé. Anciennes opérations externes incertaines sans reçu non rejouées ; vérification propriétaire nécessaire. P0 inchangé.

### R07 — relecture juridique (correctif en attente de CI)
0308bbd : 1/7 jobs réussis, six suites 445/446, erreur de fixture de délégation avec identité incohérente. Correctif sans affaiblissement des droits : rôle chef de projet réel et test de refus forgé. Blocage des décisions avant relecture, digest du payload courant, identité de tâche juridique, invalidation sur modification, notifications filtrées et contrôle avant reprise. Dérogation seulement après avis bloquant ou indisponibilité constatée ; anciennes preuves absentes réexaminées ou opération incertaine maintenue. Huit tests ajoutés. Limites : intégrité locale coopérative, qualité de l'analyse juridique par IA, éventuelles sources de travail modifiables distinctes du contenu d'approbation, pas de preuve de compréhension du modèle ni de certification légale. R07 non clos ; R08 conditionné. P0/R05 inchangés.

### R07 — dossier effectivement transmis
2223423 validé 7/7, 454 tests/suite. Défaut bloquant : source mutable et troncature de la matière juridique alors que le digest portait sur le payload complet. Correctif : lecture directe du dossier version 2, segments séquentiels, réception liée à l'essai et à la tâche attribuée, refus de l'avis sans transmission complète ; snapshot du storyboard de rendu dans le payload. Avis favorables historiques sans nouvelle preuve non réutilisables. Reste : compréhension/qualité non certifiées, vidéo et pièces binaires à contrôler humainement (avis favorable interdit pour pièces jointes soumises à relecture et storyboard historique absent), budget/étapes bornés, accès administrateur et paramètres hors frontière. Six tests nouveaux ; CI requise. R07 non clos, P0/R05 inchangés.

R07 — CI 1d17b03 : 1/7 réussi, six suites 458/460 (1 échec, 1 erreur), deux fixtures historiques incompatibles avec la lecture obligatoire. Tests renforcés. Trois contournements du contrat de transmission démontrés en revue et corrigés : compactage des segments, avis dans le même lot que la lecture, réutilisation d'un numéro d'essai après pause. Deux nouveaux tests. Limites inchangées : transmission, non compréhension ; limites de contexte et coût ; contrôle humain des binaires. Nouvelle CI obligatoire avant clôture. P0/R05 non rouverts.

R07 — c1b09e1 : régression du test moteur juridique (IndexError, scénario interrompu avant réception complète) ; correction de la configuration de test et assertions supplémentaires de succès réel et d'absence d'avis prématuré. Les protections et budgets de production restent identiques. Nouvelle CI intégrale requise ; pas de défaut logiciel P0 démontré.

### R07 / R08
R07 clôture logicielle sur 1f25126 : CI 7/7, 462 tests par suite ; limites d'analyse juridique et de contrôle humain documentées. R08 engagé : acquisition conditionnelle, jeton, démarrage unique, déduplication active et clé optionnelle, enfant propriétaire de la fin ; récupération sous deux verrous et état interrupted sans replay ; reprise et sauvegarde bloquées jusqu'à vérification humaine. Risques résiduels : ancien binaire/accès SQL direct, descendants non coopératifs, vérification matérielle et compatibilité GPU, fichier non vide ne garantit pas décodage intégral, répétition volontaire sans même clé après achèvement. Pas de preuve GPU, CI nouvelle tête nécessaire. P0 inchangé.

### R08 / R09
R08 clôturé logiciel sur a8151a0 / CI 46440716029 : 7/7 jobs, 472 tests dans chacune des six suites Python, les dix tests R08 dans chaque suite, Chromium vert ; sept journaux récupérés et contrôlés. Limites GPU, descendants non coopératifs et vérification humaine maintenues. P0/R03/R04/R05/R07 restent clos sur leur périmètre.
R09 ouvert : registre et version concordants, migrations additives atomiques et uniques ; archive ancienne acceptée sans écriture. Risques résiduels : ancien exécutable ignorant le registre, schéma historique atypique ou corruption hors registre, migrations futures à ajouter sans modifier la version 1, contention SQLite, recette de restauration réelle distincte. CI de la nouvelle tête et audit de compatibilité requis.

R09 : CI 19b4c03 / 46444864763 non verte (six suites 480/481, une fixture historique commune, Chromium vert). Correction ciblée et contrôles supplémentaires de registre/archives, nouvelle CI requise. Aucune clôture R09/P1 ni lancement P2 avant preuve. Ancien exécutable et accès SQL non coopératif restent hors garantie ; validation du registre ne constitue pas un audit exhaustif de toutes les tables ni une preuve cryptographique. Recette PC distincte.

### Clôture R09/P1 et ouverture P2
CI 85b2bf5 / 46446074713 terminée en succès : 7/7 jobs, six suites de 485 tests chacune, Chromium vert ; sept journaux récupérés et contrôlés. Les dix tests de migrations, trois recettes R09 de sauvegarde/restauration, 21 tests R05 et 43 tests P0 par suite réussissent ; fixture chat historique corrigée. Aucun défaut bloquant R09 démontré après revue. R09 et P1 clôturés logiciellement, P0 et autres clôtures maintenus. Recette propriétaire sur données réelles distincte.
P2 en cours : risque d'incompatibilité des configurations futures traité par refus ; format historique et clés d'extension conservés, pas de migration disque. Registre module v1 en lecture, ne constitue pas un isolement de code Python non fiable ; seuls modules de confiance composés explicitement. Les contrats d'écriture, autorisations propriétaires, intégration des branches métiers et autres fournisseurs restent à spécifier/tester sans moteur parallèle. Validation CI requise, aucune activation réelle.
