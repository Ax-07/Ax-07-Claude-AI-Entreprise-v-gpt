# Studio natif — Lot 07B : contrat candidat des automations de clip

## Objectif ergonomique

S'inspirer des enveloppes de clip d'Ableton : mode A, courbe directement dans le
clip, paramètre sélectionnable, double-clic pour ajouter un point, déplacement
temps/valeur, suppression, puis crayon et interpolation avancée. Une automation
appartient au clip et non à la piste. Elle suit les mouvements et les copies.

## Contrat candidat v3 (non activé)

Le module `ai_studio/studio/automation_curves.py` est une bibliothèque pure.
Le validateur de production `models.validate` continue de n'accepter que v1/v2.
Le prototype audiovisuel actuel reste v2 : aucune enveloppe n'est encore
éditable ou rendue dans la fenêtre. Ne pas ouvrir les documents v3 à l'API
ni à l'export avant de mettre à niveau tous les consommateurs (React, studio,
propositions, modèles, rendu, publication). La validation candidate vérifie
le document complet, y compris les contraintes v2 et la limite JSON existante.

Exemple de champ d'un clip vidéo de deux secondes :

```json
{
  "automation": {
    "opacity": {
      "interpolation": "linear",
      "points": [
        {"offset": 0, "value": 0},
        {"offset": 120000, "value": 100000},
        {"offset": 480000, "value": 100000}
      ]
    }
  }
}
```

- Offset local au clip : ticks entiers (240 000/s), de 0 à durée incluse.
- Valeurs absolues en millièmes de l'unité canonique : 100000 = 100 %,
  -12000 = -12 dB. Pas de fragments FFmpeg ni de code.
- Paramètres initiaux : opacité, échelle, X, Y pour vidéo/image ;
  volume et gain dB pour audio. Rotation, panorama, EQ, crop non supportés.
- Interpolation linéaire ou maintien (hold) par enveloppe.
  Avant le premier point et après le dernier, maintien de la valeur.
  Une enveloppe remplace la valeur statique du paramètre, et ne la modifie pas.
  Les fondus restent des multiplicateurs distincts à l'étape de rendu.
- Maximum 64 points par enveloppe, 512 par document, limite JSON 80 000
  inchangée. Aucun ordre implicite : points strictement croissants.
- Interpolation exacte par Fraction, conversion aux unités du moteur à définir
  lors de l'intégration. L'interface pourra quantifier les points sur la grille
  d'images sans contraindre le contrat général au seul 30 i/s.

## Édition et historique

replace_envelope est une commande pure : snapshot entrant immuable, ajout,
remplacement ou suppression d'enveloppe avec validation atomique, refus de
piste verrouillée/projet archivé. Le commit et l'historique seront raccordés
au modèle natif au lot 07C. Les mouvements conservent les offsets locaux ;
les copies doivent être profondes. slice_envelopes et reframe_clip_automation
calculent les portions restantes de trim/split/overwrite ; points de bord
évalués puis arrondis au millième, points intérieurs conservés, extension
avec maintien aux bords. Une découpe peut donc entraîner une erreur
d'arrondi jusqu'à 0,0005 unité sur une nouvelle frontière. Refus explicite
si le budget de points est dépassé. La fonction de reframe concerne les
médias à temps source (vidéo/audio), pas les images fixes ; pour celles-ci,
le futur appelant utilisera directement slice_envelopes avec le delta local.

## Qualification et suite

Tests purs pour validation, refus v3 en production, interpolation, limites,
compatibilité, verrouillage, copie et découpe. Ils ne prouvent aucun rendu
audiovisuel. Étapes suivantes : 07C éditeur de courbes dans les clips avec
brouillons locaux et undo, 07D MLT et PCM évaluant les mêmes enveloppes,
07E crayon/interpolations, 07F export FFmpeg et génération structurée IA,
puis activation explicite de v3 après tests de parité. Ne jamais ignorer une
automation inconnue dans une publication.


## Lot 07C — Édition graphique des enveloppes (mode isolé)

Lancement : `python -I outils/parcours/studio_native_timeline.py --automation-edit`.
Smoke graphique : même commande avec `--smoke`. Le lanceur audiovisuel
studio_native_editor.py reste v2, refuse v3 et ne présente pas le bouton
Automation. Aucun rendu statique trompeur pendant l'édition de v3.

Touche A ou bouton Automation : pistes agrandies, sélection de paramètre
vidéo et audio dans la barre (commune aux clips de chaque famille), ligne
orange statique en l'absence de points. Double-clic dans un clip : créer
un point ou remplacer celui du même instant ; glisser un point : temps et
valeur, sans dépasser les voisins ; clic droit sur un point : supprimer,
dernier point supprimé = retour à la valeur statique. Escape annule le
geste. Temps quantifié à l'image, valeur en millièmes. Brouillon QML local,
une commande par relâchement, révision attendue, Undo/Redo. Pas de mutation
pendant le drag. En mode Automation, les corps/poignées de montage et
la saisie verticale de la tête sont neutralisés pour éviter les conflits ;
la règle temporelle reste utilisable. Delete global désactivé dans ce
mode. Repassez en mode montage avec A pour trim/déplacement.
Interpolation linéaire par défaut ; hold déjà représenté si présent dans
le modèle, choix d'interpolation et crayon à venir.

