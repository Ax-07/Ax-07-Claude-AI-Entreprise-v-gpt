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
