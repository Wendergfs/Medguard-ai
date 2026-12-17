# Phase 3 — RAG hybride sur notices openFDA

**Bilan.** Les 2 657 passages actifs sont représentés par 4 332 vecteurs. Sur 17 questions positives de développement, RRF retrouve les 17 passages annotés dans les cinq premiers résultats. La médiane passe de 103 ms en lexical à 269 ms en hybride. Les deux contrôles négatifs reçoivent aussi des voisins denses. La vérification de réponse reste indispensable. Ces observations exploratoires ne valident ni l’usage clinique ni l’évaluation académique finale.

## Audit initial

Après git status --short --branch, git fetch --all, git branch -avv et git log --all --graph --oneline --decorate -40, références conformes. main 36f2106, dev-aziz 0cd0f7b, dev-selim cc8e71b, dev-rayen 76b073d, integration/medguard-academic be1e1ec, feature/document-ingestion 1e6583d, integration/rayen-retrieval-adaptation 16b53c4. git switch integration/rayen-retrieval-adaptation puis git switch -c feature/hybrid-rag. PostgreSQL 16 isolé, 63 tests en 7,54 s.

Windows 11 Pro, i5-1235U, Iris Xe et MX550 2048 Mio, RAM visible 16495096 Kio dont 1124356 libres, D libre 212543959040 octets. Docker Linux 12 CPU et 8188510208 octets. Python 3.12.0, uv. Hugging Face accessible en HTTPS. BGE quantifié CPU pour limiter la mémoire. Qdrant existant sur 6333 à isoler.

Rayen 399bca9 dans app/services/retrieval/ fournit index_evidence_vectors.py et qdrant_store.py (UUID5, points cosinus, BGE), evidence_retriever.py (RRF). Conserver les idées et opérations compatibles avec les PID PostgreSQL, remplacer le découpage en mots. À 76b073d, app/services/rag/generator.py ajoute des références artificiellement et le contrôle lexical de evidence_verifier.py ne garantit pas le support. Préférer une sélection extractive contrôlée.

## Du texte PostgreSQL aux candidats denses

Le schéma v2 conserve les archives openFDA, les résolutions RxNorm, les versions et les événements. Les quatre index corpus_active_fts, corpus_active_section, corpus_mention_rx et corpus_mention_term sont présents. Le moteur lexical de Phase 2.5 continue de fonctionner seul. Le nouveau chemin associe des fenêtres dérivées à chaque PID actif, puis ramène les résultats au PID avant toute fusion. Aucune réingestion.

### Modèle de référence

Dans app/services/bge.py, FastEmbed 0.7.4, ONNX Runtime 1.32.0 sous Windows, trois threads CPU, BAAI/bge-small-en-v1.5, export quantifié Qdrant/bge-small-en-v1.5-onnx-Q à aa8f8b060edb00e03bfdd08813a2949946c8ba55. model_optimized.onnx fait 66 465 124 octets, SHA-256 51f1bd0addd6e859e42c2c8021a5e5461385bb676a649f4b269aa445449f2431. Les six empreintes de FILES sont contrôlées avant chargement local. Référence expérimentale originale sans adaptation supervisée. La révision est celle de l’export ONNX. Elle ne prouve pas une équivalence numérique au modèle pleine précision.

BertTokenizer WordPiece en minuscules, 512 jetons dont CLS et SEP. Requête anglaise précédée de « Represent this sentence for searching relevant passages: » et d’une espace. Aucun préfixe de passage. La troncature droite de FastEmbed est précédée d’un contrôle sans troncature. Une requête dense trop longue provoque HTTP 422. Sorties de dimension 384, norme L2 contrôlée à 10⁻⁵ près. Lots de huit, variable MG_BATCH. Les limites du découpage existant en mots sont visibles ci-dessous.

### Mesures sur les passages actifs

Jetons de contenu avant ajout des deux marqueurs. Quantiles linéaires arrondis. **1 666 sur 2 657 (62.70 %) dépassent 510**. Garder une seule entrée par passage aurait perdu des fins de texte. Les passages courts restent entiers. Fenêtres longues de 510 jetons avec 48 en commun afin de conserver du contexte aux frontières, sans garantie de phrase complète. Vérification après nouvelle tokenisation des sous-chaînes. Bornes semi-ouvertes dans le flux initial. Le chevauchement reste un choix de conception à étudier.