Timeline opt-in valide le candidat v3, promotion à la première courbe,
préserve v3 aux commandes suivantes, copie profonde et reframe aux
trim/split/overwrite, copie de propriétés avec enveloppes adaptées à la
durée. Les modèles v2 et le backend restent inchangés. Quatre nouveaux
tests de modèle et smoke QtTest de création/drag/undo/redo. Aucun test
natif réalisé dans l'environnement de développement distant. Le rendu
MLT/PCM et export FFmpeg sont toujours à faire (07D/07F).

Le mode dédié ouvre directement l'affichage Automation ; A permet de revenir à l'édition de montage puis aux courbes. Les sélecteurs de paramètres sont communs par famille de pistes pour ce premier lot.


## Lot 07D — Prévisualisation intégrée

Le lanceur normal studio_native_editor.py ouvre le moniteur et le mode A
dans la même fenêtre. Le mode isolé 07C reste disponible. Graph accepte
uniquement les fixtures validées v1/v2 ou candidat v3. Les paramètres
visuels sont évalués à chaque image par le contrat des enveloppes,
puis multipliés par les fondus pour l'opacité. Les rects MLT sont mis
à jour sur le worker, cache toujours identifié par révision/image.
Le volume et le gain dB sont évalués au sample PCM 48 kHz et multipliés
par les fondus, avant le mix MLT ; rejet explicite de l'écrêtage.
Le mix est recalculé après chaque commit, pas pendant le drag.

Lors du déplacement d'un point vidéo, si le clip est visible et actif à
la tête de lecture et que l'image exacte est prête, réutilisation de
l'aperçu temporaire avec une requête en vol et cible coalescée. Annulation
et relâchement restaurent l'image de référence avant le rebuild normal.
Sinon l'image est actualisée après validation. Pas d'écoute audio pendant
le drag. L'inspecteur affiche les valeurs statiques, priorité des courbes ;
manipulation directe du cadre neutralisée pour les clips automatisés
jusqu'à une politique d'édition des points depuis le moniteur.
Le mode A n'enlève pas le moniteur. Aucune activation v3 en production.

--check compare des composites d'opacité animée, les tonalités automatisées
volume/gain, seeks inverses, géométrie centrée, restauration après aperçu
temporaire. Tests purs d'évaluation et PCM. La cadence, les gestes live
et la synchronisation physique restent à qualifier sous Windows.

Smoke audiovisuel étendu : coexistence moniteur/courbe, commit v3, image exacte de la nouvelle révision, aperçu temporaire sans mutation, annulation et restauration. Le test utilise les slots pour la partie audiovisuelle ; les gestes réels restent à qualifier.


## Lot 07E.1 — Crayon et interpolation par enveloppe

Dans le mode A, bouton Crayon ou B : dessin libre à la souris sur la courbe
sélectionnée. Grille adaptative au nombre d'images du clip (au plus 33
positions, extrémités incluses) ; les positions traversées sont interpolées
entre événements souris, y compris si le geste revient en arrière. Les
points hors de la zone parcourue sont conservés, avec des ancres à une image
avant/après pour limiter l'incidence du raccord (arrondi au millième).
Un seul commit au relâchement, Escape annule ; au-delà des 64 points
existants par enveloppe, le geste est refusé sans mutation. L'aperçu
vidéo temporaire de 07D est réutilisé, audio recalculé au commit.
Clic droit sur le clip en mode Automation : menu sombre Linéaire / Par
paliers, suppression du point visé ou effacement de l'enveloppe. Le choix
s'applique à l'enveloppe entière, avec une seule révision. Le clic droit
ne supprime plus immédiatement un point. Courbes Bézier et interpolation
par segment restent à définir (07E.2), notamment la conservation après
split/trim et la parité d'export. Le modèle v3 et le moteur 07D restent
inchangés. Tests JS purs sur la grille, le dessin aller-retour et les
raccords, smoke QtTest du crayon en mode isolé. Test natif Windows requis.

Le smoke isolé exerce également le clic droit et la sélection de Par paliers, puis vérifie la révision unique et Undo. L'interface et ce smoke restent à exécuter sous Windows.


## Lot 07E.2 — Bézier cubiques

Interpolation supplémentaire du candidat v3 : chaque point Bézier porte
in_value et out_value, entiers en millièmes dans les mêmes bornes que value.
Les abscisses des contrôles sont fixées à 1/3 et 2/3 de chaque segment.
Le temps est donc le paramètre de la cubique. Les contrôles libres en temps
et les interpolations mixtes par segment restent à faire. La conversion
depuis linéaire/paliers initialise les contrôles à la valeur de leur point
(courbe en S) ; revenir à linéaire/paliers retire les contrôles.

