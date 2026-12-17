import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.evidence import EvidenceSearchRequest, get_database_session
from app.services.agentic.evidence_workflow import run_evidence_workflow
from app.services.retrieval.evidence_retriever import EvidenceDatabaseError

router = APIRouter(prefix="/analysis", tags=["Agentic evidence workflow"])
logger = logging.getLogger(__name__)


@router.post("/run")
def run_analysis_workflow(
    request: EvidenceSearchRequest,
    session: Annotated[Session | None, Depends(get_database_session)],
) -> dict:
    try:
        return run_evidence_workflow(
            session=session,
            medications=request.medications,
            query=request.query,
            limit=request.limit,
            match_all_medications=request.match_all_medications,
        )
    except EvidenceDatabaseError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except ModuleNotFoundError as error:
        if error.name and error.name.startswith("langgraph"):
            raise HTTPException(
                status_code=503,
                detail=(
                    "LangGraph is not installed in the API environment. "
                    "Activate the project environment and run "
                    '`python -m pip install -e ".[dev]"`. '
                ),
            ) from error
        logger.exception("Agent workflow dependency import failed.")
        raise
    except Exception as error:
        logger.exception("Agentic evidence workflow failed.")
        raise HTTPException(
            status_code=500,
            detail="The evidence workflow failed. Check the API server log.",
        ) from error
