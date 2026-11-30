# Procédures de préparation réglementaire I — NON ACTIVÉES

Sources revues le 30/11/2026. Aucun traitement réel, notification, contact, déploiement, fiscalité ni classement approuvé. Hypothèse France/UE ; les portes de PORTES_I restent ouvertes.

## RGPD — pré-registre à compléter
| Activité potentielle | Données/personnes | Rôle et finalité à confirmer | Preuves ou limites |
|---|---|---|---|
| Profil local / authentification | utilisateur, secrets de session et configuration | utilisateur responsable ou autre selon usage | isolation B/D ; inventaire réel, accès et durée à préciser |
| Objectifs / missions / CRM | personnel, prospects, clients, contenus | client responsable possible ; rôle éditeur à déterminer | données fictives du paquet isolé ; stores futurs non composés |
| Fournisseurs IA | prompts, médias, métadonnées, éventuelles personnes | rôles et finalités par fournisseur | aucun fournisseur actif ; contrat, localisation, réutilisation et transferts à vérifier |
| Assistance | états minimaux, éventuellement contact/ticket futur | rôle à déterminer pour assistance future | H 12/9 champs locaux ; aucune collecte externe qualifiée |
| Vente / licences / facturation | identité, contact, facture, paiement, ID licence | éditeur potentiellement responsable selon activité | F fictive, aucun paiement ; règles fiscales/durées et droits à établir |
Pour chaque ligne avant traitement réel : nom/contact responsable, DPO le cas échéant, base légale, catégories précises, destinataires, sous-traitants, pays/transferts, durées/critères et purge, mesures techniques/organisationnelles, procédure droits, analyse AIPD si risque élevé, preuve et revue. Pas de durée légale inventée.
Procédure droits : réception par canal approuvé, authentification proportionnée, recherche des stores autorisés, suivi et réponse selon art. 12 (en principe un mois, extension motivée si conditions), exceptions légales, preuve minimale, pas d'effacement automatique irréversible. Export multistores à qualifier séparément.
Violation : identifier et contenir selon procédure autorisée, conserver preuve minimale et chronologie ; sous-traitant informe le responsable sans délai indu ; responsable évalue risque, documente et notifie autorité si risque selon art. 33 (si possible sous 72 h), personnes si risque élevé selon art. 34 et exceptions. Aucune notification fictive vers CNIL. Sources https://www.cnil.fr/fr/RGPD-le-registre-des-activites-de-traitement et https://www.cnil.fr/fr/reglement-europeen-protection-donnees/chapitre4 .

## AI Act — fiche de qualification par usage
Inventorier système/version, modèle/version, finalité prévue, public, secteur, données, fournisseur/déployeur, rôle GPAI éventuel, usages interdits art. 5, haut risque art. 6/annexes I et III, transparence art. 50, supervision humaine, formation art. 4, robustesse et preuves. Ne pas classer tous les assistants comme faible risque : réexaminer notamment décisions relatives à emploi, éducation, services essentiels ou autres usages sensibles. Cloud/Studio/Automation/CRM non composés ici, classification réelle inconnue. Préparer notice des limites et vérification humaine sans prétendre à une certification.
Calendrier revu Commission : application générale 02/08/2026 sous exceptions ; AI Omnibus entré en vigueur 27/07/2026, haut risque annexe III 02/12/2027 et intégré annexe I 02/08/2028. Revoir obligations déjà applicables et texte consolidé avant production. https://digital-strategy.ec.europa.eu/en/faqs/navigating-ai-act ; https://digital-strategy.ec.europa.eu/en/news/ai-omnibus-enters-force .

## CRA — dossier technique et procédure incident à blanc
Classifier produit/éléments numériques et opérateur ; relever versions, architecture, surface d'attaque, dépendances/SBOM, risques, correctifs, sécurité par défaut, tests, procédures de vulnérabilité coordonnée, période de support et informations utilisateur ; déterminer évaluation et documentation obligatoires selon classe. G simule seulement, pas de correctif distribué. H n'est pas un canal de signalement commercial.
Exercice papier : à T0, qualification d'une vulnérabilité activement exploitée ou d'un incident grave selon art. 14, personnes responsables et périmètre [à désigner], horodatage, impact, mesures et preuves. Alerte précoce dans 24 h et notification complémentaire dans 72 h dans les situations de l'article ; échéance du rapport final et information utilisateurs à vérifier selon type d'événement. Préparer canal officiel/CSIRT/ENISA, jamais d'envoi de fixture. Ne pas confondre CRA avec violation RGPD. Art. 14 applicable depuis 11/09/2026, application principale 11/12/2027. Source https://eur-lex.europa.eu/eli/reg/2024/2847/2024-11-20/eng et https://digital-strategy.ec.europa.eu/en/policies/cra-reporting . Procédure complète et essais de réponse réels restent non qualifiés.

## TVA — arbre de décision pour comptable
| Situation hypothétique | Points de contrôle avant calcul |
|---|---|
| France B2C/B2B | établissement, assujettissement/franchise, nature prestation, taux, mention facture, exigibilité |
| UE B2B | statut assujetti et preuve, lieu de prestation, autoliquidation selon règle applicable, déclaration |
| UE B2C | qualification service électronique ou autre, pays consommateur, établissement et conditions du seuil, taux et OSS éventuel |
| Hors UE | règles locales, territorialité et preuves, obligations spécifiques |
Le seuil UE de 10 000 EUR concerne sous conditions certaines opérations transfrontières B2C (services TBE et ventes à distance de biens), pas tout chiffre d'affaires ni dispense générale de TVA ; vérifier établissement unique, année courante/précédente et option le cas échéant. Aucun taux, régime ni immatriculation choisi. Pas de TVA réelle ni facture. Sources https://www.impots.gouv.fr/professionnel/suis-je-concerne-0 ; https://vat-one-stop-shop.ec.europa.eu/one-stop-shop_en . Raccordement CRM en J seulement sur autorisation.

## Accessibilité — plan de recette future
Champ : commerce électronique et autres catégories visées depuis 28/06/2025 ; déterminer type de service/produit, taille et exception éventuelle (notamment microentreprise fournissant des services, pas exemption générale de tout produit). Source https://www.economie.gouv.fr/dgccrf/les-fiches-pratiques/professionnels-vos-produits-et-services-doivent-etre-conformes-la-directive-accessibilite . Aucune dispense ni label. Choisir référentiel applicable avec spécialiste.
| Recette | Critère attendu | État |
|---|---|---|
| A11Y-01 | parcours clavier intégral, ordre focus, pas de piège | à exécuter |
| A11Y-02 | titres/landmarks, nom-rôle-valeur et lecteur écran | à exécuter |
| A11Y-03 | contrastes texte et contrôles, information non fondée sur seule couleur | à exécuter |
| A11Y-04 | zoom 200/400 %, reflow et texte espacé | à exécuter ; 375 px H seul déjà testé |
| A11Y-05 | erreurs, instructions, messages dynamiques annoncés | à exécuter |
| A11Y-06 | Setup, licence, export et assistance accessibles | à exécuter sur Windows client et Linux |
| A11Y-07 | alternatives aux images/médias et documentation accessible | à exécuter |
| A11Y-08 | commerce, prix, commande, rétractation et assistance future | non disponible, dépend de J/L |
Les recettes Chromium H montrent affichage mobile, navigation et états, pas audit RGAA/WCAG/EN301549 complet ni test lecteur écran. Consigner versions, outils, captures, défauts et remédiations. Aucune publication ou conformité déclarée.
