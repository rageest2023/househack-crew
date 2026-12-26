"""The scan: search, extract, verify, calculate, research, score, explain."""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime

from . import search as web
from .crew import HouseHackCrew, format_results
from .finance import Analysis, analyze
from .llm import LLMOutputError
from .models import Commentary, ExtractedListings, Fact, Listing, Research, SearchResult
from .scoring import Score, score
from .settings import Buyer, Jurisdiction, Market
from .verify import amounts, verify

BATCH = 8


@dataclass
class Lead:
    listing: Listing
    place: Jurisdiction
    analysis: Analysis
    score: Score
    assumptions: list[str]
    walk_score: int | None = None
    facts: list[Fact] = field(default_factory=list)
    comment: str = ""


@dataclass
class ScanResult:
    market: Market
    buyer: Buyer
    created: datetime
    leads: list[Lead]
    incomplete: list[tuple[Listing, str]]
    rejected: dict[str, int]
    warnings: list[str]
    results_read: int


def worth_reading(r: SearchResult, buyer: Buyer) -> bool:
    """Skip results that could never pass verification, which saves LLM calls."""
    has_price = any(buyer.min_price <= a <= buyer.max_price for a in amounts(r.text))
    return has_price and bool(re.search(r"\b\d+[A-Za-z]?\s+[A-Za-z]", r.text))


def rents_for(listing: Listing, place: Jurisdiction, buyer: Buyer) -> tuple[list[float], int, list[str]] | str:
    """Choose a rent for each unit, or explain why that is not possible."""
    units = listing.units
    if units is None:
        return "Unit count is not confirmed"
    notes = []
    beds = listing.bedrooms_per_unit
    if beds is None:
        beds = [1] * units
        notes.append("Bedrooms per unit are unknown, so each unit is treated as a one-bedroom.")
    owner_options = [i for i, b in enumerate(beds) if b >= buyer.min_owner_bedrooms]
    if not owner_options:
        if listing.bedrooms_per_unit:
            return f"No unit has {buyer.min_owner_bedrooms} bedrooms for you to live in"
        owner_options = [0]
    rents = [place.rent_for(b) for b in beds]
    if None in rents:
        missing = sorted({b for b, r in zip(beds, rents, strict=True) if r is None})
        return f"No rent set for {missing[0]}-bedroom units in {place.name}"
    if listing.stated_total_rent and listing.stated_total_rent < sum(rents):
        share = listing.stated_total_rent / sum(rents)
        rents = [r * share for r in rents]
        notes.append(
            f"Uses the listing's rent of ${listing.stated_total_rent:,.0f} a month for the whole "
            "building, which is lower than the market estimate."
        )
    else:
        notes.append(f"Rents: {place.rents_basis}")
    owner = min(owner_options, key=lambda i: rents[i])
    return rents, owner, notes


def evaluate(listing: Listing, buyer: Buyer, market: Market) -> Lead | str:
    place = market.find_jurisdiction(listing.state, listing.city)
    if place is None:
        return "City or county is not confirmed, so tax and rent are unknown"
    chosen = rents_for(listing, place, buyer)
    if isinstance(chosen, str):
        return chosen
    rents, owner, notes = chosen
    analysis = analyze(listing.price, rents, buyer, place, owner)
    return Lead(listing, place, analysis, score(analysis, buyer, market), notes)


def money(x: float) -> str:
    return f"-${-x:,.0f}" if round(x) < 0 else f"${x:,.0f}"


def writer_facts(leads: list[Lead]) -> dict[str, dict]:
    return {
        str(i): {
            "address": x.listing.address,
            "recommendation": x.score.recommendation,
            "reasons": x.score.reasons,
            "score": x.score.total,
            "price": money(x.analysis.price),
            "units": x.analysis.units,
            "monthly cost after rent and maintenance": money(x.analysis.net_monthly_cost),
            "change from current rent per month": (
                f"saves {money(x.analysis.monthly_savings)}"
                if x.analysis.monthly_savings >= 0
                else f"costs {money(-x.analysis.monthly_savings)} more"
            ),
            "total cash needed": money(x.analysis.total_cash_needed),
            "to confirm": x.listing.notes + x.assumptions,
        }
        for i, x in enumerate(leads, 1)
    }


def comment_is_safe(comment: str, facts: dict) -> bool:
    """Reject commentary with a figure we did not calculate, or advice to buy."""
    known = json.dumps(facts, ensure_ascii=False)
    if not amounts(comment) <= amounts(known):
        return False
    if any(p not in known for p in re.findall(r"\d+(?:\.\d+)?\s?%", comment)):
        return False
    return not re.search(
        r"\b(?:you should|we recommend|i recommend|recommend that you)\s+buy|\bbuy (?:it|this)\b", comment, re.I
    )