Clic droit sur une enveloppe ayant au moins deux points : Bézier. Les
poignées turquoise apparaissent ; glisser verticalement modifie la valeur
du contrôle, avec aperçu vidéo temporaire et commit unique. Déplacer un
point entraîne ses contrôles en valeur, dans les bornes. Le crayon est
refusé sur les enveloppes Bézier (repasser en linéaire ou paliers).
Le rendu vidéo évalue la cubique exacte, le PCM la même formule en float.
Trim/split/overwrite utilisent la restriction de chaque cubique par
valeurs/dérivées aux frontières (équivalente à De Casteljau). Arrondi des
valeurs et contrôles au millième, extension constante, limite 64 points
inchangée. Tests de validation, subdivision, PCM et conversion JS.
Export v3 toujours bloqué en production. Recette Windows nécessaire.

--check vérifie aussi la courbe en S (alpha = t²(3−2t)) sur le composite MLT et le signal PCM, y compris les seeks inverses. Le smoke isolé ajoute le menu Bézier, le déplacement vertical de la première poignée, l'absence de mutation pendant le geste et les deux Undo. Les tests natifs restent à exécuter sur Windows.


## Lot 07E.3 — Interpolation indépendante par segment

Le candidat v3 accepte aussi interpolation=mixed. Chaque point porte
in_value/out_value et segment (linear/hold/bezier), qui décrit l'intervalle
jusqu'au point suivant ; le dernier segment est ignoré. Les formes uniformes
existantes restent valides, sans migration automatique. Clic droit entre
deux points : choix du segment à cette abscisse, trois modes, ou choix pour
toute l'enveloppe. La première modification locale convertit en mixed ;
les autres segments et leurs contrôles sont conservés. Une conversion
locale vers Bézier initialise les deux contrôles à leurs extrémités.
Poignées visibles uniquement sur les segments Bézier. Ajout d'un point :
hérite du mode du segment traversé, avec nouvelles poignées à sa valeur
(la forme peut changer). Suppression d'un point : le segment précédent
conserve son mode ; les autres restent inchangés.

Évaluation partagée par image et sample, subdivision des Bézier, maintien
des modes lors des trims/splits et extensions constantes. Les discontinuités
hold sont conservées aux points. Les nouveaux contrôles restent arrondis
au millième. Crayon non disponible en mode mixed, sauf conversion explicite
en mode uniforme linéaire/paliers. Les poignées restent verticales.
Tests Python et JS pour évaluation, subdivision, validation, PCM et
conversion locale. Pas d'activation de v3 pour l'export.

--check inclut également une enveloppe mixte (rampe, maintien, Bézier et segment constant), comparée à une référence indépendante pour le composite et le PCM, y compris les seeks inverses. Le smoke isolé vérifie la conversion locale du deuxième segment par clic droit et Undo. Les tests graphiques et audiovisuels nécessitent Windows/MLT.


### Lot 07E.3.1 — Menu de segment compact

Retour capture Windows : une grande zone vide apparaissait au-dessus des commandes globales lorsqu'un clic droit visait une portion constante après le dernier point ou avant le premier. Les entrées masquées conservaient de la place dans le menu. Remplacement par un Instantiator (insertion/retrait réel des trois commandes de segment, selon la documentation Qt Quick Controls), en-tête explicite invitant à cliquer entre deux points quand aucun segment n'est visé. Menu élargi à 320 px. Aucun changement de modèle, d'interpolation ou de rendu. Smoke isolé étendu : menu à sept éléments hors segment et dix sur segment, ouvertures successives sans mutation. Vérification graphique Windows requise.


## Lot 07E.4 — Poignées Bézier libres en temps et valeur

Chaque point Bézier/mixed peut porter in_time et/ou out_time, entiers
entre 0 et 3 000 000 000, représentant la distance relative à son extrémité
du segment. Absence = 1/3, exactement compatible avec les anciennes
courbes. Les deux distances d'un segment ne peuvent dépasser 100 % au
total : abscisses ordonnées, pas de retour dans le temps. Le déplacement
horizontal des poignées ne quantifie pas le temps à l'image ; les points
principaux restent sur la grille. Maj conserve le temps de la poignée.
Le déplacement d'un point conserve ses distances relatives. Les opérations
d'insertion/suppression bornent les poignées nouvellement voisines en cas
de conflit. La conversion locale vers Bézier réinitialise ses contrôles.

Le rendu inverse numériquement l'abscisse cubique par Newton borné et
bissection de secours ; la même fonction est utilisée en vidéo et PCM.
Les anciennes courbes conservent leur chemin d'évaluation exact. Les
découpes recalculent les ordonnées et les distances temporelles par les
dérivées de la sous-cubique. Arrondis des valeurs au millième et du temps
relatif à 1/3 000 000 000 ; conservation approchée, pas de garantie
d'identité bit à bit. Tests de validation, inversion, restriction,
échantillonnage et commandes JS. Le coût des courbes libres en PCM et
la fluidité native restent à mesurer sous Windows. Export v3 toujours
bloqué en production.

