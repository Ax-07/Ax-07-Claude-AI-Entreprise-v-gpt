# Remise hôte native Marketing — G4 qualifié, adoption permanente à vérifier
Source de référence qualifiée : 2ab0641325c5cb0398288921e0dd3faf499f90e7, CI 46509929118. La branche commerciale ne modifie ni le serveur commun d'une autre branche, ni son registre d'outils, ni le lanceur distribué. Pas de deuxième serveur, chargement dynamique, chemin utilisateur, appel réseau, worker ou autorisation implicite.

## Entrées existantes à adopter explicitement par l'hôte de confiance
- `ai_studio.business.marketing.Marketing` : service sur base démo déjà isolée et initialisée, CRM natif. L'hôte doit garantir que la base de démo correspond à son propre profil et qu'elle n'est pas la base réelle. Ne pas ouvrir/créer un store manquant pour satisfaire une lecture.
- `marketing_native.compose_linked(m,cfg,*,item_key,expected_handoff_digest,bundle_name,bundle_digest,studio_export_id,cloud_references,automation_receipt_id,confirm)` : email, reçu natif simulé lié à l'empreinte du dossier éditorial exact ; confirmation propriétaire distincte, cfg fourni par l'hôte, nom de bundle et SHA indépendant.
- `marketing_native.compose_media(m,cfg,*,item_key,expected_handoff_digest,bundle_name,bundle_digest,studio_export_id,cloud_references,confirm)` : social/web/video sans reçu Automation. Les résultats restent historiques, ne constituent ni licence ni autorisation de publier.
- `compose` historique v1 maintenu pour corrélation seulement ; ne pas le sélectionner comme preuve de liaison éditoriale v2.
- Pas de route HTTP/outil agent/transport ajouté. Toute exposition future exige une décision séparée sur la surface et les contrôles R07, session/Host/Origin, P0/R09/P2, droits du profil et limites, dans l'hôte qui possède ces contrôles. Aucun usage de ModuleRegistry pour contourner les listes fermées.

## Recette d'acceptation d'adoption (à exécuter sur le véritable assemblage)
| Contrôle | Critère |
|---|---|
| Provenance d'assemblage | Commit de l'hôte, SHA commerciaux et quatre modules exacts, fichiers inclus au build, manifestes et SBOM ; pas de montage de secours de checkout à l'exécution |
| Présence de ports | Appel explicite des deux ports natifs dans le produit composé, même service Marketing et même coordinateur P2 ; aucune importation depuis config ou chemin utilisateur |
| Profil | Démo isolée appartenant au profil de l'hôte ; absence de store, store périmé, profil croisé, symlink et empreinte incorrecte refusés, aucun store créé par inspection |
| Autorisation | Confirmation absente et contexte non autorisé refusés avant toute opération ; pas d'outil agent, pas de worker, aucun transport, R07/R05 séparés |
| Recette positive | Dossier éditorial approuvé, vraie fixture Studio/Cloud, vrai reçu Automation désactivé pour email ; quatre canaux ; refus du reçu non lié et sur canaux non email |
| Intégrité | SHA-256/FFprobe, mêmes préimages que G4, relecture dossier et bundle, archives/données communes inchangées, aucune migration, aucune restauration réelle |
| Distribution | Véritable exécutable Windows/Linux si cette adoption fait partie du produit distribué ; vérification indépendante des artefacts ; aucune activation ni distribution commerciale |

Le code des ports est qualifié au pin commercial ci-dessus. La recette CI existante `outils/recette_marketing_native.py` reproduit les appels sur de vrais modules épinglés dans un profil temporaire mais ne valide pas cette adoption permanente. Les sources hôte constatées ne l'ont pas incorporé. Les critères non disponibles ne sont pas déclarés satisfaits. Le travail de mise en place dans le socle/distribution est réservé à leurs branches autorisées.

## Déclarations CRM
Le contrat `crm/evidence.py` accepte seulement email, telephone, contract. G n'élargit pas ce registre et n'invente aucune preuve sociale/web/vidéo ; le statut unsupported_channel est explicite et ne signifie pas un consentement nul ou une autorisation. La qualification juridique et l'autorisation de contact restent hors démonstration. La phase H reste non engagée tant que la décision globale G est ouverte.
