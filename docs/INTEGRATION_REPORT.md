# MedGuard AI | Rapport d’intégration de Phase 1

17 décembre 2026 · Branche locale `integration/medguard-academic`

## Décision et périmètre

Le socle V4 est reproductible sur les cas de test exécutés. La conformité académique reste ouverte. Aucun déploiement ni push. Aucune modification des branches contributrices. La validation formelle du sujet par le professeur reste à confirmer.

Contrôle initial dans `D:\New folder\medguard-ai` par `git status --porcelain`, `git branch -avv`, `git ls-remote --heads origin` et `git log`. Arbre propre sur dev-aziz. Aucun changement distant depuis l’audit, y compris lors de la seconde consultation.

| Branche | Référence auditée | Décision |
|---|---|---|
| main | 36f210653245a28b925876b3dd44cb6b7a2d6074 | Inchangée |
| dev-aziz | 0cd0f7bddcdbb90ab26c602782a1de9e61a46a9a | Reprise sélective de la recherche, des modèles et des tests |
| dev-rayen | 0f224f91df148a39519c8bce83dc97d1425be4a0 | Ancêtre de V4, récupération depuis 968c09e et 0f224f9 |
| dev-selim | cc8e71b51dc126e0504f565b1e6fb764b6ec4f47 | Base de la branche créée avec `git switch -c integration/medguard-academic cc8e71b` |

Les historiques restent intacts. Le commit d’Aziz reste sur sa branche indépendante. Les fichiers ont été repris par lecture de `git show <révision>:<chemin>` et adaptation locale. Aucun merge nécessaire. Chaque groupe ci-dessous a été enregistré par `git add <chemins>` et `git commit -m <titre>`. Utiliser `git show --stat <hash>` pour contrôler chaque étape.

## Architecture et arbitrages

- V4 conserve le frontend, FastAPI, X-API-Key, les sessions SQLite, le worker, les exports, le graphe bibliographique Neo4j et le workflow LangGraph fixe. Les adaptateurs openFDA et PubMed restent en place. Le classement TF-IDF porte sur les métadonnées.
- Le module rxnorm_service réunit la recherche approximative asynchrone d’Aziz et la normalisation de Selim par identifiant et ingrédient. LiveSources délègue la normalisation. L’URL et le nettoyage de texte sont partagés. Le endpoint GET /api/v1/rxnorm/search exige désormais la même authentification que V4. Même en mode demo, cet endpoint explicite interroge RxNorm si appelé avec une clé valide. Les workflows demo utilisent toujours des fixtures.
- Le dictionnaire local et le matching de Rayen restent hors ligne. Une mention ambiguë conserve tous les candidats et la casse source. Les motifs de classes sont diagnostiques. Une mention ne prouve aucune interaction.
- Les audits V4 et leurs exports sans texte restent distincts de l’extraction locale de passages. Les lecteurs et le nettoyage des champs sont partagés. La déduplication des passages est locale au traitement et compare id, date et version.
- PostgreSQL est facultatif pour l’application. Le pilote psycopg 3 et la création des tables sont sollicités explicitement par l’import. La connexion ne se déclenche plus à l’import des modules. Les insertions par lots gardent les contraintes existantes. Les services V4 continuent à fonctionner sans DATABASE_URL.

## Reproduction et dépendances

Python 3.12.x aligne Docker, start.ps1, CI et la version locale testée 3.12.0. La plage du projet est volontairement limitée à cette série. Utiliser un environnement 3.12 dédié si la .venv existante doit être conservée. Pendant les tests, UV_PROJECT_ENVIRONMENT désignait un environnement temporaire séparé.

```powershell
uv sync --locked --extra dev
uv run --locked --extra dev python -m pytest -q
uv run --locked --extra dev ruff check .
uv run --locked --extra dev ruff format --check .
uv run --locked --extra dev mypy app --ignore-missing-imports
uv run --locked --extra dev python scripts/validate_docker.py
uv run --locked --extra dev --with playwright python scripts/browser_test.py --chromium-path "C:\Program Files\Google\Chrome\Application\chrome.exe"
```

Commandes de maintenance utilisées : `uv lock`, `uv export --locked --no-dev --no-emit-project --no-header -o requirements.lock.txt`, `uv pip check`. 68 paquets installés compatibles. SQLAlchemy 2.1.10, psycopg 3.3.10, FlashText 2.7 et mypy 1.20.2 figurent dans uv.lock. Playwright reste un outil de test optionnel hors verrou du projet.