| Section | n | Min | Moy. | Méd. | P90 | P95 | Max | >510 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Ensemble |2657|3|505.33|587|738|782.2|1572|1666|
| active_ingredient |9|14|24.11|27|35.2|35.6|36|0|
| adverse_reactions |383|79|613.56|633|810|878.1|1180|292|
| boxed_warning |57|7|372.91|347|682.8|703.8|745|19|
| clinical_pharmacology |426|35|614.93|654|755|782.75|1572|350|
| contraindications |103|18|196.57|161|372.6|561.8|742|7|
| dosage_and_administration |314|3|456.39|547|642.7|665.35|743|184|
| drug_interactions |221|41|567.87|679|828|848|1108|143|
| geriatric_use |77|23|201.25|166|337.6|486.2|613|3|
| indications_and_usage |143|11|338.17|292|680.8|722.3|859|39|
| nursing_mothers |38|33|96.89|73|172.3|248.6|288|0|
| pregnancy |154|50|441.44|529.5|636.4|653.7|709|79|
| pregnancy_or_breast_feeding |8|14|37|39.5|56.3|56.65|57|0|
| spl_medguide |1|4|4|4|4|4|4|0|
| use_in_specific_populations |275|66|541.14|599|646.6|663|733|216|
| warnings |82|17|470.15|548|681.9|704.9|805|46|
| warnings_and_cautions |366|45|579.2|647|731.5|757.5|861|288|

### Index et synchronisation

compose.vector.yaml isole Qdrant 1.19.1 par digest, volume persistant et contrôle /readyz. Port de boucle locale 6335, client 1.18.0, MG_QDRANT_URL, délai 20 s. Aucun changement du serveur préexistant sur 6333. Nom physique stable mg_v2_bge_small_en_v15_aa8f8b060edb00e03bfdd08813a2949946c8ba55_384_cos_510_48_fe074, sans alias mutable. Un futur modèle devra utiliser un autre nom et une autre révision. UUID5 sur nom, PID, bornes et SHA-256 de fenêtre. Charge utile détaillée dans app/services/vectors.py, index de section et ingrédients. Pas de texte de référence dans Qdrant.

app/services/sync.py utilise une transaction PostgreSQL REPEATABLE READ avec verrou consultatif. Chaque exécution relit les événements par seq et rapproche le dernier état par PID de l’inventaire complet. INDEX et REINDEX modifient le numéro d’événement durable de chaque point, même si le texte est identique. DEACTIVATE retire les fenêtres devenues obsolètes. Un changement de métadonnées suffit aussi à déclencher une mise à jour. Les écritures attendent la confirmation du serveur, avec trois essais espacés de 1 puis 2 s. En cas d’interruption, les points confirmés servent de reprise. Un fichier JSON local MG_PROGRESS enregistre le bilan après égalité complète. Il ne sert jamais à ignorer des événements arrivés tardivement. Une base sans historique correspondant bloque la suppression des points inconnus.

La cohérence est éventuelle entre deux exécutions. Pendant la mise à jour, des candidats peuvent manquer. app/services/dense.py revalide identité, version, contenu de fenêtre, événement, filtres et métadonnées contre l’état SQL actif de la transaction. Aucun historique ne devient preuve via un ancien point. Limites de cette version expérimentale, parcours complet en mémoire, coût de la transaction longue, absence d’atomicité distribuée et de détection d’une corruption numérique qui conserverait dimensions et métadonnées. Relancer la commande après un échec.

### Recherche et réponse

Recherche exacte cosinus avec suréchantillonnage puis maximum par parent. Le filtre médicament réutilise la résolution stricte de app/services/retrieval.py. Fusion dans app/services/hybrid.py par somme des 1/(60 + rang), rangs commençant à 1, une contribution par liste et PID, départage par PID. Les profondeurs valent 20 par méthode et la sortie 10 par défaut. Constante 60 reprise de Rayen et évaluée sans optimisation. lexical_score, similarity et score fusionné restent distincts. Aucun score ne représente une confiance clinique. Une panne dense en mode hybride produit postgres_fts avec dense_unavailable. Une erreur FTS récupérable par savepoint permet qdrant_dense avec fts_unavailable. La perte de PostgreSQL interdit toute réponse documentaire.

