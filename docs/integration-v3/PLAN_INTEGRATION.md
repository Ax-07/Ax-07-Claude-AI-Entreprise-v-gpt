# Chantier 07 — plan d'intégration
30/11/2026, phase A ouverte. Hôte de confiance : decec1656121627c65d074d47e47991a8b130504. Branche integration-command-hq-v3 uniquement, PR brouillon vers refonte-ux-ui-v2. Les six sources restent en lecture seule. Pas de fusion de PR, force push, activation, envoi, achat, appel métier payant, modification de profil réel ou moteur parallèle. Conservation P0/R05/R07/R09/P2 et P1/P3/P4 applicables. Un seul serveur, orchestrateur, worker et moteur financier commun. Les recettes composées temporaires ne constituent pas une adoption.

| Phase | Travail | Dépendance |
|---|---|---|
| A | Inventaire, contrats, risques, références, qualification baseline | CI et preuves |
| B | Adopter Studio et Creative natifs, import et provenance sauvegardable | A |
| C | Adoption des 32 sources Automation et trois raccordements | B |
| D | CRM et Marketing, ports natifs et preuve intermodule | C |
| E | Ville, navigation, agents, UX commune, source HTML et génération | D |
| F | Qualification multibase, concurrence, sécurité, performance, historique | E |
| G | Distribution de développement intégrée | F et autorisation explicite de franchir 06 J, contrats applicables |
| H | Recette PC, installation sur profil isolé | G et autorisation explicite |

Privilégier les fichiers métiers nouveaux, revue ciblée à trois voies pour les fichiers communs. Ne pas importer les versions autonomes de server.py/db.py/backup.py/approvals.py/__main__.py en bloc. Conserver les protections de l'hôte et ajouter uniquement les raccordements vérifiés. Chaque phase exige commit exact, CI complète, artefacts et refus négatifs. Toute évolution des pins est explicitement revue. Ne pas réduire les compteurs ou ajouter des tests vides.

## État actuel (01/12/2026)
A clôturée dans le périmètre de préparation documenté sur 982ad5a2acc74eb931f70012202da3b4bc6e9485 / CI 46532943393. Voir CLOTURE_A.md. B non engagée ; ouvrir uniquement dans une intervention autorisée ultérieure. Toutes les restrictions et dépendances C-H restent inchangées. Ce jalon n'est pas une qualification du produit intégré.
