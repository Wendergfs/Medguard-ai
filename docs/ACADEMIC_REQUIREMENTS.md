# MedGuard AI | Critères de réception académique

Le sujet personnalisé reste à confirmer auprès du professeur. Le prototype fournit de l’information documentaire. Il ne prescrit aucun traitement, ne modifie aucune dose et ne déduit jamais la sécurité d’une absence de preuve. Les fixtures synthétiques servent uniquement aux tests logiciels.

## A. Ingestion avec métadonnées et mises à jour

État de Phase 2 sur les [échantillons réels](DATA_QUALITY_REPORT.md) et les tests PostgreSQL isolés :

| ID | Décision | Preuve et périmètre |
|---|---|---|
| ACAD-01 | VERIFIED | Pagination smoke, trois profils, archives, extraction et persistance. Aucune prétention d’exhaustivité |
| ACAD-02 | VERIFIED | Métadonnées nullables, provenance et offsets contrôlés par validate. Les ambiguïtés restent explicites |
| ACAD-03 | VERIFIED pour le cycle PostgreSQL | Replay sans doublons, tests isolés de correction, historique et événements. Réindexation vectorielle effective en attente de Phase 3 |

Les critères de bout en bout incluant le futur index ne sont pas clos. ACAD-04 à ACAD-14 restent ouverts et ACAD-15 partiel.

- ACAD-01. Démontrer une acquisition paginée, le stockage brut, le nettoyage, la normalisation, la déduplication et le découpage par section. Conserver un manifeste reproductible et les erreurs de traitement.
- ACAD-02. Pour chaque passage, tracer document_id, label_id, set_id, medication_name, generic_name, brand_name, rxcui, active_ingredient, section, source, source_url, effective_date, retrieval_date, document_version, chunk_id et content_hash. Expliciter les valeurs absentes.
- ACAD-03. Rejouer un lot identique sans doublon, puis modifier un document. Vérifier la réindexation des passages affectés, la conservation de l’historique et le retrait des versions obsolètes du retrieval actif.

## B. RAG et évaluation du retrieval

[Phase 2.5](RAYEN_INTEGRATION.md) : ACAD-04 PARTIAL (FTS vérifié, aucune génération), ACAD-05 et 06 PARTIAL (calculs testés, aucune mesure held-out), ACAD-07 à 14 MISSING dans cette branche et ACAD-15 PARTIAL. Les neuf contrôles réels et les fixtures synthétiques ne comptent pas pour les 50 questions. ACAD-01 à 03 inchangés.

- ACAD-04. Montrer une question, les passages classés, leurs scores et sources, puis une réponse dont les affirmations renvoient aux passages ou une abstention motivée.
- ACAD-05. Pour k dans {1,3,5,10}, calculer Recall@k = |R ∩ top-k| / |R| sur des identifiants stables et dédupliqués. R désigne les passages pertinents annotés. Calculer la moyenne par question répondable. Séparer les résultats documentaires et ceux par passage.
- ACAD-06. Calculer MRR comme moyenne de 1/rang du premier pertinent, avec zéro en cas d’échec. Indiquer la profondeur, y compris MRR@k en cas de troncature. Tester les doublons, les échecs et les pertinences multiples.
- Pour R vide, exclure explicitement la question des moyennes de retrieval et publier séparément les effectifs et résultats d’abstention. Geler corpus et questions de test pour toutes les comparaisons.

## C. Expérience réelle de fine-tuning

- ACAD-07. Documenter modèle et révision, paires question–passage sourcées, contrôle des positifs et faux négatifs, splits train/validation/test groupés par label ou médicament et contrôle des quasi-doublons. Entraîner réellement, conserver configuration, seed, logs et checkpoint. Sélectionner les hyperparamètres sur validation uniquement.
- ACAD-08. Évaluer le modèle original sur le test figé et conserver les rankings.
- ACAD-09. Réindexer le même corpus avec le checkpoint. Comparer les quatre Recall@k et MRR à paramètres de retrieval, filtres et passages constants. Rapporter les écarts, même négatifs, les erreurs, la durée, la latence et la taille du modèle.

## D. Model Context Protocol

- ACAD-10. Démarrer un véritable serveur MCP avec transport et SDK documentés. Prouver initialisation et découverte des schémas.
- ACAD-11. Exposer au moins deux outils fonctionnels réutilisant les services métier. Candidats retenus pour étude : `normalize_medication` et `search_drug_labels`. Tester validation, erreurs, réponses structurées et provenance.
- ACAD-12. Fournir une commande client reproductible qui découvre les outils, appelle les deux et affiche les résultats. Conserver une trace du protocole.

## E. Dataset, résultats et limites

- ACAD-13. Minimum de 50 questions, objectif de 100 avec au moins 50 réservées au test final. Exclure le test du fine-tuning. Inclure interactions, contre-indications, avertissements, facteurs de risque, normalisation, insuffisances et contradictions.
- Chaque annotation contient question_id, question, category, medication_ids, relevant_document_ids, relevant_passage_ids, reference_answer, source_urls, expected_abstention et validation_status. Vérifier les passages et réponses contre les documents réels. Documenter revue, désaccords, distribution, split et version du corpus.
- ACAD-14. Publier résultats bruts et agrégés, erreurs, abstentions et commandes de reproduction.
- ACAD-15. Documenter couverture, biais, ambiguïtés, limites des annotations et de la généralisation, indisponibilité des sources et absence de validation clinique.

Les technologies retenues par l’équipe, dont Qdrant, Neo4j, LangChain et LangGraph, servent ces objectifs. Leur présence seule ne valide aucun critère.

## Mise à jour de Phase 3

Ce bilan remplace les états historiques ci-dessus pour la branche feature/hybrid-rag. Voir le [rapport et les commandes](PHASE3.md), le [jeu de développement](../examples/dev3.json) et les [résultats RRF](../examples/dev3_hybrid_rrf.json).

| Exigence | Statut à la fin de la Phase 3 | Preuve et limite |
|---|---|---|
| 1. Ingestion et mises à jour | Vérifiée sur le périmètre testé | ACAD-01 à 03, 110 documents, rejeu sans changement, remplacement et désactivation sur corpus isolé |
| 2. RAG, Recall et MRR | Démontré en développement | ACAD-04 à 06, réponse extractive citée, abstention, Recall@5 hybride 1,000 et MRR@10 0,824 sur 17 positifs. Évaluation indépendante attendue |
| 3. Fine-tuning comparatif | Ouvert | BGE original figé. Aucun entraînement |
| 4. Deux outils MCP et client | Ouvert | Aucune démonstration MCP dans cette phase |
| 5. Au moins 50 questions et limites | Partiel | ACAD-13 à 15, 19 questions de développement exclues du test final, classements et limites publiables |