app/services/grounded.py sélectionne au plus trois extraits parmi cinq passages, avec deux termes partagés au minimum. Les données sont présentées comme non fiables. Le modèle renvoie une référence et une citation structurées. Le serveur refuse les références inconnues et les modifications de texte, puis restitue une seule affirmation avec sa provenance. La couverture 1 signifie que l’unique extrait est vérifié mot pour mot. Elle ne mesure ni exhaustivité, ni pertinence clinique. Une phrase hors contexte reste possible. Les filtres de demandes personnelles et d’instructions sont heuristiques. Une absence de preuve ne permet aucune conclusion de sécurité. Fournisseur local Ollama par défaut. MG_PROVIDER=local_chat active une interface locale compatible chat, non validée sur un second moteur. Aucun achat d’API.

Les routes POST /api/v2/evidence/search, POST /api/v2/evidence/answer et GET /api/v2/evidence/index utilisent le contrôle X-API-Key existant. L’état d’index est un rapprochement complet coûteux, à réserver au diagnostic. Les sessions et l’interface existantes restent séparées.

## Résultats expérimentaux

### Intégrité et couverture

Avant et après, 110 documents, 110 versions, 2 657 passages tous actifs, 84 médicaments, 249 mentions et 2 657 événements. Le contrôle MD5 agrégé des lignes de passages vaut 11e9bf60ac08f4e5dc5c7278cb55c41d dans les deux cas. Il porte sur les passages, sans recalcul indépendant de chaque archive. Vérification reproductible en SQL.

```sql
SELECT count(*) FILTER (WHERE active),
       md5(string_agg(md5(p::text),chr(44) ORDER BY pid))
FROM corpus.passages p;
```

Indexation réelle en 2 266,625 s, incluant la relecture de vérification. 4 332 points, 2 657 parents uniques et aucun orphelin. Pic de mémoire résidente observé du processus Python 583 962 624 octets. Rejeu en 11,422 s avec observed_seq 2657, pending 0, stale 0 et verified true. Encodage seul des 19 requêtes après chauffe, médiane 8,04 ms et P95 11,55 ms sur cette machine. La génération Mistral a utilisé les ressources allouées par Ollama, avec déport GPU partiel observé. BGE fonctionne sur CPU.

### Protocole

[Manifeste](../examples/snapshot3.json) de tous les PID actifs avec versions, documents, empreintes, sections, URLs et identifiants médicament. SHA-256 du tableau trié de métadonnées sérialisé selon manifest dans app/services/dense.py, 3de35c6f428457dce5fba90ee2d76cc9c4cf1cb5196ff5faa9b9c09569c47504. L’évaluation refuse un instantané différent, des vecteurs manquants ou obsolètes et toute dégradation.

[Jeu dev3](../examples/dev3.json), 19 questions anglaises numérotées dans l’ordre du fichier. Lecture directe des extraits SQL par terme, section, paragraphe et position avant comparaison des classements. Un PID pertinent vérifié par question positive. Il s’agit d’une revue documentaire par l’assistant, indépendante du classement, sans deuxième annotateur humain ni validation pharmaceutique. Les autres passages sont non jugés. Les deux dernières questions hors domaine sont de véritables contrôles négatifs. Les requêtes couvrent interactions, contre-indications, alertes, fonction rénale, grossesse, personnes âgées, posologie documentaire et normalisation par marque ou ingrédient. Biais de sélection vers les premiers paragraphes et certains termes du libellé, plusieurs requêtes avec filtre médicament, petit effectif, aucune généralisation statistique.

Un échauffement par méthode puis un passage séquentiel de 19 requêtes. Profondeur finale 10. Mesure du service incluant calcul du manifeste, sans transport HTTP ni génération. Moyennes macro sur 17 positifs, précision avec dénominateur k. Avec une annotation unique, Hit et Recall coïncident. k suit l’ordre 1, 3, 5, 10.

