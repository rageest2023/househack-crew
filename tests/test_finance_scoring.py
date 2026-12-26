import pytest

from househack_crew.finance import analyze, annual_mip_pct, balance_after, monthly_payment
from househack_crew.scoring import WEIGHTS, score


def test_payment_matches_a_published_amortization_figure():
    assert monthly_payment(100_000, 6, 30) == pytest.approx(599.55, abs=0.01)


def test_loan_is_paid_off_at_the_end():
    assert balance_after(300_000, 7, 30, 360) == pytest.approx(0, abs=0.01)


@pytest.mark.parametrize(
    "loan,ltv,rate",
    [
        (700_000, 96.5, 0.55),
        (726_200, 96.5, 0.55),
        (726_201, 96.5, 0.75),
        (700_000, 95, 0.50),
        (800_000, 90, 0.70),
    ],
)
def test_mortgage_insurance_tiers(loan, ltv, rate):
    assert annual_mip_pct(loan, ltv) == pytest.approx(rate)


def test_every_rentable_unit_counts_as_income(buyer, market):
    """April 2026 bug: a fourplex was modeled with one tenant instead of three."""
    a = analyze(550_000, [1800] * 4, buyer, market.find_jurisdiction("DC", None))
    assert a.rental_income == pytest.approx(1800 * 3 * 0.95)


def test_parts_add_up(buyer, market):
    a = analyze(550_000, [1800] * 4, buyer, market.find_jurisdiction("DC", None))
    assert a.housing_payment == pytest.approx(
        a.principal_interest + a.property_tax + a.insurance + a.mortgage_insurance
    )
    assert a.net_monthly_cost == pytest.approx(a.housing_payment - a.rental_income + a.maintenance)
    assert a.total_cash_needed == pytest.approx(a.down_payment + a.closing_costs + a.prepaids + a.reserves)
    assert a.reserves == pytest.approx(3 * a.housing_payment)


def test_self_sufficiency_counts_all_units_and_skips_duplexes(buyer, market):
    dc = market.find_jurisdiction("DC", None)
    assert analyze(550_000, [1800] * 4, buyer, dc).self_sufficient is True
    assert analyze(550_000, [1335] * 4, buyer, dc).self_sufficient is False
    assert analyze(550_000, [1335] * 2, buyer, dc).self_sufficient is None


def test_missing_loan_limit_is_reported_as_not_checked(buyer, market):
    assert analyze(550_000, [1600] * 2, buyer, market.find_jurisdiction("MD", "Columbia")).within_loan_limit is None


@pytest.mark.parametrize("rents", [[1000], [1000] * 5, [1000, -1]])
def test_bad_unit_lists_are_refused(buyer, market, rents):
    with pytest.raises(ValueError):
        analyze(500_000, rents, buyer, market.find_jurisdiction("DC", None))


def test_weights_total_100():
    assert sum(WEIGHTS.values()) == 100


def test_failed_check_means_skip_whatever_the_score(buyer, market):
    a = analyze(550_000, [1335] * 4, buyer, market.find_jurisdiction("DC", None))
    s = score(a, buyer, market)
    assert s.total >= buyer.report.shortlist_score and s.recommendation == "SKIP"
    assert "self-sufficiency" in s.reasons[0]


def test_unknown_walk_score_is_left_out_not_guessed(buyer, market):
    a = analyze(550_000, [2000] * 4, buyer, market.find_jurisdiction("DC", None))
    assert score(a, buyer, market).completeness_pct == 90
    assert "walkability" not in score(a, buyer, market).points
    assert score(a, buyer, market, walk_score=95).completeness_pct == 100


def test_score_stays_between_0_and_100(buyer, market):
    dc = market.find_jurisdiction("DC", None)
    for price in (50_000, 400_000, 2_000_000):
        for rents in ([0, 0], [900] * 3, [9000] * 4):
            for walk in (None, 0, 100):
                assert 0 <= score(analyze(price, rents, buyer, dc), buyer, market, walk).total <= 100


def test_tax_rate_and_higher_mortgage_insurance_follow_the_place_and_price(buyer, market):
    dc, pg = market.find_jurisdiction("DC", None), market.find_jurisdiction("MD", "Hyattsville")
    assert analyze(600_000, [1600] * 2, buyer, dc).property_tax == pytest.approx(600_000 * 0.0085 / 12)
    assert analyze(600_000, [1600] * 2, buyer, pg).property_tax == pytest.approx(600_000 * 0.01486 / 12)
    assert analyze(800_000, [1600] * 2, buyer, dc).mortgage_insurance == pytest.approx(772_000 * 0.0075 / 12)
