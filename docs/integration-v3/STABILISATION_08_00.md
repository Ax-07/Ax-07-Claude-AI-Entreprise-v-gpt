# Stabilisation 08.00 — premier candidat

Préimage 62b001027a6c03f7b916a1d7bdeae5fa0f301fab. PR 9 brouillon. CI 46699589251 : 8/9 jobs réussis. Journal UX 142829052868 : wait_for_function B8 échoue sur EvalError CSP script-src 'self' ; B2-B7 réussis ; smoke Linux et G4 suivants ignorés. Windows 3.11 réussi. La cause de l'intermittence n'est pas établie. Le correctif remplace uniquement l'attente différée par une lecture DOM directe bornée, conserve toutes les assertions de décodage, de portée, de révocation et ajoute une assertion CSP. Aucun unsafe-eval.

| Entrée | État | Preuve / limite |
|---|---|---|
| UX-001 | candidat antérieur | Géométrie testée par smoke Windows (job vert), contre-essai propriétaire et nouveau smoke Linux nécessaires. |
| C4 | ouvert | Qualification de cette tête en échec, nouvelle CI requise. |
| S1 | correction candidate | Exception serveur et Business : incident corrélé, type et noms de fonctions/lignes bornés, aucun message ni contexte sensible, stderr via logging standard ; pas de stockage persistant ni collecte globale. Exceptions hors dispatch : diagnostic du serveur. |
| S2 | correction candidate | Rejet longueur négative/non numérique/dupliquée et Transfer-Encoding non supporté avant les ports natifs, limites spécifiques conservées. |
| S3 | confirmé, non corrigé | auth.py réutilise get_key dans cookie ; MAX_AGE un an, pas de révocation. Contrat natif de session utilisé dans les recettes et consentements Creative ; décision d'architecture nécessaire : séparation du secret de bootstrap et jetons expirants/révocables, compatibilité des reçus et restauration. Pas de rotation réelle. |
| S4 | correction candidate | Conversion bornée des six paramètres numériques des routes historiques, 400 générique. |
| S5 | partiellement corrigé | Aperçus HTML : retrait des images/polices/styles externes, sandbox conservé. Tableau principal inline non changé : extraction du script à préparer avec design system, revue des ressources et tests. |
| S6 | correction candidate | Timeout d'inactivité 30 secondes du handler ; pas de garantie de durée absolue contre trafic lent continu. |
| S7 | correction candidate | Aperçus historiques image/vidéo confinés aux répertoires natifs data/medias et data/videos, empreinte toujours vérifiée. Pas de modification des accès Creative. |

6 nouveaux tests socle ciblent ces six changements, dont le timeout réel sur socket de test raccourci et les refus avec empreinte correcte. Cible socle 543, 4368 exécutions globales si toutes suites historiques inchangées. Aucun test retiré. Les constats sont confirmés par lecture du code et par le rapport indépendant ; nouvelles sondes non encore exécutées ici. Toute nouvelle CI doit être vérifiée avant qualification. S3 et CSP du tableau principal restent ouverts ; aucune clôture 08.00. Pas de refonte UX générale, aucun effet externe.