Le --check ajoute une courbe libre dont l'abscisse vaut t², avec référence analytique indépendante, mesures MLT/PCM, seeks inverses et free_bezier_rebuild_ms (construction du graphe et mix PCM, pas une mesure de FPS). Le smoke isolé vérifie désormais un geste diagonal sur la poignée, point principal intact et Undo. Les tests natifs ne sont pas exécutés à distance.


## Lot 07F.1 — Export FFmpeg de qualification isolé

Lanceur : `python -I outils/parcours/studio_automation_export.py --check`.
Option `--output automation-test.mp4` pour conserver le MP4 vérifié, sans
écraser un fichier existant. FFmpeg/FFprobe requis ; pas de Qt ni MLT.
Ce lanceur génère exclusivement les quatre fixtures habituelles et travaille
dans un répertoire temporaire, sans DB, API, job E1, publication ou projet
utilisateur. La production continue de refuser v3.

Les valeurs canoniques sont évaluées à l'image (30 i/s) ou à l'échantillon
(48 kHz). FFmpeg reçoit des tables numériques bornées, des masques alpha
2x2 8 bits par image et des coefficients PCM float32 stéréo. Les expressions
de scale/overlay sont des arbres équilibrés d'entiers ; aucun code fourni
par l'utilisateur. FFmpeg réalise l'alpha, la rotation statique, l'échelle
dynamique, le placement, le mix par amultiply et l'encodage H264/AAC.
Fondus multiplicatifs ; piste cachée vidéo / piste audio muette respectées.
Graphe en fichier privé (évite les limites de ligne de commande Windows).
Limitations : 960x540, 30 i/s, 12 s max, 24 clips, sources synthétiques
16:9 et WAV, pas de texte ni audio embarqué. Alpha quantifié à 8 bits,
arrondis et sous-échantillonnage chroma ; pas d'identité bit à bit avec MLT.
Le limiteur audio suit la convention de l'export E1, contrairement au rejet
d'écrêtage du POC MLT ; parité pour signaux sans saturation uniquement.

Le montage de test automatise opacité/échelle/X/Y/volume/gain avec Bézier
libres, rampes et fondus. Le check décode le MP4, contrôle les métadonnées,
compare couleurs à l'image de fond et à la référence analytique, vérifie
les bords animés et les tonalités PCM décodées. Mesure de compilation et
encodage, hors génération des sources et vérification. CI pure + FFmpeg.
Le prochain sous-lot doit qualifier les cas mixtes, rotations, coupes,
saturation et durées plus longues, intégrer au pipeline E1 sous contrôle
de droits et révisions avant toute activation v3. Les agents suivront
avec commandes structurées validées.

Essai de faisabilité indépendant sous Linux FFmpeg 7.1.5 : même famille de filtres, même fixture 6 s et enveloppes analytiques. Sept images contrôlées, erreur RGB maximale 8/255, tonalité 880 Hz dans la tolérance 0,014, 288 768 échantillons par canal après décodage AAC, MP4 1 193 247 octets. Ce n'est pas l'exécution du lanceur commité ni une comparaison pixel à pixel avec MLT. La CI et Windows doivent qualifier ce dernier.


## Lot 07F.2 — Recette de parité MLT / FFmpeg

CI du lot 07F.1 : tests Python et JS réussis, job Windows frontend réussi ;
le check FFmpeg a échoué avant tout rendu (FFmpeg absent sur le runner).
Installation explicite FFmpeg/FFprobe dans la CI Linux, sans masquer les
échecs. Correction des frontières d'overlay : comparaison des indices
d'image entiers, pas de secondes décimales arrondies.

Lanceur : `python -I outils/parcours/studio_automation_parity.py`.
Option `--ffmpeg-only` pour la CI sans MLT ; le rapport indique
mlt_compared=false, ce n'est pas une qualification de parité.
Trois scénarios : six paramètres et fondus (6 s), interpolation mixte sur
mire animée tournée à 90/270/180 degrés, split hors seconde entière,
déplacement, trim, copie et gaps (331 images, 11,033 s), puis même montage
avec piste vidéo cachée et piste audio muette. Sources synthétiques et
répertoires isolés. Vérification des métadonnées et assertions indépendantes
sur le montage initial, silence, gaps et pistes désactivées. Sur Windows,
comparaison directe des images MLT et du MP4 décodé aux frontières et
points d'automation (+ grille de 15 images), avec seeks inverses.
Mesures RGB sur grille de 4 pixels, MAE globale <=12/255, MAE de chacune
des 48 tuiles <=55/255, fraction de pixels avec erreur canal >48 <=10 %,
amplitudes 440 et 880 Hz à chaque image <=0,014 d'écart. Seuils proposés
avant mesure, à qualifier ; un échec ne doit pas être ignoré. Ces mesures
ne prouvent pas la parité intégrale ni la synchronisation physique.
Temps de rendu hors génération/validation. Saturation, médias réels,
durées supérieures à 12 s, intégration E1 et publication restent à traiter.

La recette FFmpeg seule contrôle aussi la présence des deux fragments vidéo animés déplacés/copiés sur fond noir, par échantillons intérieurs au rectangle attendu. La CI n'installe pas MLT ; le test comparatif doit être lancé dans UCRT64.


