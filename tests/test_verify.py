import pytest

from househack_crew.models import ExtractedListing, SearchResult
from househack_crew.verify import amounts, units_in, verify

TEXT = "$550,000. For sale. Four-unit building with four 1-bedroom units. Rents $5,340 per month."


def check(text=TEXT, url="https://example.com/dc/washington", title="12 Oak St SE, Washington, DC 20019", **changes):
    claim = dict(
        result_id=1,
        address="12 Oak St SE",
        city="Washington",
        state="DC",
        zip="20019",
        price=550000,
        status="active",
        units=4,
        units_quote="Four-unit",
        bedrooms_per_unit=[1, 1, 1, 1],
        bedrooms_quote="four 1-bedroom units",
        stated_total_rent=5340,
        rent_quote="Rents $5,340 per month",
    )
    claim.update(changes)
    results = {1: SearchResult(id=1, title=title, snippet=text, url=url)}
    return verify(ExtractedListing(**claim), results, 400_000, 800_000)


def test_supported_listing_is_kept_whole():
    x, why = check()
    assert why == "" and (x.units, x.bedrooms_per_unit, x.stated_total_rent, x.status) == (4, [1] * 4, 5340, "active")


@pytest.mark.parametrize(
    "changes,reason",
    [
        ({"address": "123 Main St"}, "address"),
        ({"address": "2 Oak St SE"}, "address"),  # part of "12 Oak St SE"
        ({"address": "Washington DC"}, "no street address"),
        ({"price": 645000}, "price is not"),
        ({"result_id": 9}, "does not exist"),
        ({"status": "sold"}, "already sold"),
        ({"status": "pending"}, "already pending"),
        ({"units": 5}, "2-4 unit"),
    ],
)
def test_unsupported_claims_are_rejected(changes, reason):
    x, why = check(**changes)
    assert x is None and reason in why


def test_sold_home_is_rejected_even_when_the_model_says_active():
    """April 2026 bug: a home sold on March 31 was recommended on April 12."""
    x, why = check(text="$550,000. Sold on Mar 31. Four-unit building.")
    assert x is None and "off the market" in why


def test_ambiguous_page_does_not_confirm_a_unit_count():
    x, _ = check(text="Duplex & Triplex homes for sale. $550,000.", units=2, units_quote="Duplex & Triplex")
    assert x.units is None and "Unit count is not confirmed." in x.notes


def test_quote_must_say_the_same_number():
    assert check(units=3, bedrooms_per_unit=None)[0].units is None


def test_state_must_appear_in_the_source():
    """April 2026 bug: a Washington DC home was reported as Prince George's County."""
    assert check(state="MD")[0].state is None


def test_invented_rent_and_bedrooms_are_dropped():
    x, _ = check(stated_total_rent=9000, bedrooms_per_unit=[3, 3, 3, 3])
    assert x.stated_total_rent is None and x.bedrooms_per_unit is None


def test_amounts_and_units():
    assert amounts("$550K, $1.2M and $645,000.") == {550_000, 1_200_000, 645_000}
    assert units_in("quadruplex") == {4} and units_in("two-family") == {2} and units_in("12 unit") == set()
