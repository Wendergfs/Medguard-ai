# Contrat PostgreSQL et annotations

Le schéma PostgreSQL `corpus` isole le nouveau modèle des tables historiques de Phase 1. Les migrations SQL numérotées et transactionnelles sont appliquées sous verrou par SQLAlchemy dans migrations.py. Une seule révision suffit actuellement. Alembic ajouterait une dépendance pour un schéma autonome à historique linéaire. Réévaluer lors des migrations concurrentes. Ajouter les prochaines révisions sans éditer V1.

```mermaid
erDiagram
    documents ||--|{ versions : regroupe
    runs ||--o{ versions : collecte
    runs ||--o{ observations : observe
    observations }o--|| versions : classe
    versions ||--|{ passages : contient
    versions ||--o{ mentions : decrit
    medications o|--o{ mentions : normalise
    medications ||--o{ terms : rassemble
    runs ||--o{ errors : journalise
    runs ||--o{ events : publie
    passages ||--o{ events : concerne
```

| Table | Dictionnaire |
|---|---|
| documents | doc interne stable, set_id FDA nullable |
| versions | vid interne, doc, rid initial, label = id FDA source, revision = version FDA, effective = effective_time brut nullable, content = hash canonique, active |
| versions.meta | generic_name, brand_name, substance_name, manufacturer_name, rxcui sous forme de listes ou null |
| versions | url de consultation, raw_path relatif, raw_sha de la page, ordinal dans results, retrieved en UTC |
| passages | pid stable, vid, section, paragraph (index original), first_word inclus, last_word exclu, body, checksum et active |
| medications, terms | ingrédient identifié par rxcui et nom canonique, liens vers les termes sources |
| mentions | vid, term, status, rxcui nullable. Une mention de métadonnée par nom et version |
| runs | rid, corpus_version et manifeste JSONB. L’archive fichier contient également la fin d’exécution CLI |
| observations | rid, vid, state et nombre de passages désactivés retired |
| errors | rid, location et reason des erreurs de traitement. Les erreurs réseau sont dans le manifeste |
| events | seq, rid, pid et action pour un consommateur futur |

Les ingrédients textuels de active_ingredient sont conservés comme passages. Les informations manquantes restent nulles. Les paragraphes source sont accessibles par raw_path → results[ordinal] → section[paragraph]. Pour une chaîne isolée, paragraph vaut zéro.

## Annotation future

| Champ | Type et règle |
|---|---|
| question_id, question, category | chaînes non vides, identifiant unique |
| medication_ids | liste d’identifiants vérifiés |
| relevant_document_ids | liste de doc logiques |
| relevant_passage_ids | liste de pid explicitement validés dans le snapshot |
| reference_answer | texte sourcé ou null si abstention |
| source_urls | liste des URL de provenance |
| corpus_version | version du manifeste figé |
| validation_status | unreviewed, reviewed ou rejected |
| expected_abstention | booléen |

Grouper les exemples par doc et set_id, puis contrôler les chevauchements par hash et par ingrédient avant séparation train/validation/test. Inclure toutes les versions apparentées dans un seul groupe. Aucune question d’évaluation n’est créée par cette phase.
