# Exécuter l’ingestion sous PowerShell

Prototype académique de recherche documentaire, sans validation clinique. Ne fournir aucune donnée patient. L’application V4 et son Compose restent indépendants. Le CLI utilise Python 3.12, uv et PostgreSQL 16. [Sources](DATA_SOURCES.md) · [Schéma](DATA_SCHEMA.md) · [Versions](DATA_VERSIONING.md) · [Résultats](DATA_QUALITY_REPORT.md)

```mermaid
flowchart LR
    A[Profil ou noms] --> B[openFDA paginé]
    B --> C[Pages JSON et manifeste SHA-256]
    C --> D[Validation et sections]
    D --> E[Passages et offsets]
    D --> F[RxNorm et cache]
    E --> G[Transaction PostgreSQL]
    F --> G
    G --> H[Historique et événements]
    G --> I[Rapport qualité]
    C --> J[Validation indépendante]
    G --> J
```

## Installation locale

Depuis la racine dans PowerShell. Le fichier de configuration local est ignoré. Conserver ce fichier avec le volume PostgreSQL. Un mot de passe différent ne réinitialise pas une base déjà initialisée. Si une .venv 3.14 doit être conservée, définir UV_PROJECT_ENVIRONMENT vers un autre dossier avant uv sync.

```powershell
uv sync --locked --extra dev
if (!(Test-Path data/.env.corpus)) {
    uv run --locked python -c "import secrets,pathlib; pathlib.Path('data/.env.corpus').write_text('POSTGRES_PASSWORD='+secrets.token_hex(32))"
}
$dc = @('compose','-p','medguard-corpus','--env-file','data/.env.corpus','-f','compose.ingestion.yaml')
docker @dc config --quiet
docker @dc up -d --wait postgres
$pw = (Get-Content data/.env.corpus | Select-String '^POSTGRES_PASSWORD=').Line.Split('=')[1]
$env:DATABASE_URL = "postgresql://postgres:$pw@127.0.0.1:55432/medguard"
uv run --locked python -m app.ingestion migrate
uv run --locked python -m app.ingestion ingest --profile smoke --limit 2 --page-size 1
```

Le port local par défaut est 55432. Si PG_LOCAL_PORT est modifié, adapter DATABASE_URL. Avec un serveur PostgreSQL externe, exporter directement DATABASE_URL et exécuter migrate. OPENFDA_API_KEY est facultative. Ne jamais versionner les journaux privés, données ou clés.

## Commandes

Récupérer le rid affiché au démarrage. Le bloc suivant est reproductible sur la machine de validation. Sur un nouveau poste, remplacer la valeur par le rid local.

```powershell
$rid = '13eb2279580243bba19889190a461d6d'
uv run --locked python -m app.ingestion validate --run $rid
uv run --locked python -m app.ingestion report --run $rid
uv run --locked python -m app.ingestion replay --run $rid
uv run --locked python -m app.ingestion ingest --profile development
uv run --locked python -m app.ingestion ingest --profile academic
uv run --locked python -m app.ingestion update --profile smoke --limit 2 --page-size 1
```

- collect archive les réponses, sans base requise. process --run RID traite un téléchargement complet. ingest enchaîne ces opérations. update démarre une nouvelle collecte avec la même logique incrémentale. Réutiliser les mêmes paramètres de sélection.
- Reprise après interruption avec `uv run --locked python -m app.ingestion ingest --run $rid`. Le manifeste impose les paramètres initiaux. Ne pas lancer deux reprises simultanées du même rid. Les pages validées sont réutilisées. Une page corrompue interrompt la lecture. Restaurer une copie intacte ou lancer une nouvelle collecte.
- replay --run RID attribue un nouveau rid au snapshot et au cache conservés. validate vérifie les empreintes, la version, le texte et les offsets par rapport aux pages et aux lignes PostgreSQL. Garder aussi les archives des premiers imports des versions partagées.
- Exemple personnalisé : `uv run --locked python -m app.ingestion collect --names warfarin "metformin hydrochloride" --limit 4 --page-size 2 --timeout 25 --retries 3 --size 420 --overlap 60 --root data`. Garder la même racine par base. Les données hors data/ doivent rester hors Git.
- Les profils concernent les noms recherchés, pas le nombre garanti d’ingrédients. Les quotas et la sélection sont décrits dans DATA_SOURCES.md.

## Docker

Réutiliser le tableau $dc défini ci-dessus. Le montage ./data:/app/data doit être accessible à l’utilisateur du conteneur (UID 10001 sous Linux). Sur Windows, autoriser le partage du répertoire de travail avec Docker Desktop.

```powershell
docker @dc build ingestion
docker @dc run --rm ingestion migrate
docker @dc run --rm ingestion ingest --profile smoke --limit 2 --page-size 1
docker @dc run --rm ingestion validate --run $rid
docker @dc run --rm ingestion replay --run $rid
docker @dc run --rm ingestion report --run $rid
```

Les sous-commandes sont identiques. Utiliser le rid affiché pour le nouveau snapshot. Arrêt facultatif par `docker @dc stop postgres`. Les pages sous data/raw/openfda/RID, les manifestes sous data/manifests et les rapports sous data/reports persistent sur l’hôte. Le volume corpus_db conserve PostgreSQL.

## Découpage

La première inspection a trouvé 820 mots dans un champ drug_interactions et 155 dans boxed_warning. Le découpage initial utilise des mots séparés par des espaces, sans tokenizer de modèle. Maximum 420, overlap 60. Chaque élément du tableau source commence un paragraphe indépendant. Les espaces sont uniformisés sans retrait des unités, nombres, négations ou ponctuation. Une fin de phrase est privilégiée dans la deuxième moitié de la fenêtre. À défaut la coupure est mécanique. Le contexte complet reste nécessaire avant utilisation médicale. Les textes répétés à des positions différentes sont comptés et conservés pour leur provenance.

## Vérification

```powershell
uv run --locked --extra dev pytest -q
uv run --locked --extra dev ruff check .
uv run --locked --extra dev ruff format --check .
uv run --locked --extra dev mypy app --ignore-missing-imports
```

Les tests PostgreSQL demandent MEDGUARD_TEST_DATABASE_URL vers une base jetable distincte. Ne jamais utiliser la base réelle pour cette variable. Les tests écrivent des fixtures et simulent une altération. Le test réel séparé consiste à lancer ingest, validate, replay et à comparer les compteurs des deux rapports. Pour une comparaison identique entre chercheurs, partager les snapshots et leurs manifestes par un canal autorisé, sans partager les secrets.
