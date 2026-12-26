"""Data passed between pipeline steps."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class SearchResult(BaseModel):
    id: int
    title: str = ""
    snippet: str = ""
    url: str = ""

    @property
    def text(self) -> str:
        return f"{self.title}\n{self.snippet}"


class ExtractedListing(BaseModel):
    """What the LLM claims it read. Nothing here is trusted until verify.py has checked it."""

    model_config = ConfigDict(extra="ignore")

    result_id: int
    address: str
    city: str | None = None
    state: str | None = None
    zip: str | None = None
    price: float
    status: Literal["active", "pending", "sold", "unknown"] = "unknown"
    units: int | None = None
    units_quote: str | None = None
    bedrooms_per_unit: list[int] | None = None
    bedrooms_quote: str | None = None
    stated_total_rent: float | None = None
    rent_quote: str | None = None


class ExtractedListings(BaseModel):
    listings: list[ExtractedListing] = Field(default_factory=list)


class Listing(BaseModel):
    """A listing whose key facts were found in the search result it came from."""

    address: str
    city: str | None = None
    state: str | None = None
    zip: str | None = None
    price: int
    units: int | None = None
    bedrooms_per_unit: list[int] | None = None
    stated_total_rent: float | None = None
    status: Literal["active", "unknown"] = "unknown"
    url: str = ""
    notes: list[str] = Field(default_factory=list)


class Fact(BaseModel):
    model_config = ConfigDict(extra="ignore")

    text: str
    result_id: int
    url: str = ""


class Research(BaseModel):
    model_config = ConfigDict(extra="ignore")

    walk_score: int | None = None
    walk_score_result_id: int | None = None
    facts: list[Fact] = Field(default_factory=list)


class Commentary(BaseModel):
    model_config = ConfigDict(extra="ignore")

    comments: dict[str, str] = Field(default_factory=dict)