### Qualification Windows du lot 07F.2

Recette transmise par l'utilisateur (UCRT64, commit bbf81f2) : les trois
scénarios ont retourné status=ok et mlt_compared=true. CI GitHub Actions
48346006895 terminée avec succès (incluant recette FFmpeg seule).

| Scénario | Images comparées | Rendu (ms) | MAE RGB max | MAE tuile max | Pixels fortement différents max | Écart tonalité max |
|---|---:|---:|---:|---:|---:|---:|
| six_parameters | 18 | 1779,09 | 2,7197 | 11,5343 | 0,735 % | 0,00036 |
| mixed_rotated_split | 45 | 1320,03 | 4,8044 | 21,6536 | 3,386 % | 0,00036 |
| hidden_muted | 45 | 837,18 | 0,3333 | 0,3333 | 0 % | 0,00036 |

108 positions échantillonnées au total ; tous les seuils prédéfinis sont
respectés sans modification. Lot 07F.2 qualifié pour ces fixtures, pas
pour l'ensemble des médias ou des montages. Pas de preuve de synchronisation
physique, de parité pixel à pixel, de comportement en saturation ni de
passage à l'échelle. Prochaine étape 07F.3 : export local du snapshot
courant depuis l'interface native, hors thread GUI, destination choisie,
progression/annulation et contrôle de résultat avant remise du fichier.
Le format v3 reste interdit dans l'API et la publication de production.


## Lot 07F.3 — Export MP4 local depuis le Studio

Bouton Exporter MP4 dans l'en-tête (lanceur audiovisuel habituel), dialogue de destination locale, progression FFmpeg, annulation et résultat dans l'en-tête. Profil fixe 960×540/30 i/s H264/AAC ; durée du dernier clip (au plus 12 s), limite de 24 clips. Snapshot profond de la révision au lancement. Le montage peut évoluer ensuite sans modifier ce snapshot. Worker distinct du moteur MLT ; seules les quatre sources synthétiques immuables sont copiées dans un dossier privé. Compilation avec points d'annulation, FFmpeg surveillé par communicate avec délai et terminate/kill si nécessaire, vérification FFprobe des flux/durée/nombre d'images et décodage complet avec -xerror. Remise du MP4 vérifié via fichier temporaire sur volume cible et opération exclusive (rename Windows, link POSIX) ; refus d'écraser, même si la destination apparaît pendant le rendu. Annulation avant remise : pas de MP4 final. Après remise : succès, pas de suppression. Fermeture du Studio : annulation puis attente du worker avant destruction des sources. La progression d'encodage utilise le nombre d'images FFmpeg, les autres phases ont des jalons, pas une estimation du temps restant. Aucune ouverture automatique, aucune publication E1, aucun accès aux projets réels. Tests purs de snapshot, annulation, processus, destination et remise. Interface native et export utilisateur à qualifier sous Windows.

La CI exécute aussi un export réel du worker avec la fixture analytique 07F.1 (snapshot modifié côté appelant après création), puis vérifie le MP4 et l'annulation après remise. Le smoke natif lance un export v3 pendant Undo, contrôle le résultat et annule un second export avant remise. Il ne teste pas le dialogue système de choix du fichier : recette manuelle Windows nécessaire.


### Lot 07F.3.1 — Manipulation directe des clips automatisés

Levée du blocage global des clips automatisés dans le moniteur. Le cadre utilise les valeurs effectives à la tête de lecture (distinctes des valeurs statiques de l'inspecteur). Déplacer ne touche que X/Y ; redimensionner ne touche que scale. Un axe non automatisé change sa valeur statique ; un axe déjà automatisé reçoit un point à l'instant local de lecture, ou actualise le point existant. Les autres courbes, l'opacité effective, les fondus et la rotation sont conservés. Les valeurs manipulées sont quantifiées au pourcentage entier comme précédemment ; les axes non manipulés restent à leur précision d'origine. Insertion et poignées suivent la politique de l'éditeur de courbes : les portions voisines du paramètre modifié peuvent changer, sans réécriture des autres courbes. Les nouvelles poignées sont bornées pour ne pas croiser celles des voisins. Une seule révision atomique par geste, rejet si révision/tête/sélection obsolète ou budget de points dépassé. La prévisualisation temporaire MLT reste coalescée. L'inspecteur numérique reste statique et les commandes de rendu/production sont inchangées. Tests purs de conservation, insertion/mise à jour, redimensionnement et rejet atomique ; vérification native requise.

Smoke audiovisuel étendu : déplacement souris du clip avec opacité automatisée, aperçu pendant le geste, opacité intacte et Undo ; ajout d'une courbe X, lecture de la valeur effective, création d'un point par les slots du moniteur, image de la révision et double Undo. Les gestes natifs et les performances restent à vérifier sous Windows. CI du lot 07F.3 terminée avec succès.


## Lot 07G.1 — Propositions structurées d'automation par les agents

Socle pur dans automation_proposals.py, aucun fournisseur réel appelé.
Comme pour les propositions H1/H2 existantes, l'hôte choisit les clips ;
le fournisseur ne peut agir que sur cette sélection. Contexte limité à
huit clips actifs compatibles et non verrouillés : IDs de clips, durée,
paramètres autorisés, valeurs statiques et courbes de ces paramètres,
grille et unités. Pas de nom de projet, chemins, fichiers, identifiants
média, texte libre ou accès DB. Les droits d'accès futurs seront contrôlés
en amont par l'hôte/serveur ; la sélection seule n'est pas une autorisation.

Plan JSON fermé schema=1, operations (1 à 12), chaque opération contient
uniquement op, clip_id, parameter, curve. set_envelope ajoute une courbe,
replace_envelope remplace explicitement une courbe existante ; suppression,
déplacement, commandes de rendu et publication sont interdits. Une
opération par paramètre et clip, limites canoniques v3 et grille du
prototype, refus de plan sans changement. Revue avant/après calculée
localement, pas une justification fournie par le modèle. Proposition
immuable : révision, empreinte du document, sélection, grille, plan et
candidat sérialisés. Acceptation explicite par l'hôte (jamais un champ
fournisseur), revalidation complète et comparaison, refus de révision
obsolète même après Undo. Timeline : préparation sans mutation, acceptation
en un commit, undo/redo existants. Pas de stockage de proposition en
production, pas de changement de l'API ni du rendu.

