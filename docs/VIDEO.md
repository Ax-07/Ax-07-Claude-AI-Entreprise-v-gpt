# Studio vidéo — mise en route et fonctionnement

Mis à jour le 08/12/2026. Le menu « Studio vidéo » du tableau de bord ouvre une seule page, en trois parties : **Montage** (tes projets, la médiathèque, les modèles), **Agent Vidéo** (les Shorts produits par l'agent, leurs images, les chaînes et les réglages des voix) et **Génération** (Creative, en simulation). Première chaîne : `promo-fr` (promotion de l'entreprise, Shorts verticaux en français).

## Ce que fait l'agent Vidéo

1. **Choix du sujet.** L'agent `video` lit la fiche de la chaîne (`channel_brief`). Elle contient la ligne éditoriale
   et la liste des vidéos déjà faites. Il choisit un sujet nouveau et vérifie les faits sur le web, en gardant les
   sources.
2. **Storyboard.** Il écrit un fichier `videos/<sujet>/storyboard.json`, qui contient le titre, la description, les
   sources et les scènes. Chaque scène a un type (`title`, `points`, `stat`, `text`, `cta`), un texte à l'écran et sa
   voix off.
3. **Vérification avant toute dépense** (`render_video`). Le code contrôle :
   - les longueurs : 140 mots de voix off au maximum pour un Short, des textes courts à l'écran ;
   - les sources : un chiffre sans source est refusé ;
   - la ressemblance avec les vidéos déjà faites. Sont refusés un sujet presque identique, une voix off trop proche
     ou une même structure de scènes trois fois de suite, car YouTube démonétise les contenus produits en série.
4. **Voix off.** Elle est produite par ElevenLabs, le fournisseur par défaut, ou par OpenAI (`gpt-4o-mini-tts`) si tu
   le choisis pour la chaîne (voir « Voix off » plus bas). Le coût est réservé avant l'appel, avec les mêmes plafonds que le reste. Un texte déjà lu n'est jamais payé deux
   fois (cache).
5. **Montage par ffmpeg, sans coût d'IA** : textes animés, chiffre clé, liste numérotée, sous-titres incrustés, barre
   de progression et son normalisé. La vidéo est rangée dans `data/videos/<n>/`, hors de portée des agents, en lecture
   seule et avec son empreinte SHA-256.
6. **Contrôle qualité bloquant** : 1080 × 1920, H.264, de 10 à 60 s pour un Short, piste son présente et audible.
7. **Proposition** (`propose_video`). La description reçoit automatiquement les sources et la mention « réalisée avec
   l'aide d'outils d'IA ». La vidéo passe d'abord par la **relecture juridique** (toujours), puis arrive dans **tes
   validations**, où tu la regardes avant de cliquer sur « Publier ».
8. **Publication.** L'envoi sur YouTube se fait seulement après ton clic. C'est le fichier exact que tu as regardé qui
   part (empreinte revérifiée). La vidéo est déclarée « contenu synthétique » et « non destinée aux enfants ».
   - Si la connexion est coupée pendant l'envoi : état « incertain », jamais de renvoi automatique. Tu vérifies dans
     YouTube Studio.
   - Si tu refuses ou demandes une modification : l'agent reçoit ta note et refait la vidéo.

Au plus 3 vidéos par chaîne peuvent attendre ta validation (`video.max_pending`). Au-delà, l'agent n'en produit plus.

## Mise en route (une fois)

### 1. ffmpeg (obligatoire)

```
python -m ai_studio installer-ffmpeg
```

Cette commande installe ffmpeg avec winget (paquet Gyan.FFmpeg) et vérifie qu'il est trouvé. Tu peux aussi lancer
`winget install ffmpeg` toi-même. Le moteur cherche ffmpeg dans le PATH et dans les emplacements habituels (winget,
Chocolatey, Scoop, `C:\ffmpeg\bin`) : il le trouve même sans redémarrage.

