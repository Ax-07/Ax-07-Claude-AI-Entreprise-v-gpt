# Command HQ — AI Engine (candidate expérimentale)

Moteur natif indépendant de ComfyUI. Windows/Linux NVIDIA ; installation du moteur via le tableau de bord avec Python 3.10–3.12 (Python 3.11 recommandé), pilote compatible CUDA 12.8. Pas de dépendance ML dans le processus principal. Les poids et l'environnement sont dans data/local_ai/ ; ils ne sont pas versionnés. Prévoir un SSD avec plusieurs dizaines de Go libres (idéalement 80–100 Go pour les deux modèles et l'environnement). Ne pas lancer d'installation/génération en production avant un essai isolé.

1. Ouvrir IA locales. Vérifier les cartes détectées, les températures, VRAM, charge, RAM et espace disque. Les valeurs non fournies par le pilote sont indisponibles.
2. Cliquer Installer le moteur. Cette opération installe les bibliothèques dans un venv isolé, après confirmation. Aucun ComfyUI requis.
3. Télécharger Wan 2.2 TI2V 5B (texte vers vidéo dans cette version) ou Wan 2.1 T2V 1.3B. Les identifiants et révisions Hugging Face sont autorisés dans le code. Le chargement pour l'inférence est local et hors ligne.
4. Pour une RTX 3060 12 Go et 32 Go RAM, autoriser uniquement la 3060. Débuter avec le profil séquentiel, 480x832, 17 ou 33 images, 20–25 étapes. Le 5B natif peut dépasser les ressources ; utiliser le 1.3B si nécessaire. Aucun benchmark réel effectué. Les profils 704x1280 sont expérimentaux.
5. Enregistrer le profil, écrire un prompt, générer. Résultat MP4 affiché après succès. Le seed et le profil sont capturés au moment de la demande. Les fichiers restent dans data/local_ai/outputs.

## Limites
- Une opération lourde à la fois ; plusieurs GPU peuvent être autorisés, le plus libre admissible est choisi pour chaque job. Pas de répartition d'un même modèle, ni d'exécution parallèle, ni de cumul VRAM.
- File persistante, annulation des jobs en attente uniquement. Si le superviseur s'arrête brutalement, une ligne running peut rester bloquée : ne pas réinitialiser tant qu'un worker est actif. Récupération contrôlée et annulation active à développer.
- Les échantillons GPU sont ponctuels, actualisés toutes les 5 secondes à l'écran. Pas encore de seuil de température ni limite énergétique active. Les seuils de VRAM libre ne garantissent pas l'absence d'OOM.
- L'installation télécharge des dépendances et poids sur Internet. Le code utilise les API Diffusers ; la compatibilité réelle GPU/versions doit être vérifiée sur le PC cible. La présence d'un marqueur d'installation ne prouve pas la compatibilité CUDA.
- Les logs sont locaux (data/local_ai/logs/<id>.log). Pas de téléchargement d'URL arbitraire, de workflow externe, ni de secrets métier transmis au worker.
- Génération manuelle de clips texte vers vidéo seulement ; image vers vidéo, ajout au montage FFmpeg, agents et automatisation restent à intégrer après validation matérielle. Les clips ne sont jamais publiés automatiquement.
- Les tests CI simulent les GPU et opérations lourdes. Ils ne prouvent pas une inférence réelle.

Sources : https://huggingface.co/Wan-AI/Wan2.2-TI2V-5B-Diffusers ; https://huggingface.co/Wan-AI/Wan2.1-T2V-1.3B-Diffusers ; https://huggingface.co/docs/diffusers/api/pipelines/wan ; https://pytorch.org/get-started/previous-versions/