Fournisseur simulé déterministe : zoom de +10 points ou réduction de
volume de 30 points dans les bornes, sans remplacer de courbe existante.
Ne prétend pas interpréter une demande en langage naturel. Tests CI pour
contexte minimal, validation hostile, revue, snapshot, CAS local, droits
de piste, remplacement explicite et historique. Étape suivante 07G.2 :
interface locale de revue et acceptation/rejet avec ce simulateur, puis
adaptateur fournisseur réel via le circuit Creative après intégration
au backend et qualification v3. Aucun bouton IA dans ce sous-lot.


## Lot 07G.2 — Revue locale des propositions

Bouton « Proposer IA (démo) » dans l'en-tête du Studio, actif si des
clips sont sélectionnés (Ctrl+clic pour sélection multiple). Le dialogue
modal annonce explicitement la simulation sans agent réel ni réseau.
La revue affiche le nom local du clip, sa piste, le paramètre, les valeurs
avant/après, deux points et les courbes comparées à la même échelle.
Le générateur actuel ne propose que des rampes linéaires nouvelles :
échelle +10 points ou volume -30 points. Les courbes existantes sont
conservées, les clips ignorés comptés. Cas sans proposition ou sélection
invalide : message explicite, bouton Appliquer désactivé.
La projection d'affichage est séparée du candidat immuable.

Préparation : pause du moniteur, aucune mutation du montage.
Refuser, fermer ou Escape consomme la proposition sans modification.
Appliquer : revalidation par le contrat 07G.1, unique commit, chargement
MLT par le circuit existant et ouverture du mode Automation (Échelle et
Volume). Les autres courbes sont conservées. Undo/Redo en une étape.
Changement de révision/sélection : invalidation ; pas de réutilisation
d'une proposition acceptée/refusée. Les raccourcis de montage sont
désactivés pendant le dialogue. Tests purs du cycle de vie, des cas vides,
obsolètes et de l'isolation de la projection. Le mode isolé 07C utilise
également ce dialogue. Pas de rendu avant acceptation : aperçu graphique
des courbes seulement. Aucun fournisseur réel, appel réseau, stockage
de proposition en production ou activation v3 dans l'API.

Smoke graphique isolé : clics réels sur le bouton de proposition, refus puis acceptation de deux clips et Undo. Smoke intégré : application par les slots, rendu de la révision résultante, Undo et restauration du moniteur. Ces tests Qt/MLT sont à exécuter sous Windows ; la CI Linux exécute les tests purs.


## Lot 07G.3 — Passerelle texte vers les tâches IA bornées

Le circuit Creative multimédia actuel reste simulation-only ; les tâches
texte du moteur Command HQ disposent d'un parcours propriétaire séparé
(selected_text_preview, confirmation exacte et plafond, BudgetGuard/R05,
un seul appel sans outils). On ne crée pas de deuxième client réseau
dans Qt, ni d'accès aux secrets, à SQLite ou aux identifiants fournisseur.

Bouton « Instruction IA » : saisie d'une consigne (1000 caractères), création
d'une demande locale à partir des clips sélectionnés (contexte minimal 07G.1),
copie explicite dans le presse-papiers. Le propriétaire peut porter ce
texte dans une tâche texte bornée existante, uniquement si ce mode a été
activé et avec sa confirmation financière habituelle. Retour manuel :
coller l'objet JSON brut de la réponse, puis Vérifier. Pas d'envoi automatique,
pas de prétention à une connexion directe ni d'authentification de l'origine
de la réponse importée. Aucun appel ni dépense déclenché par le Studio.
La demande utilise un ID aléatoire local ; révision, empreinte du document,
sélection et grille sont vérifiées avant préparation. Une réponse n'est
jamais une approbation. JSON strict, champs exacts, doublons/NaN rejetés,
limites 20 000 caractères demande (maxlength du formulaire de tâche texte)/48 000 réponse, pas de réparation
automatique des réponses tronquées ou invalides. Une réponse vide d'opérations
ne modifie rien. Demande invalidée si sélection/montage change ou dialogue fermé.
La copie peut contenir des valeurs et identifiants de clips, à vérifier avant
transmission externe. Aucun nom de média, chemin ou contenu du fichier.