**Si ffmpeg manque quand l'agent veut monter une vidéo**, rien n'est perdu :
- le storyboard est mis en attente (statut `waiting_tools`) ;
- tu reçois une notification (une fois par jour au plus) ;
- dès que ffmpeg est là, le moteur confie la reprise à l'agent vidéo. Il fait au plus 2 tentatives, pour éviter
  une boucle payante.

Les storyboards valides écrits avant cette reprise automatique, qui n'ont jamais été montés, sont repris de la
même façon.

Ensuite :

```
python -m ai_studio video          # état : ffmpeg, police, voix off, connexion YouTube
python -m ai_studio video-essai    # rend une vidéo muette de démonstration, sans coût d'API
```

Ouvre `data/videos/essai/video.mp4` pour vérifier l'affichage : accents, textes, sous-titres. La police utilisée est
Segoe UI Bold (Windows). Tu peux en choisir une autre dans `config.json` : `"video": {"font": "C:\\Windows\\Fonts\\arialbd.ttf"}`.

### 2. Voix off (ElevenLabs recommandé)

Les voix d'OpenAI sont optimisées pour l'anglais et sonnent artificielles en français. Elles restent la voix par
défaut uniquement si OpenAI est explicitement choisi. ElevenLabs est le fournisseur par défaut ; choisis une voix de ton compte avant la production. Aucun basculement automatique si la clé ou la voix manque.

