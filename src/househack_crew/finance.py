"""FHA house-hack maths. Plain Python: no LLM ever calculates a number in this project."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from .settings import Buyer, Jurisdiction

UPFRONT_MIP_PCT = 1.75
MIP_LOAN_THRESHOLD = 726_200  # base loan amount above which FHA charges a higher annual premium


def annual_mip_pct(base_loan: float, ltv_pct: float) -> float:
    """Annual FHA mortgage insurance for loans longer than 15 years."""
    rate = 0.55 if ltv_pct > 95 else 0.50
    return rate + (0.20 if base_loan > MIP_LOAN_THRESHOLD else 0)


def monthly_payment(loan: float, annual_rate_pct: float, years: int) -> float:
    r, n = annual_rate_pct / 1200, years * 12
    return loan / n if r == 0 else loan * r / (1 - (1 + r) ** -n)


def balance_after(loan: float, annual_rate_pct: float, years: int, months: int) -> float:
    r = annual_rate_pct / 1200
    payment = monthly_payment(loan, annual_rate_pct, years)
    if r == 0:
        return loan - payment * months
    return loan * (1 + r) ** months - payment * ((1 + r) ** months - 1) / r


@dataclass
class Analysis:
    price: int
    units: int
    unit_rents: list[float]
    owner_unit_rent: float
    base_loan: float
    # monthly
    principal_interest: float
    property_tax: float
    insurance: float
    mortgage_insurance: float
    housing_payment: float
    rental_income: float
    maintenance: float
    net_monthly_cost: float
    monthly_savings: float
    rent_coverage_pct: float
    # cash
    down_payment: float
    closing_costs: float
    prepaids: float
    reserves: float
    total_cash_needed: float
    # investment view
    cap_rate_pct: float
    five_year_equity: float
    # checks: True passes, False fails, None could not be checked or does not apply
    within_cash: bool
    cheaper_than_renting: bool
    self_sufficient: bool | None
    within_loan_limit: bool | None

    def to_dict(self) -> dict:
        return {k: round(v, 2) if isinstance(v, float) else v for k, v in asdict(self).items()}


def analyze(
    price: int,
    unit_rents: list[float],
    buyer: Buyer,
    place: Jurisdiction,
    owner_unit: int | None = None,
) -> Analysis:
    """Model a purchase. `unit_rents` has one market rent per unit, including the owner's unit."""
    units = len(unit_rents)
    if units not in (2, 3, 4):
        raise ValueError("FHA house hacking here covers 2 to 4 units")
    if price <= 0 or any(r < 0 for r in unit_rents):
        raise ValueError("Price must be positive and rents cannot be negative")
    if owner_unit is None:
        owner_unit = min(range(units), key=lambda i: unit_rents[i])

    loan, ops = buyer.loan, buyer.operating
    down = price * loan.down_payment_pct / 100
    base_loan = price - down
    total_loan = base_loan * (1 + UPFRONT_MIP_PCT / 100)

    pi = monthly_payment(total_loan, loan.interest_rate_pct, loan.term_years)
    tax = price * place.property_tax_pct / 1200
    insurance = ops.annual_insurance / 12
    mip = base_loan * annual_mip_pct(base_loan, 100 - loan.down_payment_pct) / 1200
    payment = pi + tax + insurance + mip

    owner_rent = unit_rents[owner_unit]
    income = (sum(unit_rents) - owner_rent) * (1 - ops.vacancy_pct / 100)
    maintenance = ops.maintenance_per_unit * units
    net_cost = payment - income + maintenance

    closing = price * loan.closing_cost_pct / 100
    prepaids = (tax + insurance) * loan.prepaid_months
    # FHA wants three months of payments left after closing on 3-4 units.
    # One month is kept as a cushion on a duplex, where FHA may not ask for any.
    reserves = payment * (3 if units >= 3 else 1)
    cash = down + closing + prepaids + reserves

    noi = 12 * (sum(unit_rents) * (1 - ops.vacancy_pct / 100) - tax - insurance - maintenance)
    value5 = price * (1 + ops.annual_appreciation_pct / 100) ** 5
    limit = place.fha_loan_limits.get(units)

    return Analysis(
        price=price,
        units=units,
        unit_rents=list(unit_rents),
        owner_unit_rent=owner_rent,
        base_loan=base_loan,
        principal_interest=pi,
        property_tax=tax,
        insurance=insurance,
        mortgage_insurance=mip,
        housing_payment=payment,
        rental_income=income,
        maintenance=maintenance,
        net_monthly_cost=net_cost,
        monthly_savings=buyer.current_monthly_rent - net_cost,
        rent_coverage_pct=income / payment * 100,
        down_payment=down,
        closing_costs=closing,
        prepaids=prepaids,
        reserves=reserves,
        total_cash_needed=cash,
        cap_rate_pct=noi / price * 100,
        five_year_equity=value5 - balance_after(total_loan, loan.interest_rate_pct, loan.term_years, 60),
        within_cash=cash <= buyer.max_cash,
        cheaper_than_renting=net_cost <= buyer.current_monthly_rent,
        # FHA self-sufficiency test, 3-4 units only: 75% of rent for all units must cover the payment.
        self_sufficient=(sum(unit_rents) * 0.75 >= payment) if units >= 3 else None,
        within_loan_limit=(base_loan <= limit) if limit else None,
    )