La revue 07G.2 est généralisée : courbes réelles avant/après, linéaire,
paliers, Bézier libres et mixte, plusieurs points, signalement du remplacement
explicite d'une courbe existante. Toute réponse importée passe par la
validation 07G.1, puis acceptation humaine atomique distincte. Le bouton
simulé antérieur reste indépendant. Tests de construction, réponse hostile,
obsolescence, reprise après réponse invalide, revue d'un remplacement Bézier
et Undo. Le raccordement automatique au serveur (authentification, requête
exacte, autorisation financière, tâche/receipt, résultat révisionné) reste
un lot d'intégration après ouverture contrôlée du transport natif. Aucun
changement de production, de budget ou de configuration.

Smoke isolé Qt enrichi : ouvrir Instruction IA, préparer une demande, vérifier le refus d'une réponse non JSON, injecter une réponse de fixture Bézier libre, ouvrir la revue, accepter puis Undo. Aucun appel réseau nécessaire. La recette manuelle du parcours propriétaire complet est distincte et ne doit être effectuée qu'avec une configuration fournisseur et un plafond explicitement autorisés ; mode texte sélectionné exclusif, pas d'activation automatique dans le Studio.


## Lot 07G.4.1 — Périmètre durable avant le transport natif

Recette Windows 07G.3 : captures utilisateur montrant la revue d'une courbe
Bézier à deux points, puis son application (révision 0 → 1). Le contrôle
visuel du zoom, les raccourcis Undo/Redo et la provenance fournisseur
ne sont pas démontrés par ces deux captures. CI 48362496808 réussie.

Avant d'ajouter la création automatique depuis Qt, correction du socle
individuel : une tâche enregistrée par /api/tasks pouvait encore être
pending sans réservation R05 lorsque le propriétaire réactivait le moteur
général. La migration additive SQLite v7 ajoute selected_text_only (0/1,
immuable), fixé atomiquement à 1 par cette route. Les anciennes créations
identifiables par l'événement propriétaire exact sont reprises ; aucune
déduction à partir du titre ou du prompt. Les anciennes lignes sans preuve
de création ne sont pas reclassées. Aucun changement de contenu ni de coût.

Le planificateur, l'acquisition SQL ordinaire, le runner général, les
prérequis et la relance historique refusent désormais ces tâches. Leur
acquisition individuelle exige la confirmation existante ; les contrôles
BudgetGuard/R05, le mode exclusif et la revalidation après claim restent
en place. Les tâches générales historiques conservent leur comportement.
Tests de changement de mode, refus de mutation de périmètre, refus de
relance, exécution autorisée avec fournisseur fictif, non-rejeu et
migration. CI dédiée étendue aux tests du mode sélectionné.

Ce sous-lot ne crée ni transport réseau dans le Studio, ni bouton nouveau,
ni appel réel. Avant le prochain sous-lot : qualifier la CI, puis adapter
le transport local authentifié sans secret fournisseur dans Qt, avec
aperçu exact du coût, confirmation distincte et résultat révisionné.
Le mode individuel reste exclusif ; pas d'activation v3 en production.


## Lot 07G.4.2 — Connexion locale authentifiée (lecture seule)

CI du lot 07G.4.1 : 48424337422 réussie. Le Studio réutilise le bootstrap
propriétaire existant (120 secondes, usage unique), sans lire la clé
maîtresse, la configuration, les secrets fournisseur ou SQLite. Dans le
dialogue Instruction IA, ouvrir Connexion serveur. Démarrer le serveur
individuel (runtime.selected_text_enabled=true, python -m ai_studio
serveur), puis dans un autre terminal du projet demander un nouveau lien
avec python -m ai_studio lien. Coller uniquement l'URL dans le champ
masqué et Connecter. Ne pas ouvrir ce lien dans le navigateur, ni le
partager. La connexion remplace la session navigateur précédente ; un
nouveau lien consommé dans le navigateur révoquera à son tour celle du
Studio. Seule l'URL canonique http://127.0.0.1:PORT/?cle=... est acceptée.

Client HTTP direct, sans proxy ni redirection suivie ; seuls l'échange
303 attendu et GET /api/selected-text/transport sont utilisés. Cookie
propriétaire par port validé et conservé en mémoire, jamais écrit en
configuration ou affiché. Découverte authentifiée, mode individuel
obligatoire, réponse fermée limitée au schéma et aux IDs/titres d'agents.
Pas d'accès DB dans cette route. Aucun prompt, création de tâche, appel
fournisseur, réservation, publication ou modification du montage.
Connexion et vérification sur un worker séparé de Qt ; pas de reconnexion
automatique. L'état affiché correspond à la dernière vérification, pas
à une surveillance permanente. Oublier la session efface la référence
locale, sans révocation serveur ; arrêt du serveur ou rotation révoquent
la session. La passerelle manuelle 07G.3 reste utilisable.