| Méthode et résultats bruts | Recall et Hit | Precision | nDCG | MRR@10 | p50 / p95 ms |
|---|---|---|---|---:|---:|
| [FTS](../examples/dev3_postgres_fts.json) | .353 / .588 / .588 / .588 | .353 / .196 / .118 / .059 | .353 / .501 / .501 / .501 | .471 | 102.68 / 172.22 |
| [BGE](../examples/dev3_qdrant_dense.json) | .588 / .824 / .824 / .941 | .588 / .275 / .165 / .094 | .588 / .729 / .729 / .767 | .712 | 195.85 / 226.86 |
| [RRF](../examples/dev3_hybrid_rrf.json) | .706 / .882 / 1 / 1 | .706 / .294 / .200 / .100 | .706 / .817 / .868 / .868 | .824 | 269.16 / 315.85 |

La question 16 sur le jus de pamplemousse et la simvastatine montre la valeur du vocabulaire exact. FTS place le passage au rang 2, BGE le manque même à 20 et la fusion le classe 4 car elle favorise les passages communs. Sur la question 5, FTS gagne aussi, rang 1 contre 3 en dense et 2 en hybride. Sur la question 8, la reformulation rénale échappe au lexical et BGE place le passage au premier rang. À la question 6, le premier passage est commun, puis chaque méthode apporte un candidat distinct dans les trois premiers. Ces cas justifient de garder les trois modes accessibles.

Pour chacune des deux questions hors sujet, FTS renvoie zéro passage, BGE et RRF dix. Un voisin n’est donc pas une réponse. Le test API de la période orbitale de Zorblaxium renvoie insufficient_evidence, aucune citation, couverture 0, sans solliciter le LLM. Aucune mesure globale de qualité rédactionnelle n’est déduite de ces essais.

### Preuve de génération et validation

