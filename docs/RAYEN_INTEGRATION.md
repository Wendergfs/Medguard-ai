# Phase 2.5 | Reprise sélective et résultats

Branche `integration/rayen-retrieval-adaptation` depuis 1e6583d. Références contrôlées par git fetch --all, git branch -avv, git log --all --graph --oneline --decorate -40 et git status -sb. Intégration be1e1ec inchangée. Rayen 76b073d descend de 399bca9 puis 0f224f9. Contrairement au premier audit, git merge-base ne trouve aucun ancêtre commun avec notre branche, car cc8e71b est une racine. Reprise par lecture git show et adaptation ciblée.

| Lot et commit | Fichiers | Décision, validation et limite |
|---|---|---|
| A · 7d516c1 | app/services/retrieval.py, docs/RETRIEVAL_CONTRACT.md | Contrat typé inspiré du retriever 399bca9. Tests du lot D. Le snapshot est celui du premier import de la version |
| B · 7d77450 | app/services/terminology/medication_matcher.py, tests/test_context.py | Règles de 76b073d sur mentions locales uniquement. Six tests ciblés avec test_recovered hors roundtrip. Aucune mutation RxNorm du corpus |
| C · 289bd0b | app/services/evaluation/{__init__,metrics}.py, tests/test_metrics.py, tests/fixtures/rayen_synthetic/{agent_workflow_cases,evidence_retrieval_cases,generation_cases,evidence}.json | Métriques 76b073d et fixtures 399bca9/76b073d. Deux tests de calcul et cohérence, sans mesure scientifique |
| D · 1b25954 | app/ingestion/migrations.py, app/services/retrieval.py, tests/test_lexical.py | V2 et recherche issues de evidence_retriever.py et 002_evidence_retrieval_indexes.sql de 399bca9. Suite intégrée 63/63, PostgreSQL jetable. Un filtre médicament exact |
| E · 2bcb7f6 | scripts/lexical_smoke.py | Neuf contrôles sur PostgreSQL réel, puis Docker. Dépend des archives locales |
| F · documentation | docs/RAYEN_INTEGRATION.md, docs/ACADEMIC_REQUIREMENTS.md, docs/ROADMAP.md | Plan de raccordement uniquement. Dernier hash consultable par git log -1 -- docs/RAYEN_INTEGRATION.md |

## Reproduction

Configurer DATABASE_URL et le service PostgreSQL selon [l’ingestion](DATA_INGESTION.md). Conserver les archives originales. Ne pas relancer ingest. Depuis la racine du dépôt sous PowerShell :

```powershell
uv sync --locked --extra dev
uv run --locked python -m app.ingestion migrate
uv run --locked python -m app.services.retrieval bleeding --medication "warfarin sodium" --section drug_interactions --top-k 5
uv run --locked python -m scripts.lexical_smoke
docker compose -p medguard-corpus --env-file data/.env.corpus -f compose.ingestion.yaml build ingestion
docker compose -p medguard-corpus --env-file data/.env.corpus -f compose.ingestion.yaml run --rm --entrypoint python ingestion -m scripts.lexical_smoke
uv run --locked --extra dev pytest -q
uv run --locked --extra dev ruff check .
uv run --locked --extra dev ruff format --check .
uv run --locked --extra dev mypy app --ignore-missing-imports
```

Pour les 63 tests, MEDGUARD_TEST_DATABASE_URL doit désigner une base jetable distincte du corpus. Les essais utilisent PostgreSQL 16 Alpine éphémère et des fixtures. Avant les changements, 57 tests réussis. Après, 63 en 8,33 s. Ruff vérifie 85 fichiers formatés, mypy 51 modules applicatifs. L’image d’ingestion a été reconstruite et le smoke a réussi sous Docker. L’interface, le serveur de sessions et Neo4j restent inchangés, sans nouveau test navigateur ou Neo4j externe.

## Recherche et contrôle des sources

Voir le [contrat](RETRIEVAL_CONTRACT.md). La migration ajoute corpus_mention_term, corpus_mention_rx, corpus_active_section et corpus_active_fts. Le GIN partiel indexe le texte anglais des passages actifs. La requête paramétrée emploie websearch_to_tsquery, ts_rank_cd puis pid pour les égalités. Un terme de label exact normalisé donne un filtre par ingrédient uniquement si toutes les mentions actives sont résolues vers un RxCUI unique. Un statut incertain ferme la recherche. Aucun fallback démo.

Avant et après, 110 documents, 110 versions, 2 657 passages actifs, 84 ingrédients, 249 mentions et 2 657 événements. Empreinte de contrôle MD5 agrégée sur toutes les lignes de passages triées par pid : 11e9bf60ac08f4e5dc5c7278cb55c41d. Seuls des index et la révision de migration ont été ajoutés à la base. Pas de réingestion.

