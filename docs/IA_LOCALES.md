# Command HQ — vidéo locale avec ComfyUI (candidate expérimentale)

Branche indépendante integration-video-comfyui. Aucun téléchargement de poids ou installation Python par Command HQ. Le moteur natif historique reste sur refonte-ux-ui-v2. GPT et ElevenLabs sont inchangés.

## Premier essai Windows

1. Démarrer l'installation ComfyUI Desktop existante avec sa configuration habituelle, sur la RTX 3060 12 Go. Ne pas installer de nœud supplémentaire depuis Command HQ.
2. Ouvrir IA locales, autoriser la carte 12 Go, choisir le port (8000 Desktop, 8188 standard, 8191 dédié). Enregistrer puis cliquer Vérifier ComfyUI et les modèles.
3. La vérification attend le nœud UnetLoaderGGUF, le workflow Wan22ImageToVideoLatent, CLIPLoader, VAELoader et les nœuds de montage vidéo natifs. Les trois noms exacts attendus sont Wan2.2-TI2V-5B-Q4_K_M.gguf, umt5_xxl_fp8_e4m3fn_scaled.safetensors et wan2.2_vae.safetensors, éventuellement dans un sous-dossier enregistré. Les variantes Rapid AIO ne sont pas autorisées. Aucun accès direct aux poids : ComfyUI résout sa bibliothèque existante.
4. Si tout est détecté, vérifier l'état du GPU, démarrer avec 480x832, 17 images, 4 étapes pour un essai technique (20 étapes ensuite). Uniquement une génération manuelle texte vers vidéo. Le résultat est récupéré via l'API /view, contrôlé et stocké en MP4.
5. Facultatif : définir dans le config.json local (fusionner la clé sans écraser les autres paramètres) {"local_video":{"output_dir":"D:\\IA\\CommandHQ\\videos"}}. Le chemin absolu est créé seulement lors d'une génération. Par défaut data/local_ai_comfy/outputs. Ne pas versionner config.json. La base de file dédiée est data/local_ai_comfy/engine.sqlite.

## Sécurité et limites

- API exclusivement HTTP sur 127.0.0.1 et ports 8000/8188/8191 ; pas de redirection, proxy, URL libre, workflow arbitraire ni installation. Les seuls poids sélectionnables dans cette version sont les trois noms ci-dessus. Ne jamais exposer ComfyUI à Internet.
- La connexion existante doit être une instance de confiance. Le contrôle de GPU rapproche le nom de l'unique périphérique CUDA exposé par ComfyUI avec le nom matériel NVIDIA ; les GPU homonymes sont refusés. Il ne peut pas imposer un UUID à un processus externe déjà démarré. Le multi-GPU sélectionne les cartes autorisées mais ne répartit pas le calcul. Le démarrage/arrêt géré est à développer.
- Préflight : ComfyUI doit être inoccupé, GPU autorisé avec 7500 MiB libres, charge <=85%, température <82°C et 8 Gio RAM disponibles. Seuils expérimentaux, pas de garantie mémoire. Pendant le calcul, alerte si température >=82°C ou RAM disponible <4 Gio. Pas d'interruption globale, car l'instance est partagée. Ne pas utiliser ComfyUI manuellement pendant un job HQ. Course possible entre vérification et soumission externe.
- Une seule demande à la fois. Si la soumission ou récupération est incertaine, aucun nouvel envoi : état à vérifier. Après vérification manuelle et file ComfyUI vide, clôturer explicitement sans relance. Un crash brutal du worker en état running peut encore nécessiter une récupération administrative ; ne pas modifier la DB si le worker tourne.
- Le workflow est fixe (Wan 2.2 5B, GGUF, texte vers vidéo) ; aucune génération autonome par les agents, pas d'image vers vidéo ou montage hybride à ce stade. Pas d'annulation active, ni d'estimation fictive de progression. Les modèles ne sont jamais déplacés.
- Les tests automatisés simulent ComfyUI et les GPU ; aucune génération réelle n'a été validée. Les versions de Desktop et GGUF installées peuvent avoir des différences de schéma.
- Documentation officielle : https://docs.comfy.org/tutorials/video/wan/wan2_2 ; https://docs.comfy.org/development/comfyui-server/comms_routes ; https://comfy.org/hub/workflows/wan-2-2-5b-video-generation-f83ee3caa04e/