Résolution exploratoire par `uv pip compile - --python-version 3.12 --python-platform windows --only-binary :all:` sur les huit noms transmis sur stdin. Versions résolues ensemble : torch 2.15.0, sentence-transformers 6.3.0, langchain 1.7.0, langgraph 1.3.4, qdrant-client 1.20.1, neo4j 6.4.1, psycopg[binary] 3.3.10 et mcp 2.3.0. Cette résolution indépendante ne teste ni CUDA, ni l’exécution de modèles, ni une future fusion avec le verrou du projet.

## Utilisation hors ligne des composants récupérés

Depuis la racine, avec un fichier FDA local autorisé sous data/raw/openfda/ et le fichier RXNCONSO.RRF autorisé sous data/raw/rxnorm/. Les chemins de sortie sont ignorés par Git. Le CLI passages exige une sortie inexistante. Le loader et le matcher régénèrent leurs sorties. Conserver une copie des résultats à préserver avant réexécution.

```powershell
uv run --locked python -m app.services.datawork.passages passages data/raw/openfda/labels.json --output data/processed/passages.jsonl
uv run --locked python -m app.services.datawork.passages candidates data/raw/openfda/labels.json --output data/raw/openfda/interaction_candidates.jsonl
uv run --locked python -m app.services.terminology.rxnorm_loader
uv run --locked python -m app.services.terminology.medication_matcher
uv run --locked python -m app.services.datawork.import_to_postgres
```

Exporter DATABASE_URL avec une URL PostgreSQL dédiée avant la dernière commande. Les trois entrées de l’import sont le dictionnaire, les candidats et les mentions. L’import n’utilise pas le JSONL de métadonnées V4. Ne pas placer les secrets dans Git. Les données de tests sont synthétiques.

## Résultats par étape

| Commit | Vérification effectuée | Résultat et limite |
|---|---|---|
| b3e57c5 | pytest tests/test_datawork.py | 2/2. Exception Git limitée au seul fichier synthétique |
| 9a21cd7 | uv sync, pip check, Ruff, mypy et Docker | Contrôles finaux réussis. Les wrappers CLI utilisent TYPE_CHECKING pour éviter la double définition. Windows choisit docker.exe |
| c07f99b | pytest tests/test_recovered.py | Extraction et déduplication vérifiées sur données synthétiques uniquement |
| 0f92c2f | pytest tests/test_rxnorm_service.py tests/test_api.py tests/test_workflow.py | Recherche, validation, erreurs, authentification et normalisation avec doubles HTTP. Aucun appel live vérifié |
| b4d5347 | pytest avec MEDGUARD_TEST_DATABASE_URL | PostgreSQL 16 Alpine réel sur port localhost aléatoire. Création de schéma temporaire, double import et contrôle des quatre tables, puis rollback |
| c702e28 | python -m pytest -q --tb=short avec répertoire temporaire unique | 42 réussites en 8,39 s avec PostgreSQL. Sans URL de test, un test d’intégration est explicitement ignoré |
| edd0fd7 | scripts/browser_test.py avec Chrome headless | Parcours complet et fermeture réussis hors sandbox Windows. Les premières tentatives échouaient au nettoyage du processus enfant |
| Documentation | git diff --check et contrôle de l’état final | Le hash du commit de documentation figure dans le journal Git et le compte rendu de livraison |

Les résultats par composant proviennent des exécutions ciblées et de la suite intégrée. Chaque commit intermédiaire n’a pas fait l’objet d’une installation indépendante.

- Ruff lint et format réussis. mypy a contrôlé 41 fichiers applicatifs avec les options par défaut et ignore-missing-imports. Les corps non annotés ne sont pas entièrement contrôlés.
- Docker Desktop, moteur Linux 29.10.2. Config Compose isolée validée, image construite, /health, /ready, /workspace, API, queue, workflow demo, recherche, revue, exports et graphe vérifiés. Neo4j 5.26.32 réel, contraintes, indexation répétée, historique et persistance après redémarrage vérifiés. Conteneurs, volumes et réseau de validation supprimés. PostgreSQL a été testé séparément.
- Chrome avec API locale en mode demo. Authentification, navigation, job, recherche, revue, filtres, graphe, téléchargements JSON/CSV, historique, mobile et déconnexion réussis. Aucun test clinique ou de disponibilité des API publiques.

## Matrice actualisée

