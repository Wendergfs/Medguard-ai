# Sources et échantillonnage

Les labels viennent de [Drug Labeling](https://open.fda.gov/apis/drug/label/) via https://api.fda.gov/drug/label.json. Les textes sont ceux de la source. Leur présence ne démontre aucune interaction. Aucune donnée patient n’est nécessaire. Ce prototype académique ne valide ni prescription ni posologie.

## Stratégie

Les profils sont les 5, 25 et 108 premiers termes de NAMES dans `app/ingestion/source.py`. Ils couvrent notamment anticoagulants, anti-inflammatoires, antidiabétiques, antibiotiques, médicaments cardiovasculaires, antidépresseurs et hypolipémiants. L’équipe a sélectionné des noms candidats sans validation clinique de représentativité.

- Une requête par nom recherche une expression dans generic_name ou brand_name. Les résultats peuvent inclure sels, formes et associations. Tri id ascendant pour des pages reproductibles sur une source inchangée. Le premier résultat n’est pas nécessairement le plus récent ni le plus représentatif.
- Les paramètres limit et skip utilisent des pages de 1 à 100 résultats, avec un plafond local de 25 000 par terme dans la fenêtre de [pagination openFDA](https://open.fda.gov/apis/paging/) de 26 000. Sans option, un seul label par nom. Pas de parcours illimité. Au-delà, utiliser les [archives officielles](https://open.fda.gov/apis/drug/label/download/) avec un protocole de sélection dédié. Le CLI actuel est réservé aux échantillons API.
- Attente de 300 ms avant chaque page et backoff exponentiel sur erreurs transitoires, 429 et réponses invalides. Trois retries par défaut. Respecter les [quotas openFDA](https://open.fda.gov/apis/authentication/) partagés par IP ou clé, notamment 1 000 requêtes quotidiennes sans clé et 240 par minute. Aucun compteur distribué. La clé optionnelle OPENFDA_API_KEY est ajoutée au transport uniquement.
- Un 404 NOT_FOUND correspond à une recherche vide. L’absence dans une page ne prouve pas un retrait. Le service distant peut changer entre deux pages. Une expérience doit figer les JSON initiaux.

## RxNorm

Le service existant interroge [RxNav](https://rxnav.nlm.nih.gov/REST) avec les noms génériques, marques et substances du label. La recherche normalisée inclut les variantes terminologiques prises en charge par RxNorm. Un seul concept d’ingrédient explicite ou un ingrédient lié unique peut être retenu. Aucun rapprochement approximatif automatique. Les noms distincts qui convergent vers le même RxCUI restent consultables dans corpus.terms. Les candidats ambigus, à revoir, indisponibles ou non résolus conservent leur libellé original.

Le cache HTTP et le cache par nom dans le manifeste limitent les appels. Un replay reprend les résolutions capturées. Les RxCUI fournis par openFDA restent dans les métadonnées, distincts des ingrédients normalisés. Les utilitaires RRF et FlashText de Phase 1 restent disponibles en traitement local séparé. Les mentions de Phase 2 décrivent le label et ne prétendent pas extraire des interactions dans le texte.
