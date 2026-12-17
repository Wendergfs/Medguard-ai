"""Canonical lexical search adapted from Rayen 399bca9, without legacy IDs."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Hit(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=False)
    pid: str = Field(min_length=1)
    doc: str = Field(min_length=1)
    vid: str = Field(min_length=1)
    body: str = Field(min_length=1)
    url: str = Field(min_length=1)
    section: str
    ingredient_rxcuis: tuple[str, ...]
    label_rxcuis: tuple[str, ...]
    checksum: str
    active: Literal[True]
    method: Literal["postgres_fts"]
    score: float = Field(ge=0, allow_inf_nan=False)
    corpus_version: str


class SearchResult(BaseModel):
    source: Literal["corpus.postgresql"] = "corpus.postgresql"
    resolution: Literal[
        "unfiltered", "resolved", "ambiguous", "unresolved", "needs_ingredient_review"
    ]
    hits: list[Hit]
