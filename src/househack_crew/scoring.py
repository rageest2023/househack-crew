"""A 100-point score. Facts nobody has confirmed are left out instead of guessed."""

from __future__ import annotations

from dataclasses import dataclass, field

from .finance import Analysis
from .settings import Buyer, Market

WEIGHTS = {
    "rent coverage": 30,
    "monthly savings": 20,
    "cash needed": 20,
    "price per unit": 15,
    "unit count": 5,
    "walkability": 10,
}


@dataclass
class Score:
    total: int
    completeness_pct: int
    points: dict[str, int] = field(default_factory=dict)
    recommendation: str = "INVESTIGATE"
    reasons: list[str] = field(default_factory=list)


def _band(value: float, bands: list[tuple[float, int]], otherwise: int = 0) -> int:
    """Points for the first threshold that `value` reaches, highest threshold first."""
    return next((pts for floor, pts in bands if value >= floor), otherwise)


def score(a: Analysis, buyer: Buyer, market: Market, walk_score: int | None = None) -> Score:
    pts: dict[str, int] = {}
    pts["rent coverage"] = _band(a.rent_coverage_pct, [(100, 30), (80, 24), (60, 17), (40, 9)])
    base = buyer.current_monthly_rent or 1
    pts["monthly savings"] = _band(a.monthly_savings / base * 100, [(75, 20), (50, 16), (25, 11), (0, 5)])
    pts["cash needed"] = _band(1 - a.total_cash_needed / buyer.max_cash, [(0.30, 20), (0.10, 14), (0, 8)])
    per_unit = a.price / a.units
    low, mid, high = market.price_per_unit_bands
    pts["price per unit"] = 15 if per_unit <= low else 12 if per_unit <= mid else 8 if per_unit <= high else 3
    pts["unit count"] = {2: 2, 3: 4, 4: 5}[a.units]
    if walk_score is not None:
        pts["walkability"] = _band(walk_score, [(90, 10), (70, 8), (50, 5)], otherwise=2)

    available = sum(WEIGHTS[k] for k in pts)
    result = Score(total=round(sum(pts.values()) / available * 100), completeness_pct=available, points=pts)

    failed = []
    if not a.within_cash:
        failed.append(f"Needs ${a.total_cash_needed:,.0f} in cash, over your ${buyer.max_cash:,.0f} limit")
    if not a.cheaper_than_renting:
        failed.append(f"Costs ${-a.monthly_savings:,.0f} a month more than your current rent")
    if a.self_sufficient is False:
        failed.append("Fails the FHA self-sufficiency test at these rents")
    if a.within_loan_limit is False:
        failed.append("Loan is above the FHA limit for this area")

    if failed:
        result.recommendation, result.reasons = "SKIP", failed
    elif result.total >= buyer.report.shortlist_score:
        result.recommendation = "SHORTLIST"
        result.reasons = ["Clears every check at the assumed rents"]
    else:
        result.reasons = [f"Clears every check but scores below {buyer.report.shortlist_score}"]
    return result
