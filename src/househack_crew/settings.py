"""Load and validate buyer and market settings."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Annotated

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

Pct = Annotated[float, Field(ge=0, le=100)]


class SettingsError(Exception):
    """A settings problem the user can fix. Shown without a traceback."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a misspelled setting is an error, not silently ignored


class Loan(_Strict):
    down_payment_pct: float = Field(3.5, ge=3.5, lt=100)
    interest_rate_pct: float = Field(gt=0, lt=30)
    term_years: int = Field(30, ge=16, le=30)
    closing_cost_pct: Pct = 3.0
    prepaid_months: int = Field(3, ge=0, le=14)


class Operating(_Strict):
    vacancy_pct: Pct = 5.0
    maintenance_per_unit: float = Field(150, ge=0)
    annual_insurance: float = Field(2400, ge=0)
    annual_appreciation_pct: float = Field(2.0, ge=-20, le=20)


class ReportOptions(_Strict):
    research_top_n: int = Field(3, ge=0, le=10)
    shortlist_score: int = Field(65, ge=0, le=100)


class Buyer(_Strict):
    current_monthly_rent: float = Field(ge=0)
    max_cash: float = Field(gt=0)
    min_owner_bedrooms: int = Field(1, ge=0)
    min_price: int = Field(ge=0)
    max_price: int = Field(gt=0)
    loan: Loan
    operating: Operating = Operating()
    report: ReportOptions = ReportOptions()

    @model_validator(mode="after")
    def _price_order(self):
        if self.min_price >= self.max_price:
            raise ValueError("min_price must be lower than max_price")
        return self


class Rule(_Strict):
    text: str
    source: str


class Jurisdiction(_Strict):
    name: str
    state: str = Field(pattern=r"^[A-Z]{2}$")
    cities: list[str] | None = None
    property_tax_pct: float = Field(ge=0, le=10)
    rents_by_bedroom: dict[int, float]
    rents_basis: str
    fha_loan_limits: dict[int, int] = Field(default_factory=dict)
    rules: list[Rule] = Field(default_factory=list)

    def rent_for(self, bedrooms: int) -> float | None:
        return self.rents_by_bedroom.get(bedrooms)


class Market(_Strict):
    name: str
    checked_on: date
    search_areas: list[str] = Field(min_length=1)
    price_per_unit_bands: tuple[int, int, int]
    jurisdictions: list[Jurisdiction] = Field(min_length=1)

    def find_jurisdiction(self, state: str | None, city: str | None) -> Jurisdiction | None:
        """Look the jurisdiction up from the address. The LLM never decides it."""
        if not state:
            return None
        for j in self.jurisdictions:
            if j.state != state.upper():
                continue
            if j.cities is None or (city and city.casefold() in {c.casefold() for c in j.cities}):
                return j
        return None


def _load(path: Path, model):
    if not path.is_file():
        raise SettingsError(f"Settings file not found: {path}")
    try:
        return model.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")) or {})
    except yaml.YAMLError as e:
        raise SettingsError(f"{path} is not valid YAML: {e}") from e
    except ValidationError as e:
        lines = [f"  {'.'.join(str(x) for x in err['loc']) or 'file'}: {err['msg']}" for err in e.errors()]
        raise SettingsError(f"Problems in {path}:\n" + "\n".join(lines)) from e


def load_buyer(path: str | None = None, root: Path | None = None) -> tuple[Buyer, bool]:
    """Return the buyer settings, and whether they are only the made-up example."""
    if path:
        return _load(Path(path), Buyer), False
    root = root or Path.cwd()
    own = root / "config" / "buyer.yaml"
    if own.is_file():
        return _load(own, Buyer), False
    return _load(root / "config" / "buyer.example.yaml", Buyer), True


def load_market(name: str, root: Path | None = None) -> Market:
    """Load by file path, or by name from config/markets."""
    if name.endswith((".yaml", ".yml")):
        return _load(Path(name), Market)
    return _load((root or Path.cwd()) / "config" / "markets" / f"{name}.yaml", Market)