1. Crée un compte sur [ElevenLabs](https://elevenlabs.io). Un abonnement payant (Starter ou plus) est nécessaire :
   l'offre gratuite n'autorise pas l'usage commercial. Copie ta clé API dans `.env` : `ELEVENLABS_API_KEY=...`.
2. Facultatif : dans **Voices > Voice Library**, filtre « French » et ajoute 2 ou 3 voix qui te plaisent à ton compte
   (« Add to my voices »).
3. Écoute et choisis, **depuis le tableau de bord** : Studio vidéo › « Réglages des voix » (ou Intégrations › ElevenLabs ›
   « Configurer les voix »).
   Choisis le fournisseur et la voix, clique sur « ▶ Écouter » (≈ 2 centimes, gratuit si déjà écoutée), puis sur
   « Enregistrer les réglages ». Le réglage est immédiat dans le processus partagé ; redémarre le moteur s'il tourne séparément. Le même panneau active la chaîne, règle la cadence,
   met à jour les captures de l'app et montre ce qui manque (ffmpeg, clés, connexion YouTube).

   **Permissions de la clé** : chez ElevenLabs, les clés sont restreintes par défaut. Sur elevenlabs.io › Developers ›
   API Keys, active au moins **Text to Speech** et **Voices** (lecture) pour ta clé, sinon l'app reçoit une erreur 401.

   Une **clé gratuite** ElevenLabs suffit pour essayer les voix. Pour publier des vidéos (usage commercial), il faut un
   abonnement payant.

   En ligne de commande, si tu préfères :
   ```
   python -m ai_studio voix-liste                      # voix de ton compte, françaises en premier
   python -m ai_studio voix-essai                      # la même phrase lue par 4 voix françaises (≈ 0,02 $ chacune)
   python -m ai_studio voix-essai --voix ID1 ID2       # ou les voix de ton choix
   python -m ai_studio voix-choisir promo-fr ID        # enregistre la voix dans config.json
   ```
   Les fichiers sont dans `data/videos/essais-voix/`.

Avec ElevenLabs, chaque scène est lue avec le texte des scènes voisines : l'intonation reste continue d'une scène à
l'autre. Le coût est compté au caractère (0,10 $ les 1 000 caractères, environ 0,08 $ par Short), réservé avant
l'appel. Si ton abonnement inclut des crédits, le coût réel est plus bas que celui affiché.

### 2 bis. Captures de l'app

Les vidéos peuvent montrer l'app (scène `screen` : capture cadrée avec un zoom lent vers la zone dont parle la voix).
L'agent ne peut utiliser que des images **validées** :

- **Captures automatiques** : `python -m ai_studio captures-app`. L'app est lancée sur une base de **démonstration**
  aux données fictives (ta vraie base n'est jamais lue), puis photographiée par Edge. Vues : tableau de bord,
  prospects, missions, analyses. Relance la commande après une évolution de l'app pour garder des images à jour.
- **Tes captures** : dépose-les (PNG ou JPEG) dans `data/medias/a-valider/`. Le moteur les range et les place dans tes
  validations (« Image pour les vidéos »). Regarde-les : **aucune donnée personnelle** (nom, email ou téléphone de
  prospect ou de client) ni aucun secret ne doit apparaître. Ta note, si tu en écris une, devient le titre de l'image.
- `python -m ai_studio medias` liste les images et leur statut.

### 3. Connexion à YouTube (pour publier)

1. Dans [Google Cloud Console](https://console.cloud.google.com/), crée un projet, par exemple « AI Enterprise Studio ».
2. Dans **API et services > Bibliothèque**, active **YouTube Data API v3**.
3. Configure l'**écran de consentement OAuth** :
   - type **Externe** ;
   - ajoute ton adresse Gmail ;
   - puis clique sur **Publier l'application** (statut « En production »). En statut « Test », Google fait expirer
     l'autorisation au bout de 7 jours. L'avertissement « application non validée » est normal pour ton propre usage :
     clique sur « Paramètres avancés », puis « Accéder ».
4. Dans **Identifiants > Créer des identifiants > ID client OAuth**, choisis le type **Application de bureau**. Copie
   l'ID et le secret dans `.env` :
   ```
   YOUTUBE_CLIENT_ID=...
   YOUTUBE_CLIENT_SECRET=...
   ```
5. Lance :
   ```
   python -m ai_studio youtube-connexion
   ```
   Une page Google s'ouvre. Choisis **la chaîne de l'entreprise** et autorise l'accès. Le jeton est enregistré tout
   seul dans `.env` (`YOUTUBE_REFRESH_TOKEN`). Redémarre ensuite le moteur.

**Limite de Google** : tant que le projet n'a pas passé l'audit de conformité de l'API YouTube, les vidéos envoyées par
l'API restent **privées**. Après chaque publication, passe la vidéo en « Public » dans YouTube Studio (un clic). L'audit
se demande plus tard (formulaire « YouTube API Services – Audit and Quota Extension »), une fois la chaîne lancée.

### 4. Lancer la production

- **Une vidéo tout de suite** :
  ```
  python -m ai_studio video-nouvelle promo-fr
  python -m ai_studio video-nouvelle promo-fr -s "répondre à un avis négatif"
  ```
- **En continu** : dans `catalogue/chaines/promo-fr.json`, mets `"active": true`. Le rythme est fixé par
  `"cadence_per_week"` (2 vidéos par semaine par défaut). Le moteur crée une tâche à la fois et s'arrête si des
  vidéos attendent ta validation.

## Montage

Le montage sert à assembler tes propres vidéos à partir de tes médias, sans agent ni coût d'IA.

1. **Créer un projet** : Studio vidéo › « + Nouveau projet », au format 16:9, 9:16 (Short) ou 1:1. Le format est
   respecté de bout en bout : moniteur, vignettes et exports.
2. **Importer des médias** dans la médiathèque (256 Mio au plus par fichier) : un fichier de ton PC, ou en un clic
   une vidéo de l'agent ou une image validée (bouton « Ajouter au montage » dans « Vidéos de l'agent » et « Images
   de l'agent »). Les originaux ne sont jamais modifiés, et un média déjà présent n'est pas dupliqué.
   Quand Creative sera activé (Runway, lot 9), un clip généré pourra aussi être importé dans n'importe quel
   projet, avec ton accord (ADR-023).
   Pour chaque média, déclare ses droits (« Modifier la licence ») : détenus, sous licence, domaine public, inconnu
   ou restreint. Une licence inconnue n'autorise pas la publication.
3. **Monter sur la timeline** : glisser les médias, couper avec les poignées, aimantation, raccourcis clavier,
   annuler et rétablir. Chaque enregistrement crée une révision ; l'historique permet d'en restaurer une.
4. **Exporter** en qualité Brouillon, Standard, Haute ou UHD. L'export est rendu automatiquement par le moteur, un à la
   fois, dans la limite de 20 par jour (`config.json` › `studio`). Sans moteur lancé, la commande
   `python -m ai_studio.studio --data-dir data render-next` rend le suivant.
5. **Publier** : depuis un export rendu, « Envoyer au Centre de décisions ». Le fichier exact est relu par le
   Juridique, puis arrive dans tes validations, comme une vidéo de l'agent. Rien n'est publié sans ton clic, et chaque
   média du montage doit avoir des droits déclarés suffisants.

Les projets se sauvegardent avec le reste (sauvegarde quotidienne). Pour un export ou un transfert ponctuel :
`python -m ai_studio.studio --data-dir data export ID_PROJET projet.zip`, puis `import projet.zip` sur l'autre PC.
Les routes utilisées par l'écran sont décrites dans [API_MONTAGE.md](API_MONTAGE.md).

## Réglages

| Fichier | Contenu |
| --- | --- |
| `catalogue/chaines/<id>.json` | nom, langue, format (`short` ou `long`), fournisseur de voix (`tts_provider`) et voix, couleurs, catégorie YouTube, visibilité, pied de description, cadence, `active` |
| `config.json` > `video.channels.<id>` | tes réglages locaux par chaîne (voix choisie par `voix-choisir`…), prioritaires sur le catalogue et jamais écrasés par `git pull` |
| `catalogue/chaines/<id>.md` | ligne éditoriale (public, thèmes, règles de fond et de forme) : l'agent la suit à chaque vidéo |
| `config.json` > `video` | chemins de ffmpeg et de la police, modèle de voix (`tts_model`), `max_pending`, `keep_renders` |
| `config.json` > `prices.tts_usd_per_minute` | tarif de la voix (pour le calcul des coûts) |

Pour ajouter une chaîne (par exemple une chaîne monétisée en anglais), il suffit de deux nouveaux fichiers dans
`catalogue/chaines/`. Si c'est un autre compte YouTube, indique `"token_env": "YOUTUBE_REFRESH_TOKEN_EN"` et lance
`youtube-connexion --chaine <id>`.

## Coûts estimés par Short

| Poste | Estimation |
| --- | --- |
| Agent vidéo (modèle fort : sujet, recherche, storyboard) | 0,05 à 0,20 $ selon les recherches |
| Voix off (≈ 50 s) | ElevenLabs ≈ 0,08 $ (ou inclus dans l'abonnement) · OpenAI ≈ 0,013 $ |
| Relecture juridique | ≈ 0,01 à 0,03 $ |
| Montage ffmpeg | 0 $ |

Le plafond par tâche de l'agent vidéo est de 0,40 $. À 2 vidéos par semaine, il faut compter environ 1 à 2 $ par
mois, à vérifier avec les vrais coûts dans le tableau de bord (activité « Studio vidéo »).

## Ce qui n'a pas encore été vérifié en conditions réelles

- La voix de synthèse OpenAI : testée avec une fausse voix. Son rendu en français est à écouter sur la première vraie
  vidéo. Selon une source tierce, `gpt-4o-mini-tts` serait retiré début 2027 : le modèle se change dans
  `config.json` (`video.tts_model`).
- L'envoi sur YouTube et la connexion OAuth : testés uniquement avec un faux serveur Google.
- Le rendu sur ton PC : la CI rend de vraies vidéos à chaque PR sous Windows (Python 3.11) et sous Linux, avec FFmpeg
  installé, mais la première vraie vidéo reste à regarder sur ton poste.
