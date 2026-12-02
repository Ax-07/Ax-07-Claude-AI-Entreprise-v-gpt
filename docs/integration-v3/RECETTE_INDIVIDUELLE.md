# Recette individuelle locale dans VS Code — sans clé API

Cette procédure est réservée à une **copie séparée du code qualifié**. Ne pas l'utiliser sur le profil actuel, ne pas modifier main, ne pas copier .env, config.json ou data/. Le résultat produit est une fixture déterministe, et les montants du registre sont fictifs.

## Préparer Windows

1. Arrêter normalement les anciennes instances de Command HQ (moteur et serveur). Ne supprimer aucun fichier de verrou, SQLite ou sidecar.
2. Ouvrir un terminal PowerShell dans un dossier de travail distinct ; cloner le dépôt dans un nouveau sous-dossier. Se placer sur le commit qualifié explicitement communiqué pour cette recette, pas sur main.
3. Créer un environnement Python 3.11 x64 et installer les dépendances verrouillées, comme dans RECETTE_LOCALE.md :

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip --isolated install --index-url https://pypi.org/simple --require-hashes --only-binary=:all: -r qualification/integration-v3/requirements-recette.txt
.\.venv\Scripts\python.exe -m outils.recette_individuelle
```

Le lanceur crée un profil privé neuf via le mécanisme de recette existant ; il élimine les variables d'environnement non nécessaires, n'ouvre pas le .env réel, interdit les connexions sortantes du processus Python et substitue un fournisseur fictif. Il utilise le serveur individuel natif, sans cycle général. Il n'active pas durablement le mode individuel dans config.json et ne stocke aucune clé. Le contrôle Python n'est pas un pare-feu pour les autres processus.

Ouvrir le lien personnel local affiché dans le terminal, sur ce PC uniquement. Ne pas transmettre ce lien. La page affiche le nom du fournisseur déclaré et une estimation simulée : aucun modèle réel n'est contacté.

## Parcours manuel

| Étape | Action et résultat attendu |
|---|---|
| 1 | Choisir l'agent data, donner un titre et une consigne fictifs. |
| 2 | Enregistrer : tâche pending, aucun coût, aucun appel. |
| 3 | Consulter l'aperçu. Vérifier la consigne exacte, modèle et plafond déclarés. |
| 4 | Sans cocher le consentement, tenter l'exécution : refus. |
| 5 | Saisir 0.05 USD et confirmer : résultat RECETTE FICTIVE, état done/answered, coût enregistré fictif. |
| 6 | Actualiser : résultat conservé, nouveau bouton d'exécution absent. |
| 7 | Créer une autre tâche sans l'exécuter : elle reste pending. |
| 8 | Fermer la session : accès sans nouvelle authentification refusé. |
| 9 | Ctrl+C dans le terminal : arrêt normal. Le profil fictif reste sur disque. Un nouveau lancement crée un autre profil. |

La réouverture du même profil est couverte par la recette Chromium automatique ; ne pas relancer ce profil via les commandes historiques. Conserver ses preuves fictives si nécessaire. Si un contrôle échoue, relever l'étape et le message sans envoyer les clés, liens personnels ou données de l'entreprise.

## Porte séparée : premier appel IA réel

Ne pas activer encore le mode individuel sur le profil habituel. Avant un appel réel, il faudra une référence qualifiée, un arrêt complet des anciennes instances (le verrou ne couvre que le code mis à jour), une sauvegarde hors ligne native et une copie de travail protégée, une vérification du fournisseur, de la destination, du modèle et du tarif en vigueur, et une autorisation explicite du propriétaire portant sur la consigne et le plafond de réservation. Une estimation locale n'est pas une garantie de facture. Aucun installateur, aucune fusion main ou migration de données réelle dans cette recette.

