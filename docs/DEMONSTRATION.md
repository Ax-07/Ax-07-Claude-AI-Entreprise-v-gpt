# Essayer l'application sur un profil fictif

Mis à jour le 08/12/2026. Le lanceur de démonstration ouvre le tableau de bord sur un profil neuf rempli de données fictives, sans moteur d'agents, sans fournisseur IA et sans réseau sortant. Ta vraie installation (`data/`, `.env`, `config.json`) n'est jamais lue ni modifiée.

## Préparer (une fois)

Dans PowerShell, à la racine du dépôt :

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip --isolated install --index-url https://pypi.org/simple --require-hashes --only-binary=:all: -r qualification/integration-v3/requirements-recette.txt
ffmpeg -version
ffprobe -version
```

Le fichier de dépendances épinglées apporte `cryptography` et `tzdata`. FFmpeg et FFprobe sont obligatoires : le lanceur rend un vrai export vidéo fictif au démarrage (installation : voir [VIDEO.md](VIDEO.md)).

## Lancer

```powershell
.\.venv\Scripts\python.exe -m outils.demo_locale
```

Dans VS Code : Terminal › Exécuter la tâche › « Command HQ V3 — recette locale fictive ».

Le terminal affiche le dossier du profil créé (conservé après l'arrêt) et un lien d'accès à usage unique, valable 120 secondes, à ouvrir sur ce PC seulement. La session dure 8 heures. Ctrl+C arrête le serveur ; le CRM de démonstration, temporaire, est alors perdu. Chaque lancement crée un nouveau profil.

Pour obtenir un nouveau lien sans arrêter le serveur, ouvre un second terminal dans le dépôt et remplace les deux valeurs entre chevrons par celles affichées :

```powershell
.\.venv\Scripts\python.exe -c "from pathlib import Path; from types import SimpleNamespace; from ai_studio.auth import login_url; import sys; print(login_url(SimpleNamespace(data_dir=Path(sys.argv[1])/'data'),sys.argv[2]))" "<dossier du profil fictif>" "http://127.0.0.1:<port>"
```

Ne lance pas `demarrer.bat`, `run` ni une commande de restauration pendant l'essai : elles visent ta vraie installation.

## Ce qu'on peut essayer

| Domaine | Dans la démonstration | Limite |
| --- | --- | --- |
| Tableau de bord | Carte (vue ville, agrandir ou réduire), agents, objectifs, missions, décisions, deux prospects fictifs dont un en opposition (STOP) | Aucun agent ne tourne, rien n'est envoyé ni payé |
| Studio vidéo | Projet de montage fictif avec un clip : timeline, découpe, annuler et rétablir, historique, modèles, export déjà rendu | Pas de rendu automatique en continu |
| Creative | Depuis l'accueil du studio : simulation complète d'une génération (fournisseur, devis, soumission, suivi) | Résultats fictifs, coût nul, aucune licence accordée |
| Automation Center | Workflow de démonstration : édition, enregistrement, simulation pas à pas | Simulation seulement, aucun déclencheur réel |
| Gestion commerciale | CRM, pipeline, support et marketing sur un magasin fictif temporaire | Écrans de démonstration ; dans l'application réelle, ces modules travaillent sur ta vraie base |

Les parcours automatisés `python -m outils.tableau.smoke_recette_locale` et `python -m outils.tableau.smoke_recette_individuelle` rejouent ces essais à chaque PR.
