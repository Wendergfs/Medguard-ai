from __future__ import annotations

import logging
from collections import defaultdict
from hashlib import sha256
from urllib.parse import quote

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.services.retrieval.evidence_verifier import verify_evidence
from app.services.retrieval.qdrant_store import search_passages

MAX_MEDICATIONS = 10
DEFAULT_LIMIT = 10
MAX_LIMIT = 50
MAX_QUERY_LENGTH = 300
EXCERPT_LENGTH = 1200
logger = logging.getLogger(__name__)


class EvidenceDatabaseError(RuntimeError):
    """Raised when the evidence database cannot serve a search."""


def _make_excerpt(source_text: str, query: str | None) -> str:
    if not query:
        return source_text[:EXCERPT_LENGTH]

    position = source_text.casefold().find(query.casefold())
    if position < 0:
        return source_text[:EXCERPT_LENGTH]

    start = max(0, position - EXCERPT_LENGTH // 3)
    end = min(len(source_text), start + EXCERPT_LENGTH)
    excerpt = source_text[start:end]
    if start:
        excerpt = "..." + excerpt
    if end < len(source_text):
        excerpt += "..."
    return excerpt


def _fda_label_url(source_record_id: str) -> str:
    encoded_id = quote(source_record_id, safe="")
    return f"https://api.fda.gov/drug/label.json?search=id%3A%22{encoded_id}%22"


def _content_fingerprint(source_text: str) -> str:
    normalized = source_text.casefold()
    for marker in ("•", "▪", "●", "Ã¢Â¢"):
        normalized = normalized.replace(marker.casefold(), " ")
    normalized = " ".join(normalized.split())
    return sha256(normalized.encode("utf-8")).hexdigest()


def search_evidence(
    session: Session,
    medications: list[str],
    query: str | None = None,
    limit: int = DEFAULT_LIMIT,
    match_all_medications: bool = False,
) -> dict:
    """Retrieve FDA interaction passages linked to RxNorm medication terms."""
    # Keep model imports local so the FastAPI health endpoints can load even
    # when DATABASE_URL has not been configured yet.
    from app.models import EvidencePassage, Medication, MedicationMention
    from app.models.medication_term import MedicationTerm

    normalized_inputs = []
    seen_inputs = set()
    for medication in medications:
        cleaned = medication.strip()
        normalized = cleaned.casefold()
        if normalized and normalized not in seen_inputs:
            normalized_inputs.append(cleaned)
            seen_inputs.add(normalized)

    try:
        term_rows = session.execute(
            select(
                MedicationTerm.name,
                MedicationTerm.term_type,
                Medication.rxcui,
                Medication.preferred_name,
            )
            .join(Medication, Medication.rxcui == MedicationTerm.rxcui)
            .where(
                func.lower(func.trim(MedicationTerm.name)).in_(
                    [value.lower() for value in normalized_inputs]
                )
            )
        ).all()
    except SQLAlchemyError as error:
        logger.exception("Medication term lookup failed.")
        raise EvidenceDatabaseError(
            "Medication terms could not be resolved from the database."
        ) from error

    candidates_by_input: dict[str, dict[str, dict]] = defaultdict(dict)
    names_by_rxcui: dict[str, str] = {}
    for term_name, term_type, rxcui, preferred_name in term_rows:
        normalized = term_name.strip().casefold()
        names_by_rxcui[str(rxcui)] = preferred_name
        candidates_by_input[normalized][str(rxcui)] = {
            "rxcui": str(rxcui),
            "preferred_name": preferred_name,
            "matched_term": term_name,
            "term_type": term_type,
        }

    medication_results = []
    medication_groups: list[set[str]] = []
    all_rxcuis: set[str] = set()
    for medication in normalized_inputs:
        candidates = list(candidates_by_input.get(medication.casefold(), {}).values())
        candidates.sort(
            key=lambda item: (
                item["preferred_name"].casefold(),
                item["rxcui"],
            )
        )
        medication_results.append(
            {
                "input": medication,
                "status": "resolved" if candidates else "unresolved",
                "candidates": candidates,
            }
        )
        rxcuis = {candidate["rxcui"] for candidate in candidates}
        if rxcuis:
            medication_groups.append(rxcuis)
            all_rxcuis.update(rxcuis)

    response = {
        "query": query,
        "match_all_medications": match_all_medications,
        "resolved_medications": medication_results,
        "evidence": [],
        "retrieval_status": "no_resolved_medications",
        "retrieval_metadata": {
            "mode": "lexical",
            "vector_status": "not_requested",
            "lexical_candidates": 0,
            "vector_candidates": 0,
            "fusion": None,
        },
    }
    if not all_rxcuis:
        verification, _ = verify_evidence(medication_results, [])
        response["evidence_verification"] = verification
        return response
    if match_all_medications and any(
        result["status"] == "unresolved" for result in medication_results
    ):
        response["retrieval_status"] = "unresolved_medication_input"
        verification, _ = verify_evidence(medication_results, [])
        response["evidence_verification"] = verification
        return response

    matched_rxcuis = func.array_agg(func.distinct(MedicationMention.rxcui)).label(
        "matched_rxcuis"
    )
    base_statement = (
        select(EvidencePassage, matched_rxcuis)
        .join(
            MedicationMention,
            MedicationMention.passage_id == EvidencePassage.id,
        )
        .where(MedicationMention.rxcui.in_(sorted(all_rxcuis)))
        .group_by(EvidencePassage.id)
    )

    if match_all_medications:
        for rxcui_group in medication_groups:
            has_medication = (
                select(MedicationMention.id)
                .where(
                    MedicationMention.passage_id == EvidencePassage.id,
                    MedicationMention.rxcui.in_(sorted(rxcui_group)),
                )
                .correlate(EvidencePassage)
                .exists()
            )
            base_statement = base_statement.where(has_medication)

    lexical_statement = base_statement
    if query:
        ts_vector = func.to_tsvector("english", EvidencePassage.source_text)
        ts_query = func.websearch_to_tsquery("english", query)
        lexical_rank = func.ts_rank_cd(ts_vector, ts_query)
        lexical_statement = lexical_statement.where(ts_vector.op("@@")(ts_query))
        lexical_statement = lexical_statement.add_columns(lexical_rank.label("rank"))
        lexical_statement = lexical_statement.order_by(
            lexical_rank.desc(),
            EvidencePassage.effective_time.desc().nullslast(),
            EvidencePassage.id,
        )
    else:
        lexical_statement = lexical_statement.order_by(
            EvidencePassage.effective_time.desc().nullslast(),
            EvidencePassage.id,
        )

    # Fetch extra candidates so duplicate label versions do not consume the
    # final result limit.
    lexical_statement = lexical_statement.limit(min(limit * 10, MAX_LIMIT * 10))

    try:
        lexical_rows = session.execute(lexical_statement).all()
    except SQLAlchemyError as error:
        logger.exception("Evidence passage query failed.")
        raise EvidenceDatabaseError(
            "The evidence search could not be completed. Check the database "
            "connection and schema."
        ) from error

    rows_by_id = {row[0].id: row for row in lexical_rows}
    lexical_ranks = {row[0].id: rank for rank, row in enumerate(lexical_rows, start=1)}
    vector_ranks: dict[int, int] = {}
    vector_status = "not_requested"

    if query:
        try:
            vector_hits, vector_status = search_passages(
                query=query,
                medication_rxcui_groups=medication_groups,
                match_all_medications=match_all_medications,
                limit=limit,
            )
        except Exception:
            logger.exception("Qdrant semantic retrieval failed; using lexical results.")
            vector_hits = []
            vector_status = "unavailable"

        vector_ids = [passage_id for passage_id, _score in vector_hits]
        if vector_ids:
            vector_statement = (
                base_statement.where(EvidencePassage.id.in_(vector_ids))
                .order_by(None)
                .limit(len(vector_ids))
            )
            try:
                vector_rows = session.execute(vector_statement).all()
            except SQLAlchemyError as error:
                logger.exception(
                    "Could not validate Qdrant passage IDs against PostgreSQL."
                )
                raise EvidenceDatabaseError(
                    "Vector results could not be checked against the evidence database."
                ) from error

            vector_rows_by_id = {row[0].id: row for row in vector_rows}
            valid_vector_ids = [
                passage_id
                for passage_id in vector_ids
                if passage_id in vector_rows_by_id
            ]
            for rank, passage_id in enumerate(valid_vector_ids, start=1):
                vector_ranks[passage_id] = rank
                rows_by_id.setdefault(
                    passage_id,
                    vector_rows_by_id[passage_id],
                )

    retrieval_rows = list(rows_by_id.values())
    if query:
        rrf_k = 60
        fused_scores = {
            passage_id: (
                1 / (rrf_k + lexical_ranks[passage_id])
                if passage_id in lexical_ranks
                else 0.0
            )
            + (
                1 / (rrf_k + vector_ranks[passage_id])
                if passage_id in vector_ranks
                else 0.0
            )
            for passage_id in rows_by_id
        }
        retrieval_rows.sort(
            key=lambda row: (
                row[0].effective_time or "",
                row[0].id,
            ),
            reverse=True,
        )
        retrieval_rows.sort(
            key=lambda row: fused_scores[row[0].id],
            reverse=True,
        )
        retrieval_mode = "hybrid_rrf" if vector_ranks else "lexical_fallback"
    else:
        fused_scores = {}
        retrieval_rows.sort(
            key=lambda row: (
                row[0].effective_time or "",
                row[0].id,
            ),
            reverse=True,
        )
        retrieval_mode = "lexical"

    response["retrieval_metadata"] = {
        "mode": retrieval_mode,
        "vector_status": vector_status,
        "lexical_candidates": len(lexical_rows),
        "vector_candidates": len(vector_ranks),
        "fusion": "reciprocal_rank_fusion" if query and vector_ranks else None,
    }

    seen_passages: dict[str, int] = {}
    verification_inputs = []
    for row in retrieval_rows:
        passage = row[0]
        passage_rxcuis = row[1] or []
        score = fused_scores.get(passage.id) if query else None
        metadata = passage.source_metadata or {}
        fingerprint = _content_fingerprint(passage.source_text)
        source_version = {
            "source_record_id": passage.source_record_id,
            "citation_url": _fda_label_url(passage.source_record_id),
            "effective_time": passage.effective_time,
            "version": passage.version,
        }

        if fingerprint in seen_passages:
            response["evidence"][seen_passages[fingerprint]][
                "other_source_versions"
            ].append(source_version)
            continue

        verification_inputs.append(
            {
                "source_record_id": passage.source_record_id,
                "citation_url": _fda_label_url(passage.source_record_id),
                "extraction_status": passage.extraction_status,
                "source_text": passage.source_text,
            }
        )
        seen_passages[fingerprint] = len(response["evidence"])
        response["evidence"].append(
            {
                "source": "openFDA drug label",
                **source_version,
                "extraction_status": passage.extraction_status,
                "matched_medications": [
                    {
                        "rxcui": str(rxcui),
                        "preferred_name": names_by_rxcui.get(str(rxcui)),
                    }
                    for rxcui in sorted(passage_rxcuis)
                ],
                "matched_class_terms": metadata.get("matched_class_terms", []),
                "source_brand_names": metadata.get("brand_name", []),
                "source_generic_names": metadata.get("generic_name", []),
                "excerpt": _make_excerpt(passage.source_text, query),
                "rank_score": score,
                "lexical_rank": lexical_ranks.get(passage.id),
                "vector_rank": vector_ranks.get(passage.id),
                "other_source_versions": [],
            }
        )

        if len(response["evidence"]) >= limit:
            break

    response["retrieval_status"] = (
        "evidence_found" if retrieval_rows else "no_evidence_found"
    )
    verification, passage_verifications = verify_evidence(
        medication_results,
        verification_inputs,
    )
    response["evidence_verification"] = verification
    for item, passage_verification in zip(
        response["evidence"],
        passage_verifications,
        strict=True,
    ):
        item["verification"] = passage_verification
    return response
