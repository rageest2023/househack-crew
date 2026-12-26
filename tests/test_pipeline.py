import json

import pytest

from househack_crew import alerts, report
from househack_crew.demo import RESULTS, DemoCrew, demo_search
from househack_crew.llm import LLMOutputError
from househack_crew.models import Commentary, ExtractedListings, Listing
from househack_crew.pipeline import comment_is_safe, rents_for, scan
from househack_crew.search import SearchError, find_listings


def quiet(*_):
    pass


def test_demo_scan(buyer, market):
    r = scan(buyer, market, DemoCrew(), demo_search, quiet)
    assert [x.listing.address for x in r.leads] == ["100 Sample St NE", "200 Placeholder Ave"]
    assert r.leads[0].score.recommendation == "SHORTLIST" and r.leads[0].walk_score == 91
    assert r.leads[1].place.name == "Prince George's County MD"
    assert [i.address for i, _ in r.incomplete] == ["400 Mockup Pl NW"]
    assert sum(r.rejected.values()) == 2


def test_price_settings_change_the_search_and_the_results(buyer, market):
    """April 2026 bug: price and region options were ignored."""
    narrow = buyer.model_copy(update={"min_price": 500_000, "max_price": 530_000})
    queries = []

    def spy(q, num=10):
        queries.append(q)
        return demo_search(q)

    one = market.model_copy(update={"search_areas": ["Baltimore MD"]})
    r = scan(narrow, one, DemoCrew(), spy, quiet)
    assert [x.listing.address for x in r.leads] == ["200 Placeholder Ave"]
    assert any("$500,000..$530,000" in q for q in queries) and all("Montgomery" not in q for q in queries)


def test_no_results_and_no_leads_still_make_a_report(buyer, market):
    r = scan(buyer, market, DemoCrew(), lambda q, num=10: [], quiet)
    assert r.leads == [] and "**0** shortlisted" in report.to_markdown(r)


def test_failed_searches_are_reported(buyer, market):
    def half(q, num=10):
        if "Montgomery" in q:
            raise SearchError("busy")
        return RESULTS

    assert len(find_listings(buyer, market, half)[1]) == 3

    def dead(q, num=10):
        raise SearchError("bad key")

    with pytest.raises(SearchError, match="bad key"):
        find_listings(buyer, market, dead)


class BadCrew(DemoCrew):
    def __init__(self, fail):
        self.fail = fail

    def run(self, role, schema, **values):
        if role in self.fail:
            raise LLMOutputError("not JSON")
        return super().run(role, schema, **values)


def test_scan_survives_without_research_or_comments(buyer, market):
    r = scan(buyer, market, BadCrew({"researcher", "writer"}), demo_search, quiet)
    assert len(r.leads) == 2 and len(r.warnings) == 2


def test_scan_stops_if_no_listing_can_be_read(buyer, market):
    with pytest.raises(LLMOutputError, match="check-llm"):
        scan(buyer, market, BadCrew({"extractor"}), demo_search, quiet)


@pytest.mark.parametrize(
    "text,ok",
    [
        ("It costs $1,816 a month.", True),
        ("It costs $1,700 a month.", False),
        ("Rent covers 84%.", False),
        ("You should buy this home.", False),
        ("Confirm the rents first.", True),
    ],
)
def test_comments_cannot_add_figures_or_say_buy(text, ok):
    assert comment_is_safe(text, {"cost": "$1,816"}) is ok


def test_unsafe_comment_is_left_out(buyer, market):
    class Liar(DemoCrew):
        def run(self, role, schema, **values):
            return Commentary(comments={"1": "Saves $9,999."}) if role == "writer" else super().run(role, schema)

    assert scan(buyer, market, Liar(), demo_search, quiet).leads[0].comment == ""


def test_lower_stated_rent_wins_and_unknown_units_are_not_guessed(buyer, market):
    dc = market.find_jurisdiction("DC", None)
    x = Listing(address="1 A St", price=500_000, units=4, bedrooms_per_unit=[1] * 4, stated_total_rent=5340)
    assert sum(rents_for(x, dc, buyer)[0]) == pytest.approx(5340)
    assert rents_for(x.model_copy(update={"units": None}), dc, buyer) == "Unit count is not confirmed"


def test_report_neutralizes_web_text(buyer, market, tmp_path):
    r = scan(buyer, market, DemoCrew(), demo_search, quiet)
    r.leads[0].comment = "<script>alert(1)</script> [x](javascript:alert(1)) | y"
    r.leads[0].listing.url = "https://example.com/a) <b>"
    text = report.save(r, tmp_path / "out").read_text()
    assert "<script>" not in text and "[x](javascript" not in text and "https://example.com/a%29%20%3Cb%3E" in text
    assert json.loads(next((tmp_path / "out").glob("*.json")).read_text())["leads"]


def test_alerts_only_for_shortlisted_and_never_leak_the_key(buyer, market, monkeypatch):
    r = scan(buyer, market, DemoCrew(), demo_search, quiet)
    assert "100 Sample St NE" in alerts.message(r) and "Placeholder" not in alerts.message(r)
    monkeypatch.setenv("SLACK_WEBHOOK_URL", "http://127.0.0.1:9/secret-token")
    assert alerts.send(r) and "secret-token" not in str(alerts.send(r))
    r.leads = []
    assert alerts.send(r) == []


def test_extracted_listings_accepts_empty():
    assert ExtractedListings.model_validate({"listings": []}).listings == []