La démonstration FastAPI authentifiée de scripts/demo_phase3.py avec Mistral 7B local 6577803aa9a0 a produit pour « Fluconazole hypersensitivity excipients? » l’extrait « CONTRAINDICATIONS Fluconazole tablets are contraindicated in patients who have shown hypersensitivity to fluconazole or to any of its excipients. » Référence 1, exact_quote, couverture 1, [notice FDA](https://api.fda.gov/drug/label.json?search=id:021021a2-991b-48bc-b217-aa08eb530829), PID 4c76dbcf636d85bbe973ff6b125bb508b2fe60a799466c6c2e21d5bf4e0afb71. Le filtre amoxicillin retourne ambiguous et zéro résultat. Une adresse Qdrant volontairement injoignable dans un processus séparé a produit postgres_fts, dense_unavailable et un passage, sans arrêter le service.

73 tests réussis en 23,64 s contre 63 initialement. tests/test_hybrid.py couvre mathématiques, doublons, listes vides, références et citations altérées avec fournisseur simulé, reprises simulées, vrai modèle et limites, collection incompatible simulée. L’essai synthétique sur PostgreSQL 16 jetable et Qdrant réel crée un document, rejoue INDEX, contrôle les filtres, remplace le document, exclut l’ancien PID avant synchronisation, simule une panne puis vérifie une suppression et un REINDEX. Il refuse aussi les suppressions sans historique et teste la dégradation. tests/test_api.py vérifie l’authentification. Les mesures du corpus et le vrai Mistral sont distincts de pytest. Ruff conforme sur 97 fichiers, mypy sur 59 sources, git diff --check propre. scripts.validate_docker a validé construction, santé API et Neo4j, file de travail, recherche, révision, exports, historique et persistance après redémarrage. Le test RAG utilise FastAPI en processus avec PostgreSQL et Qdrant Docker et Ollama hôte. Le déploiement de tous les services dans un réseau unique reste à valider.

## Reproduction PowerShell

Depuis la racine avec Python 3.12, uv, Docker, Ollama et le corpus de Phase 2.5 déjà chargé. Fournir DATABASE_URL dans l’environnement local sans l’afficher. Réserver MEDGUARD_TEST_DATABASE_URL à une autre base PostgreSQL jetable et vide. Les modèles et fichiers locaux sous data restent hors Git. La commande d’évaluation réécrit les fichiers de mesures locaux.

```powershell
uv sync --locked --extra dev
docker compose -f compose.vector.yaml up -d --wait
uv run --locked python -m app.services.bge
uv run --locked python -m app.services.sync
uv run --locked python -m app.services.sync
uv run --locked python -m app.services.evaluation.dev3
ollama list
# Si le modèle local est absent, vérifier sa version après téléchargement
# ollama pull mistral:7b
uv run --locked python -m scripts.demo_phase3
$env:MG_TEST_VECTOR="1"
uv run --locked --extra dev pytest -q
uv run --locked --extra dev ruff check .
uv run --locked --extra dev ruff format --check .
uv run --locked --extra dev mypy app --ignore-missing-imports
git diff --check
uv run --locked python -m scripts.validate_docker
```

Lancer le test de panne suivant dans un terminal séparé. La démonstration d’événements se rejoue avec les variables de test ci-dessus et uv run --locked --extra dev pytest -s tests/test_hybrid.py::test_events.

```powershell
$env:MG_QDRANT_URL='http://127.0.0.1:1'
uv run --locked python -c "from app.api.evidence import evidence,Request;r=evidence(Request(query='fluconazole hypersensitivity'));print(r.mode,r.degraded,len(r.hits))"
uv run --locked python -c "from app.services.bge import PREFIX,encode;from time import perf_counter;import numpy as np,json
encode(['warmup'])
times=[]
for r in json.load(open('examples/dev3.json'))['questions']:
 t=perf_counter();encode([PREFIX+r['query']]);times.append(1000*(perf_counter()-t))
print(np.percentile(times,[50,95]))"
```

## Conformité et suite proposée

| Exigence | Statut à la fin de la Phase 3 | Preuve et limite |
|---|---|---|
| 1. Ingestion et mises à jour | Vérifiée sur le périmètre testé | ACAD-01 à 03, 110 documents, rejeu sans changement, remplacement et désactivation sur corpus isolé |
| 2. RAG, Recall et MRR | Démontré en développement | ACAD-04 à 06, réponse extractive citée, abstention, Recall@5 hybride 1,000 et MRR@10 0,824 sur 17 positifs. Évaluation indépendante attendue |
| 3. Fine-tuning comparatif | Ouvert | BGE original figé. Aucun entraînement |
| 4. Deux outils MCP et client | Ouvert | Aucune démonstration MCP dans cette phase |
| 5. Au moins 50 questions et limites | Partiel | ACAD-13 à 15, 19 questions de développement exclues du test final, classements et limites publiables |

Après approbation seulement, Phase 4 devrait définir le protocole indépendant, séparer les notices et médicaments proches, faire annoter plusieurs passages par question avec revue des désaccords, inclure des contrôles difficiles et mesurer séparément retrieval, fidélité et abstention. Garder au moins 50 questions inédites. Le fine-tuning, MCP, GraphRAG avancé, les outils LangChain et le cycle LangGraph avancé restent hors de cette livraison.

## Traçabilité Git

| Commit | Fichiers et objet |
|---|---|
| 5f26097 | docs/PHASE3.md, audit initial |
| 41e90a5 | app/services/bge.py, pyproject.toml et uv.lock, moteur et tokenizer |
| 9c9e75a | compose.vector.yaml, app/services/vectors.py, pyproject.toml et uv.lock, alignement client et serveur |
| 4e11aa5 | app/services/sync.py, indexation et événements groupés pour partager la reprise |
| dae32e3 | app/services/retrieval.py, dense.py et vectors.py, contrat et revalidation |
| 6c65cd6 | app/services/hybrid.py, fusion et repli |
| 450771b | examples/dev3.json et app/services/evaluation/dev3.py, protocole |
| c8f020f | app/services/grounded.py, génération extractive |
| 5054dfc | app/main.py et app/api/evidence.py, API protégée |
| 4464846 | tests/test_api.py et tests/test_hybrid.py, régressions et intégration |
| 1a709fc | app/services/sync.py, dense.py, retrieval.py et vectors.py, contrôles et bilan |
| d53e5d1 | scripts/demo_phase3.py, tests/test_hybrid.py, app/api/evidence.py et services bge, hybrid, grounded, garde-fous |
| f7b8bbe | examples/snapshot3.json et examples/dev3_*.json, résultats |

Chaque étape a utilisé git add sur les chemins indiqués, git diff --cached --check puis git commit -m avec un message dédié. Les tests transversaux ont été regroupés après assemblage des services. Branche de publication feature/hybrid-rag, sans fusion. Vérifier les identifiants du rapport et la publication avec les commandes suivantes.

```powershell
git log --oneline --name-only 16b53c4..HEAD
git diff --check 16b53c4 HEAD
git push -u origin feature/hybrid-rag
git ls-remote origin refs/heads/feature/hybrid-rag
```