Tests sur le vrai serveur loopback et profil temporaire : mode fermé,
authentification, usage unique, rotation, liste minimale, refus des
liens hors contrat et des redirections, absence de tâche/dépense.
CI Linux sans Qt ; recette graphique Windows à effectuer. Le sous-lot
suivant ajoute la création de tâche et la revue de consentement distincte,
puis récupération de la réponse. Aucune activation du format v3 en
production ni coexistence nouvelle avec le moteur autonome.


## Lot 07G.4.3 — Création de tâche et confirmation financière

Connexion 07G.4.2 : CI 48429515449 réussie ; utilisateur connecté sous
Windows. Le test graphique de connexion est confirmé par l'utilisateur.

Dans Instruction IA, préparer la demande puis ouvrir « Tâche IA ·
estimation et autorisation » après connexion. Choix explicite d'un
agent (Vidéo proposé par défaut), affichage de la consigne exacte
et du titre portant l'identifiant local. Enregistrer la tâche utilise
POST /api/tasks ; création locale marquée selected_text_only=1, sans
appel fournisseur ni réservation. Projection du serveur : ID, état,
fournisseur/modèle déclarés, estimation et plafond de tâche, présence
de clé. Aucune clé ni digest affiché. Autorisation : plafond USD
(1 micro à 1000 USD, 6 décimales), case explicite, puis bouton payant.
Le serveur existant /execute-text valide le digest exact et BudgetGuard
R05 ; pas d'autre fournisseur, calcul de coût ni écriture DB dans Qt.
L'estimation n'est pas une garantie de facture.

Les réponses HTTP sont bornées et les tâches recontrôlées contre
l'ID, le titre, l'agent, le prompt et le périmètre individuel. Les appels
se font sur worker hors Qt ; aucun rejeu automatique. Une tentative de
création/exécution est consommée dans la fenêtre même si le transport
échoue. Actualiser est une lecture seule ; en cas d'incertitude, consulter
la tâche (titre unique) et les dépenses avant nouvelle décision. La
fermeture de l'application attend la fin du worker (délai HTTP de 180 s
pour exécution) ; aucune annulation ni remboursement promis. Une demande
obsolète ne peut pas récupérer la réponse. Seuls les résultats done /
answered bornés peuvent être copiés vers le champ JSON existant, puis
revus et appliqués selon 07G.3. L'import automatique reste 07G.4.4.
La tâche reste enregistrée sur le serveur si le dialogue est abandonné ;
la demande locale n'est pas persistée. Session en mémoire seulement.

Tests sur serveur loopback avec fournisseur scripté : création gratuite,
aperçu, consentement, non-rejeu, refus sur modification de consigne et
plafond insuffisant. Tests d'unités monétaires et transport incertain.
CI et vérification graphique Windows requises. Mode individuel toujours
exclusif ; aucun changement du schéma v3 de production.


## Lot 07G.4.4 — Revue directe du résultat et extrémités Bézier

CI 07G.4.3 (48530905505) réussie. Recette Windows : tâche #102
créée et exécutée, réponse copiée depuis la tâche, refus initial du
validateur (in_value du premier point et out_value du dernier absents),
puis JSON complété manuellement accepté par l'utilisateur.

Le bouton « Vérifier le résultat » transmet directement le résultat
done/answered borné de la tâche liée à la demande actuelle à la même
validation révisionnée que l'import manuel. Aucun nouveau transport
ni appel fournisseur. Les résultats obsolètes, partiels ou non vérifiés
ne sont pas admissibles. La revue identifie la source serveur locale,
sans certifier la provenance du fournisseur ou la qualité du contenu.
Le montage reste inchangé tant que le propriétaire n'accepte pas.
Copier JSON et import manuel restent disponibles en secours.

Le contrat de prompt donne un exemple complet Bézier. Lors de l'import,
seuls in_value du premier point et out_value du dernier, si absents,
peuvent être complétés avec value. Ces ordonnées ne participent à aucun
segment. La revue indique le nombre de compléments. Aucune valeur
présente, poignée active, interpolation, durée ni sélection n'est
corrigée. Le validateur normal reste intégralement obligatoire.
Un champ actif absent reçoit un diagnostic avec opération et point.
Tests de non-régression : refus de poignées actives absentes, valeurs
invalides, champs supplémentaires, mauvaise demande, égalité de la
courbe évaluée, absence de mutation avant acceptation et undo/redo.
Titre du Studio mis à jour ; aperçu JSON de la consigne indenté sans
changer le prompt transmis ni son empreinte.

CI et recette graphique du bouton direct restent à qualifier. Aucune
activation du format v3 en production, aucun changement budgétaire,
aucune dépendance supplémentaire.
