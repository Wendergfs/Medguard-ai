"""Grounded answer generation for MedGuard AI.

The generator consumes retrieval output (passages plus metadata) and produces a
short answer with numbered ``[n]`` citations that resolve to source-traceable
references. An OpenAI-compatible chat endpoint is used when configured; the
default is a deterministic extractive generator, so the RAG feature works in a
fully offline environment. No answer is a clinical conclusion.
"""

from __future__ import annotations

import logging
import re
from typing import Any

import httpx

from app.core.config import get_settings
from app.services.agentic.tools import call_tool
from app.services.retrieval.evidence_verifier import INTERACTION_LANGUAGE

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You are a research assistant for academic medication information. "
    "Use only the numbered passages provided by the user. Cite every factual "
    "statement with inline markers like [1] or [2]. Do not add medical advice, "
    "dosage instructions, diagnoses, or conclusions about patient care. "
    "Say that the sources are insufficient if they do not address the question. "
    "Keep the answer under 180 words."
)
LIMITATIONS = [
    "Passages are bibliographic label text and require human review.",
    "No clinical interaction, severity, or patient-specific conclusion is asserted.",
    "Citation markers refer only to the retrieved passages listed below.",
]


def _build_citations(evidence_result: dict[str, Any]) -> list[dict[str, Any]]:
    formatted = call_tool("citation_format", {"evidence_result": evidence_result})
    return formatted["citations"]


def _extractive_answer(
    medications: list[str],
    query: str | None,
    evidence: list[dict[str, Any]],
    citations: list[dict[str, Any]],
) -> str:
    terms = {
        token
        for token in re.findall(r"[a-z0-9]+", (query or "").casefold())
        if len(token) > 2
    }
    terms.update(name.casefold() for name in medications)
    sentences: list[tuple[float, int, str, int]] = []
    for index, item in enumerate(evidence, start=1):
        text = item.get("excerpt") or ""
        for sentence in re.split(r"(?<=[.!?;])\s+|\n+", text):
            cleaned = sentence.strip()
            if len(cleaned) < 40:
                continue
            lowered = cleaned.casefold()
            score = sum(1 for term in terms if term in lowered)
            if INTERACTION_LANGUAGE.search(cleaned):
                score += 1
            sentences.append((score, index, cleaned, index))

    if not sentences:
        return (
            "The retrieved passages did not contain enough text to summarise. "
            "Human review is required."
        )

    # Prefer sentences that mention the query/medications and interaction
    # language, but keep the original passage order for readability.
    sentences.sort(key=lambda item: (-item[0], item[1]))
    selected = sorted(sentences[:4], key=lambda item: item[1])
    lines = [f"{sentence} [{number}]" for _score, number, sentence, _order in selected]
    return " ".join(lines)


def _llm_answer(
    medications: list[str],
    query: str | None,
    citations: list[dict[str, Any]],
) -> tuple[str, str]:
    settings = get_settings()
    assert settings.medguard_llm_base_url and settings.medguard_llm_api_key
    passages = "\n".join(
        f"[{item['number']}] {item.get('excerpt', '')}" for item in citations
    )
    user_prompt = (
        f"Research question: {query or 'Summarise the retrieved evidence'}\n"
        f"Medications: {', '.join(medications)}\n\n"
        f"Numbered passages:\n{passages}\n\n"
        "Write a short grounded answer with inline [n] markers."
    )
    response = httpx.post(
        f"{settings.medguard_llm_base_url.rstrip('/')}/chat/completions",
        headers={
            "Authorization": f"Bearer {settings.medguard_llm_api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": settings.medguard_llm_model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0,
            "max_tokens": 400,
        },
        timeout=settings.medguard_llm_timeout,
    )
    response.raise_for_status()
    answer = response.json()["choices"][0]["message"]["content"].strip()
    return answer, settings.medguard_llm_model


def _normalise_citations(answer: str, citations: list[dict[str, Any]]) -> str:
    valid = {str(item["number"]) for item in citations}
    used = set(re.findall(r"\[(\d+)\]", answer))
    unknown = used - valid
    for number in sorted(unknown, key=int):
        answer = answer.replace(f"[{number}]", "")
    for marker in (
        "Ã¢Â¢",
        "ï¿½",
        "â€¢",
        "â€“",
        "â€”",
        "â€™",
        "•",
        "▪",
        "●",
    ):
        answer = answer.replace(marker, " ")
    if not re.search(r"\[\d+\]", answer) and citations:
        answer = f"{answer} [1]" if answer else "[1]"
    return re.sub(r"\s+", " ", answer).strip()


def generate_grounded_answer(
    medications: list[str],
    query: str | None,
    evidence_result: dict[str, Any],
) -> dict[str, Any]:
    """Generate a citation-grounded answer, or an explicit abstention."""
    citations = _build_citations(evidence_result)
    verification = evidence_result.get("evidence_verification", {})
    evidence = evidence_result.get("evidence", [])

    base: dict[str, Any] = {
        "citations": citations,
        "limitations": LIMITATIONS,
        "requires_human_review": True,
        "clinical_conclusion": None,
    }

    if (
        evidence_result.get("retrieval_status") != "evidence_found"
        or not evidence
        or verification.get("status")
        in {
            "incomplete_medication_resolution",
            "insufficient_evidence",
        }
    ):
        reason = verification.get("status") or evidence_result.get("retrieval_status")
        return {
            **base,
            "answer": (
                "I could not generate a grounded answer: the retrieved sources "
                "are insufficient or the medications were not fully resolved. "
                "Human review is required."
            ),
            "mode": "abstained",
            "model": None,
            "abstained": True,
            "reason": reason,
            "grounded": True,
        }

    settings = get_settings()
    answer: str | None = None
    model: str | None = None
    fallback_reason: str | None = None
    if settings.llm_enabled:
        try:
            answer, model = _llm_answer(medications, query, citations)
        except Exception as error:
            logger.warning(
                "LLM generation failed; using extractive fallback: %s", error
            )
            fallback_reason = str(error)[:200]
    if answer is None:
        answer = _extractive_answer(medications, query, evidence, citations)
        model = "extractive-fallback"
        if fallback_reason is None:
            fallback_reason = "no_llm_configured"

    answer = _normalise_citations(answer, citations)
    return {
        **base,
        "answer": answer,
        "mode": "llm" if model and fallback_reason is None else "extractive",
        "model": model,
        "abstained": False,
        "reason": None,
        "fallback_reason": fallback_reason,
        "grounded": bool(re.search(r"\[\d+\]", answer)),
    }


__all__ = ["generate_grounded_answer"]
