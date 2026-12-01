# Phase F — génération d'images exclusivement simulée
Prérequis E : 3f689d3 / 46449048693, 9/9 jobs, 438 tests par configuration, 30
contrats sur chaque OS, recette Chromium réelle R05. E clôturée en simulation.
Aucun fournisseur d'image réel, clé, réseau, modèle téléchargé, abonnement ou
appel payant. Le seul modèle image est demo-image, moteur géométrique
déterministe local Python standard library (pas une IA). Ne pas confondre
avec un modèle de génération commercial.
## Catalogue, estimation, UI
text_to_image et image_to_image ; ce dernier reflète/recolore une référence
géométrique fixe, pas de fichier utilisateur, URL ni upload. Formats 640x360,
360x640, 512x512. Une image par demande ; le champ historique duration vaut 1
pour les images et l'UI l'intitule nombre d'images. Catalogue dynamique, unité
image et tarif simulé zéro ; version F distincte du catalogue vidéo, pas de
changement d'approbations existantes. Pas de prix commercial inventé.
## Persistance et sécurité
Même Repository SQLite v3, même clé idempotente et empreinte de demande,
validation propriétaire explicite de la simulation, exclusion interprocessus,
soumission/suivi/annulation/récupération existants, pas de nouvelle file ni
registre financier. Aucun devis financier R05 pour demo-image. Même stockage
de médias et quotas ; nom interne result.png déterminé par demande immuable,
aucun chemin libre, transfert simulé, SHA-256, CRC des chunks, dimensions,
décodage zlib borné, publication sans remplacement. Fichier corrompu refusé,
réessai explicite sur transfert échoué (max trois, jamais nouvelle génération).
Prévisualisation image/png authentifiée, nosniff, no-store et même contrôle
d'intégrité que la vidéo. PNG réels RGB 8 bits, pas de prompt en clair dans
le fichier, pas de métadonnée externe. PNG intégrés aux captures et restaurations
coordonnées R05, manifeste compatible archives vidéo historiques.
## Recette
Tests catalogue et paramètres, PNG/dimensions/CRC, persistance, concurrence
avec vidéo, échec transfert, refus paiements et références externes, API et
prévisualisation authentifiée, altération, zéro coûts/réserves ; Chromium
décodage réel, consentement, historique après actualisation et responsive.
Test sauvegarde PNG octet pour octet sur vrai R05, corruption refusée.
Recettes R05 repinnées au socle 500f2a4, dont tests HTTP contre perte registre.
F n'est pas clôturée avant CI intégrale. Pas de nouveau fournisseur commercial,
image réelle IA ou import d'image utilisateur dans cette première recette.

## Recette corrective F
46452164683 / ffe1f1c : neuf journaux consultés. Chromium vert (PNG réel
512x512, persistance, responsive, R05 positif), contrats du socle 500f2a4
32/32 sur chaque OS. Six suites Python : 446 tests exécutés, 445 réussis,
une erreur identique test_shared_queue_and_concurrent_claim : operation_busy
est le refus normal du verrou non bloquant. Correction exclusivement du test :
seul ce code de conflit est accepté, huit résultats classés, exactement une
soumission acceptée, sept refus, un seul événement submitting, vidéo toujours
ready jusqu'à annulation de l'image. Aucun verrou ni code métier modifié.
Clôture F conditionnée à la CI corrective ; G non engagée avant preuve.

## Clôture définitive F — 30 novembre 2026
635ecc8 / 46454426799 : 9/9 jobs, neuf journaux consultés, 446 tests par
configuration et 32 contrats par OS, Chromium PNG et R05 positifs. Recette
concurrente réussie sur les six environnements, une acceptation, sept refus,
une seule transition submitting. Clôture logicielle F, G engagée sans phase
intermédiaire. Aucun changement de verrou ou de code métier pour la correction.
