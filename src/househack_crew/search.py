"""Web search through Serper."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from .models import SearchResult
from .settings import Buyer, Market, SettingsError

SERPER_URL = "https://google.serper.dev/search"


class SearchError(Exception):
    pass


def serper(query: str, num: int = 10) -> list[dict]:
    key = os.getenv("SERPER_API_KEY")
    if not key:
        raise SettingsError("SERPER_API_KEY is missing from .env. Get one at https://serper.dev")
    request = urllib.request.Request(
        SERPER_URL,
        data=json.dumps({"q": query, "num": num}).encode(),
        headers={"X-API-KEY": key, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.load(response).get("organic", [])
    except urllib.error.HTTPError as e:
        hint = " Check SERPER_API_KEY and your remaining credits." if e.code in (400, 401, 403, 429) else ""
        raise SearchError(f"Serper returned HTTP {e.code}.{hint}") from e
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
        raise SearchError(f"Serper could not be reached: {e}") from e


def listing_queries(buyer: Buyer, area: str) -> list[str]:
    band = f"${buyer.min_price:,}..${buyer.max_price:,}"
    return [
        f'"for sale" (duplex OR triplex OR fourplex) {area} {band}',
        f'"four units" OR "three units" OR "two units" house for sale {area} {band}',
        f"multi-family 2-4 unit listing for sale {area} address price",
    ]


def find_listings(buyer: Buyer, market: Market, search=serper) -> tuple[list[SearchResult], list[str]]:
    """Search every area. One failed search is reported instead of ending the scan."""
    results: list[SearchResult] = []
    errors: list[str] = []
    seen: set[str] = set()
    total = 0
    for area in market.search_areas:
        for query in listing_queries(buyer, area):
            total += 1
            try:
                items = search(query)
            except SearchError as e:
                errors.append(f"{area}: {e}")
                continue
            for item in items:
                url = item.get("link", "")
                if not url.startswith(("http://", "https://")) or url in seen:
                    continue
                seen.add(url)
                results.append(
                    SearchResult(
                        id=len(results) + 1,
                        title=item.get("title", ""),
                        snippet=item.get("snippet", ""),
                        url=url,
                    )
                )
    if errors and len(errors) == total:
        raise SearchError(errors[0])
    return results, errors
