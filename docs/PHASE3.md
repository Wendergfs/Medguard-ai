# Phase 3 — audit initial

Après git status --short --branch, git fetch --all, git branch -avv et git log --all --graph --oneline --decorate -40, références conformes. main 36f2106, dev-aziz 0cd0f7b, dev-selim cc8e71b, dev-rayen 76b073d, integration/medguard-academic be1e1ec, feature/document-ingestion 1e6583d, integration/rayen-retrieval-adaptation 16b53c4. git switch integration/rayen-retrieval-adaptation puis git switch -c feature/hybrid-rag. PostgreSQL 16 isolé, 63 tests en 7,54 s.

Windows 11 Pro, i5-1235U, Iris Xe et MX550 2048 Mio, RAM visible 16495096 Kio dont 1124356 libres, D libre 212543959040 octets. Docker Linux 12 CPU et 8188510208 octets. Python 3.12.0, uv. Hugging Face accessible en HTTPS. BGE quantifié CPU pour limiter la mémoire. Qdrant existant sur 6333 à isoler.

Rayen 399bca9 dans app/services/retrieval/ fournit index_evidence_vectors.py et qdrant_store.py (UUID5, points cosinus, BGE), evidence_retriever.py (RRF). Conserver les idées et opérations compatibles avec les PID PostgreSQL, remplacer le découpage en mots. À 76b073d, app/services/rag/generator.py ajoute des références artificiellement et le contrôle lexical de evidence_verifier.py ne garantit pas le support. Préférer une sélection extractive contrôlée.
