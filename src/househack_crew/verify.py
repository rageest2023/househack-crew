"""Check every claim an LLM makes about a listing against the search result it came from."""

from __future__ import annotations

import re

from .models import ExtractedListing, Listing, SearchResult

UNIT_WORDS = {
    2: r"duplex|two[- ]?(?:unit|family)|2[- ]?(?:unit|family)",
    3: r"triplex|three[- ]?(?:unit|family)|3[- ]?(?:unit|family)",
    4: r"fourplex|four[- ]?plex|quad(?:ru)?plex|four[- ]?(?:unit|family)|4[- ]?(?:unit|family)",
}
OFF_MARKET = re.compile(r"\b(sold|pending|under contract|contingent|off[- ]market|no longer available)\b", re.I)
FOR_SALE = re.compile(r"\b(for sale|active)\b", re.I)
WORD_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4}


def _flat(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.casefold()).strip()


def quoted(quote: str | None, text: str) -> bool:
    """True if `quote` appears word for word in `text`, ignoring punctuation and case."""
    q = _flat(quote or "")
    return bool(q) and f" {q} " in f" {_flat(text)} "


def amounts(text: str) -> set[int]:
    """Every dollar amount in the text, such as $550,000, $550K or $1.2M."""
    found = set()
    for num, suffix in re.findall(r"\$\s?(\d[\d,]*(?:\.\d+)?)\s?([kKmM]?)\b", text):
        scale = {"k": 1_000, "m": 1_000_000}.get(suffix.lower(), 1)
        found.add(round(float(num.replace(",", "")) * scale))
    return found


def units_in(text: str) -> set[int]:
    return {n for n, pattern in UNIT_WORDS.items() if re.search(rf"\b(?:{pattern})", text, re.I)}


def _numbers(text: str) -> set[int]:
    words = _flat(text).split()
    return {int(w) for w in words if w.isdigit()} | {WORD_NUMBERS[w] for w in words if w in WORD_NUMBERS}


def verify(claim: ExtractedListing, results: dict[int, SearchResult], lo: int, hi: int) -> tuple[Listing | None, str]:
    """Return the verified listing, or None and the reason it was rejected."""
    source = results.get(claim.result_id)
    if source is None:
        return None, "cites a search result that does not exist"
    text = source.text
    street = claim.address.split(",")[0].strip()
    if not re.match(r"\d+[A-Za-z]?\s+\w", street):
        return None, "no street address"
    if not quoted(street, text):
        return None, "address is not in the search result"
    price = round(claim.price)
    if price not in amounts(text):
        return None, "price is not in the search result"
    if not lo <= price <= hi:
        return None, "outside your price range"
    if claim.status in ("sold", "pending"):
        return None, f"already {claim.status}"

    notes: list[str] = []
    status = "active" if claim.status == "active" and FOR_SALE.search(text) else "unknown"
    if OFF_MARKET.search(text):
        if not FOR_SALE.search(text):
            return None, "appears to be off the market"
        status = "unknown"
        notes.append("The search result mentions a sale or contract. It may be gone.")

    place_text = f"{text} {re.sub(r'[/_-]', ' ', source.url)}"
    state = claim.state.upper() if claim.state else None
    if state and not re.search(rf"\b{re.escape(state)}\b", place_text):
        state = None
        notes.append("State is not confirmed by the search result.")
    city = claim.city if quoted(claim.city, place_text) else None
    zip_code = claim.zip if claim.zip and re.search(rf"\b{re.escape(claim.zip)}\b", place_text) else None

    units = claim.units
    if units is not None:
        if units not in (2, 3, 4):
            return None, "not a 2-4 unit property"
        if not quoted(claim.units_quote, text) or units_in(claim.units_quote or "") != {units}:
            units = None
    if units is None:
        notes.append("Unit count is not confirmed.")

    beds = claim.bedrooms_per_unit
    if beds and (
        units is None
        or len(beds) != units
        or not all(0 <= b <= 8 for b in beds)
        or not quoted(claim.bedrooms_quote, text)
        or not set(beds) <= _numbers(claim.bedrooms_quote or "")
    ):
        beds = None

    rent = claim.stated_total_rent
    if rent and not (quoted(claim.rent_quote, text) and round(rent) in amounts(claim.rent_quote or "")):
        rent = None

    return Listing(
        address=street,
        city=city,
        state=state,
        zip=zip_code,
        price=price,
        units=units,
        bedrooms_per_unit=beds,
        stated_total_rent=rent,
        status=status,
        url=source.url,
        notes=notes,
    ), ""