Contrôle local en lecture seule. Médiane en ms de cinq appels après un échauffement, connexion ouverte, mapping Pydantic compris, hors vérification des fichiers. Les premiers extraits ont été relus pour le sujet et la section. Le script contrôle les préfixes de ces pid, les SHA-256 bruts et reconstruit les 35 résultats complets depuis les JSON. Les autres résultats ne constituent pas des jugements de pertinence. Les deux contrôles vides ne mesurent pas une abstention clinique.

| Recherche | Section ou filtre | Premier pid ou statut | ms |
|---|---|---|---:|
| bleeding | drug_interactions et warfarin sodium | a4f711c29956 | 9,88 |
| hypersensitivity | contraindications | f98a1bffd25b | 21,61 |
| bleeding | boxed_warning | 0c76e0e42f8c | 7,48 |
| dose | dosage_and_administration | c65b67e9657f | 112,35 |
| renal impairment | toutes, résultat dans dosage_and_administration | 4d31306dfb1f | 254,26 |
| pregnancy | pregnancy | 185e9eb30453 | 49,53 |
| elderly | geriatric_use | 21bb3f117d5e | 16,78 |
| renal | metformin hydrochloride | ambiguous, zéro | 1,82 |
| zzzxnomatchq | contrôle lexical absent | zéro | 1,92 |

EXPLAIN (ANALYZE, BUFFERS) confirme le GIN pour les deux requêtes examinées. Interaction 2,971 ms SQL et index corpus_mention_rx. Recherche rénale 218,295 ms SQL sur 494 candidats. Le calcul du ranking sur les passages longs reste à profiler. Ces mesures locales ne sont pas des garanties de service.

## Matching et métriques

Sur neuf chaînes synthétiques, quatre faux positifs avant les suppressions contextuelles, zéro après et zéro faux négatif dans les deux cas. Les expressions de classe sont filtrées avant déduplication. Les trois termes historiquement absents ne sont signalés comme non résolus que si le dictionnaire courant ne les reconnaît pas. NON_MEDICATION_TERMS écarté par prudence face aux faux négatifs globaux et SPECIAL_TERM_TYPE_OVERRIDES différé sans validation indépendante du type SU. Les tests ne prouvent pas leur performance sur le corpus réel.

evaluate attend des Case de même niveau, composés de pid ou de doc, avec source explicite et décision d’abstention fournie. Dédupliquer au premier rang avant coupure. Moyennes macro sur cas positifs, pertinence binaire, précision divisée par k même pour une liste courte. MRR sur toute la liste fournie ou MRR@depth explicitement. Une absence de pertinent retrouvé contribue zéro. Les cas sans pertinence annotée sont des contrôles négatifs explicitement étiquetés par le producteur, jamais des questions en attente d’annotation. Rapporter séparément taux de listes vides et taux d’abstention. Les fixtures Rayen sont synthétiques, hors application.

## Raccordements ultérieurs soumis à approbation

- FastEmbed et Qdrant (399bca9) : vérifier la limite du tokenizer, éviter le découpage secondaire 220/40, associer un UUID déterministe à chaque pid et conserver doc, vid, checksum, modèle, snapshot et filtres. Versionner chaque collection. Consommer INDEX, REINDEX, DEACTIVATE de façon idempotente, vérifier à nouveau les versions actives dans PostgreSQL, conserver les historiques. Aucun rebuild destructif par défaut.
- RRF (399bca9) : fusionner les rangs par pid, comparer lexical, dense et hybride sur le même snapshot. Exposer le mode dégradé sans changer de corpus.
- Verifier et generator (399bca9 et 76b073d) : confronter chaque affirmation au texte et à la version cités. Interdire l’ajout automatique de [1]. Ni marqueur ni recouvrement lexical ne suffit. Si support insuffisant, abstention.
- Registre partagé et MCP (76b073d) : normalisation stricte, schémas validés, erreurs JSON-RPC sans collision de noms, notifications acceptées en HTTP 202 sans corps. Versionner un client SDK qui initialise, découvre et appelle deux outils.
- LangGraph (399bca9 et 76b073d) : après chaque recherche, recalculer couverture, citations et vérification. Enregistrer les nœuds effectivement exécutés et borner les reprises. Aucun résumé obsolète.
- Frontend et API (76b073d) : conserver X-API-Key, sessions et worker V4. Montrer la source et le snapshot dans les réponses, rapports et écrans. Interdire toute substitution automatique de fixtures. Les erreurs de source doivent rester visibles. Conserver les verrous uv et l’isolation Docker.
