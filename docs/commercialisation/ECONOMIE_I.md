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

## Six scénarios documentés (lot I, valeurs purement fictives)
Les fixtures SCENARIOS_I.json sont des exemples d'arithmétique, non des hypothèses propriétaires approuvées, pas des tarifs de fournisseurs ni une prévision. Prix unitaire fictif licence 200 EUR HT, coût 30 ; maintenance 50, coût 15 ; mois-client abonnement 25, coût 5. Charges fixes agrégées 12 000 EUR et réserve 1 000 EUR, non estimées à partir de dépenses réelles. Comparaison non équivalente en nombre de clients : mois-clients et licences/périodes de maintenance sont unités différentes, aucun choix de modèle déduit. Zéro maintenance dans scénario prudent et périodes payées agrégées dans les autres, sans prévision de renouvellement. Toute dépense et tout prix réel nécessitent décision séparée.

| Scénario | Unités licence / maintenance ou mois-clients | Recettes HT EUR | Coûts variables EUR | Solde avant impôts EUR |
|---|---:|---:|---:|---:|
| licence-prudent | 40 / 0 | 8000 | 1200 | -6200 |
| abonnement-prudent | 240 | 6000 | 1200 | -8200 |
| licence-central | 100 / 30 | 21500 | 3450 | 5050 |
| abonnement-central | 720 | 18000 | 3600 | 1400 |
| licence-haut | 200 / 80 | 44000 | 7200 | 23800 |
| abonnement-haut | 1440 | 36000 | 7200 | 15800 |

Sensibilité central abonnement : 720 mois-clients, baisse de 20 % à 576 (reste des hypothèses constant) : solde -1480 EUR ; hausse du coût variable de 20 % à 6 EUR/mois-client : solde 680 EUR ; simultanément : -2056 EUR. Seuil mono-produit 650 mois-clients pour charges 13 000 EUR et marge 20 EUR. Aucun seuil équivalent licence + maintenance sans mix/cohorte. Les tests comparent les six sorties exactes et cette sensibilité ; aucune TVA, transaction ni recommandation.

## Qualification des hypothèses et horizon
Les six résultats JSON ont été recalculés indépendamment à partir des entrées en centimes, puis rapprochés des tests test_documented_six_scenarios_exact_and_unapproved et test_documented_subscription_sensitivity, réussis dans les six matrices et les deux distributions du commit 1b37231. Ce ne sont que des illustrations ; la phrase de préparation « seulement après hypothèses approuvées » concerne la construction de scénarios de décision réelle et non ces fixtures fictives. Les soldes sont confirmés : licence -6200 / +5050 / +23800 EUR ; abonnement -8200 / +1400 / +15800 EUR. Sensibilité abonnement central : -1480 EUR à 576 mois-clients, +680 EUR à 720 et coût 6 EUR, -2056 EUR en combinant les deux ; seuil 650 mois-clients si hypothèses constantes. Aucun changement du calculateur ni des assertions qualifiées.
Le modèle 12 mois n'est pas un budget de cycle de vie CRA : avant prix définitif, estimer les charges de sécurité et support sur la période applicable (art. 13(8), au moins cinq ans en principe avec exception conditionnelle), corriger l'incertitude sur durée, charge, renouvellement/churn, frais de signature/CI, mises à jour obligatoires, fournisseurs et fin de vie. Aucune hypothèse réelle n'est disponible ; ne pas extrapoler artificiellement cinq années de ventes ni de coûts. Pas d'approbation économique.
