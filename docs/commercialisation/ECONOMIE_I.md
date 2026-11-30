# Modèle économique — hypothèses de travail non commerciales

Comparaison sur une période de 12 mois fictive : licence initiale + maintenance distincte contre abonnement. Aucune hypothèse de prix n'est une recommandation ou offre. Les montants sont des centimes HT ; pas de TVA calculée, pas de comptabilisation, paiement, facture, trésorerie réelle ni accès au moteur CRM. Les unités payées sont agrégées par scénario, pas une prévision de demande. La réserve de remboursement est une hypothèse économique fixe, non une écriture comptable.

## Entrées à valider
- Licence initiale : nombre de licences, montant HT par licence, coût variable par licence. Maintenance : nombre de périodes annuelles payées (nouveaux ou anciens clients selon cohorte), montant et coût par période.
- Abonnement : nombre de mois-clients payés (sur les 12 mois), montant HT et coût par mois-client ; ne pas assimiler nombre de clients à mois-clients.
- Coûts fixes sur 12 mois : développement, maintenance sécurité/CRA, assistance, CI, signature, outils, conformité, assurance, comptabilité, hébergement, sauvegarde et marge d'incertitude. Coûts variables : support, frais paiement, frais de distribution, éventuelles opérations cloud réellement autorisées à l'avenir. Réserve remboursement/impayés séparée. Dépenses actuelles non évaluées : ne pas confondre l'interdiction d'achat avec gratuité du fonctionnement.
- Providers IA, quotas, cloud et médias : aucune dépense réelle ; comparer plus tard coûts mesurés et tarifs sourcés datés, règles R05/R07/R09, et séparation BYOK/prestations incluses. Pas de prix inventé par fournisseur.

Le calculateur interne `distribution/planning/economics.py` accepte uniquement trois catégories prédéfinies d'unités, entiers non négatifs bornés, et renvoie recettes HT hypothétiques, coût variable, contribution et solde avant impôts après coûts fixes/réserve. Comparaison licence/maintenance et abonnement en scénarios séparés. Il ne propose aucun tarif, ne décide d'aucune dépense et n'est pas importé par le runtime. Les tests utilisent uniquement des valeurs fictives.

Formules : recettes = somme unités × prix HT ; coûts variables = somme unités × coût variable ; contribution = recettes − coûts variables ; solde = contribution − coûts fixes − réserve. Pour un modèle mono-produit à marge unitaire positive : seuil indicatif en unités = plafond((fixes + réserve)/marge), sinon aucun seuil fini si charges positives. Mélanges et cohortes exigent hypothèses explicites ; aucun seuil multi-produit imposé.

## Préparation de la décision
Renseigner au moins trois scénarios (prudent, central, haut) seulement après hypothèses approuvées ; mesurer temps de support, taux de renouvellement, churn, remboursements et coûts cloud ; tester la sensibilité à chaque variable. Aucune promesse de rentabilité. Décision offre, durée de maintenance, budget, conditions fiscales et juridiques à valider par propriétaire et professionnels compétents. La phase I reste ouverte.