def _research(lead: Lead, crew: HouseHackCrew, search) -> None:
    where = ", ".join(x for x in (lead.listing.address, lead.listing.city, lead.listing.state) if x)
    results: list[SearchResult] = []
    for query in (
        f"{where} walk score nearest metro station",
        f"average rent {lead.listing.zip or lead.listing.city or lead.place.name} apartments",
    ):
        for item in search(query)[:6]:
            url = item.get("link", "")
            if url.startswith(("http://", "https://")):
                results.append(
                    SearchResult(
                        id=len(results) + 1, title=item.get("title", ""), snippet=item.get("snippet", ""), url=url
                    )
                )
    if not results:
        return
    by_id = {r.id: r for r in results}
    found = crew.run("researcher", Research, address=where, results=format_results(results))

    src = by_id.get(found.walk_score_result_id or -1)
    if (
        src
        and found.walk_score is not None
        and 0 <= found.walk_score <= 100
        and re.search(
            rf"walk\s*score\D{{0,40}}\b{found.walk_score}\b|\b{found.walk_score}\b\D{{0,20}}walk\s*score",
            src.text,
            re.I,
        )
    ):
        lead.walk_score = found.walk_score
    for fact in found.facts[:4]:
        src = by_id.get(fact.result_id)
        plain = src.text.replace(",", "") if src else ""
        if src and all(
            re.search(rf"(?<!\d){re.escape(n)}(?!\d)", plain)
            for n in re.findall(r"\d+(?:\.\d+)?", fact.text.replace(",", ""))
        ):
            lead.facts.append(Fact(text=fact.text, result_id=fact.result_id, url=src.url))


def scan(buyer: Buyer, market: Market, crew: HouseHackCrew | None = None, search=web.serper, log=print) -> ScanResult:
    crew = crew or HouseHackCrew()
    log(f"Searching {len(market.search_areas)} areas...")
    found, warnings = web.find_listings(buyer, market, search)
    readable = [r for r in found if worth_reading(r, buyer)]
    log(f"{len(found)} search results, {len(readable)} with an address and a price in range.")

    rejected: Counter[str] = Counter()
    listings: dict[str, Listing] = {}
    failures = 0
    batches = [readable[i : i + BATCH] for i in range(0, len(readable), BATCH)]
    for n, batch in enumerate(batches, 1):
        log(f"Reading results, batch {n} of {len(batches)}...")
        try:
            claims = crew.run("extractor", ExtractedListings, results=format_results(batch))
        except LLMOutputError as e:
            failures += 1
            warnings.append(f"Batch {n} was skipped. {e}")
            continue
        by_id = {r.id: r for r in batch}
        for claim in claims.listings:
            listing, why = verify(claim, by_id, buyer.min_price, buyer.max_price)
            if listing is None:
                rejected[why] += 1
                continue
            key = re.sub(r"[^a-z0-9]", "", f"{listing.address}{listing.state or ''}".casefold())
            # Keep the copy with the most confirmed facts when several sites list the same home.
            known = listings.get(key)
            if known is None or len(listing.notes) < len(known.notes):
                listings[key] = listing
    if batches and failures == len(batches):
        raise LLMOutputError("The model never returned usable JSON. Run `househack check-llm` or try another model.")

    leads: list[Lead] = []
    incomplete: list[tuple[Listing, str]] = []
    for listing in listings.values():
        lead = evaluate(listing, buyer, market)
        if isinstance(lead, str):
            incomplete.append((listing, lead))
        else:
            leads.append(lead)

    order = {"SHORTLIST": 0, "INVESTIGATE": 1, "SKIP": 2}

    def rank(x: Lead):
        return order[x.score.recommendation], -x.score.total, x.analysis.net_monthly_cost

    leads.sort(key=rank)

    for lead in [x for x in leads if x.score.recommendation != "SKIP"][: buyer.report.research_top_n]:
        log(f"Researching {lead.listing.address}...")
        try:
            _research(lead, crew, search)
        except (LLMOutputError, web.SearchError) as e:
            warnings.append(f"No neighborhood research for {lead.listing.address}. {e}")
        lead.score = score(lead.analysis, buyer, market, lead.walk_score)
    leads.sort(key=rank)

    if leads:
        log("Writing comments...")
        facts = writer_facts(leads[:10])
        try:
            comments = crew.run("writer", Commentary, facts=json.dumps(facts, indent=1, ensure_ascii=False)).comments
        except LLMOutputError as e:
            comments = {}
            warnings.append(f"The report has no written comments. {e}")
        for key, lead in zip(facts, leads, strict=False):
            text = comments.get(key, "").strip()
            if text and comment_is_safe(text, facts[key]):
                lead.comment = text
    return ScanResult(market, buyer, datetime.now(), leads, incomplete, dict(rejected), warnings, len(readable))
