# Roadmap académique

## Phase 1 | Intégration locale

La branche d’intégration a été publiée à be1e1ec. Voir [le rapport historique](INTEGRATION_REPORT.md). Le sujet personnalisé reste à confirmer.

## Phase 2 | Documents et mises à jour

[Résultats du corpus vérifié](DATA_QUALITY_REPORT.md). Les opérations documentaires suivantes sont disponibles. La préparation des annotations et les tests d’indexation réels restent à poursuivre.

1. Définir les identifiants et la politique des versions. Examiner les collisions à date identique et les dates inconnues avant toute migration.
2. Préparer un petit corpus openFDA réel avec pagination, conservation brute, manifeste, reprises et provenance.
3. Normaliser avec RxNorm, isoler les ambiguïtés et découper par section avec identifiants stables.
4. Tester import initial, réexécution, correction, suppression logique et reprise après erreur. Vérifier les versions actives et l’historique dans PostgreSQL.
5. Définir le contrat de réindexation et commencer la revue des annotations sur le corpus stabilisé. La preuve de réindexation vectorielle dépend de la phase RAG.

## Phase 2.5 | Recherche lexicale

[Reprise ciblée de Rayen et contrôles](RAYEN_INTEGRATION.md). Phase 3 soumise à approbation. Figer les passages de référence, vérifier le tokenizer BGE, consommer les événements dans une collection isolée, contrôler le filtrage actif et comparer dense, FTS puis RRF sur les mêmes annotations. Vérifier le support des citations avant toute réponse. Les métriques implémentées attendent encore un benchmark indépendant.

## Priorités suivantes

| Ordre | Livraison | Preuve de sortie |
|---|---|---|
| 3 | RAG baseline et Qdrant | Retrieval de passages, filtres, mises à jour, citations et abstention |
| 4 | Benchmark | Au moins 50 questions validées, Recall@1/3/5/10 et MRR avec calculs testés |
| 5 | Fine-tuning | Checkpoint, réindexation et comparaison contrôlée avec le modèle original |
| 6 | MCP | Client reproductible, découverte et exécution de deux outils métier |
| 7 | Bilan académique | Résultats, limites et démonstrations reproductibles selon les [critères](ACADEMIC_REQUIREMENTS.md) |
| 8 | Extensions | LangChain, Hybrid retrieval, GraphRAG avec preuves, puis LangGraph adaptatif et tests de terminaison |

Préparer les annotations dès que le corpus est stable. Le travail MCP peut avancer dès que les deux services sont testables. Pour la soutenance, montrer ingestion, RAG, fine-tuning, MCP, cycle adaptatif, abstention et benchmark. Ne présenter que des résultats effectivement obtenus.
