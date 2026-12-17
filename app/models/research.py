import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ResearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    names: list[str] = Field(min_length=1, max_length=3)
    research_only: Literal[True]

    @field_validator("names")
    @classmethod
    def clean_names(cls, values: list[str]) -> list[str]:
        names: list[str] = []
        for value in values:
            name = " ".join(value.split())
            if not re.fullmatch(r"[A-Za-z][A-Za-z .()/'-]{1,79}", name):
                raise ValueError("Enter public ingredient or brand names only.")
            if name.casefold() not in {x.casefold() for x in names}:
                names.append(name)
        return names


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=120)


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reference_key: str = Field(min_length=1, max_length=128)
    decision: Literal["unreviewed", "include", "exclude"]