| Exigences | État | Critère restant |
|---|---|---|
| ACAD-01, 02 | PARTIAL | Acquisition reproductible et schéma documentaire commun |
| ACAD-03 | NON-COMPLIANT | Remplacement des versions obsolètes et réindexation |
| ACAD-04 | NON-COMPLIANT | Retrieval de passages et réponse citée |
| ACAD-05 à 09 | MISSING | Métriques, baseline, entraînement et comparaison |
| ACAD-10 à 12 | MISSING | Serveur, deux outils et client MCP |
| ACAD-13, 14 | MISSING | Benchmark annoté et résultats |
| ACAD-15 | PARTIAL | Limites expérimentales après mesures |
| MED-01, 02 | PARTIAL | Couverture live openFDA et RxNorm |
| MED-03 | PARTIAL | Neo4j vérifié sur références, relations pharmaceutiques à justifier |
| MED-04, 07, 09, 12 | MISSING | Qdrant, LangChain direct, sélection dynamique et reformulation |
| MED-05, 06, 11, 13 | PARTIAL | GraphRAG, fusion, vérification du contenu et abstention conditionnelle |
| MED-08, 15 | VERIFIED | Orchestration fixe et frontend FastAPI en mode demo |
| MED-10, 14 | NON-COMPLIANT | Cycle adaptatif et génération sourcée |

Aucun des cinq blocs obligatoires n’est entièrement satisfait. Voir [critères](ACADEMIC_REQUIREMENTS.md) et [priorités](ROADMAP.md).

## Dette et prochaine décision

Aucun conflit Git ouvert. La clé PostgreSQL source_record_id + effective_time peut confondre deux corrections à date identique. Une date nulle peut empêcher la jointure des mentions et la déduplication. Les commits par lots autorisent un import partiel en cas d’erreur. La déduplication locale consomme de la mémoire. Le chargement complet de RxNorm, la volumétrie FDA, les migrations et les API réelles restent à qualifier. Les scripts de revue ponctuels restent consultables dans l’historique de Rayen. Aucun corpus privé, checkpoint ou identifiant secret ajouté.

Après accord de publication uniquement, depuis la racine :

```powershell
git switch integration/medguard-academic
git status --short --branch
git push --set-upstream origin integration/medguard-academic
```

## Inventaire exact par commit

Le dernier commit documentaire ajoute docs/ACADEMIC_REQUIREMENTS.md, docs/INTEGRATION_REPORT.md et docs/ROADMAP.md.

### b3e57c5 test: restore the synthetic label fixture and narrow Git exception

- `.gitignore`
- `examples/drug-label-synthetic.json`
### 9a21cd7 fix: lock Python 3.12 tooling and stabilize CLI checks on Windows

- `.dockerignore`
- `.github/workflows/ci.yml`
- `.python-version`
- `app/services/datawork/audit_evidence_quality.py`
- `app/services/datawork/audit_interaction_candidates.py`
- `app/services/datawork/audit_interactions.py`
- `app/services/datawork/audit_labels.py`
- `app/services/datawork/check_interaction_text.py`
- `app/services/datawork/extract_evidence.py`
- `app/services/datawork/extract_interaction_candidates.py`
- `app/services/datawork/inspect_missing_identity.py`
- `app/services/datawork/inspect_unidentified_candidates.py`
- `pyproject.toml`
- `requirements.lock.txt`
- `scripts/validate_docker.py`
- `uv.lock`
### c07f99b feat: recover offline FDA passage and candidate extraction from 968c09e

- `app/services/datawork/passages.py`
### 0f92c2f feat: consolidate RxNorm lookup, normalization and offline matching from Aziz and Rayen

- `app/api/rxnorm.py`
- `app/core/util.py`
- `app/main.py`
- `app/models/rxnorm.py`
- `app/services/rxnorm_service.py`
- `app/services/terminology/medication_matcher.py`
- `app/services/terminology/rxnorm_loader.py`
- `app/tools/evidence.py`
- `tests/test_api.py`
- `tests/test_rxnorm_service.py`
### b4d5347 feat: restore opt-in PostgreSQL evidence import from 0f224f9

- `.env.example`
- `app/core/database.py`
- `app/models/evidence.py`
- `app/models/medication.py`
- `app/models/medication_mention.py`
- `app/models/medication_term.py`
- `app/services/datawork/import_to_postgres.py`
### c702e28 test: cover offline extraction, ambiguous matches and PostgreSQL round trips

- `tests/test_recovered.py`
### edd0fd7 fix: close the Windows test server process tree before fixture cleanup

- `scripts/browser_test.py`
