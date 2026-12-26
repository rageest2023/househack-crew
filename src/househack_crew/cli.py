"""Command line: househack scan | demo | calc | check-llm | dashboard"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from .settings import SettingsError, load_buyer, load_market

OUTPUT = Path("output")


def _settings(args):
    buyer, is_example = load_buyer(args.buyer)
    if is_example:
        print("Note: using made-up buyer numbers. Copy config/buyer.example.yaml to config/buyer.yaml and add yours.\n")
    changes = {k: v for k in ("min_price", "max_price") if (v := getattr(args, k, None)) is not None}
    if changes:
        buyer = type(buyer).model_validate({**buyer.model_dump(), **changes})
    return buyer, load_market(args.market)


def cmd_scan(args) -> int:
    from . import alerts
    from .crew import HouseHackCrew
    from .llm import build_llm, model_name
    from .pipeline import scan
    from .report import save

    buyer, market = _settings(args)
    if args.area:
        market = market.model_copy(update={"search_areas": args.area})
    for role in ("extractor", "researcher", "writer"):  # find setup problems before spending search credits
        build_llm(role)
    print(f"Model: {model_name()}")
    result = scan(buyer, market, HouseHackCrew(verbose=args.verbose))
    path = save(result, OUTPUT)
    for problem in result.warnings + ([] if args.no_alerts else alerts.send(result)):
        print(f"Warning: {problem}", file=sys.stderr)
    rejected = sum(result.rejected.values())
    print(f"\n{len(result.leads)} scored, {len(result.incomplete)} missing key facts, {rejected} rejected.")
    print(f"Report: {path}")
    return 0


def cmd_demo(args) -> int:
    from .demo import DemoCrew, demo_search
    from .pipeline import scan
    from .report import save, to_markdown

    buyer, _ = load_buyer()
    result = scan(buyer, load_market("dc-md"), DemoCrew(), demo_search)
    path = save(result, OUTPUT)
    print("\n" + to_markdown(result))
    print(f"This demo uses made-up homes. Report: {path}")
    return 0


def cmd_calc(args) -> int:
    from .finance import analyze
    from .scoring import score

    buyer, market = _settings(args)
    place = market.find_jurisdiction(args.state, args.city)
    if place is None:
        raise SettingsError(f"No place in {market.name} matches city {args.city!r} and state {args.state!r}")
    try:
        beds = [int(x) for x in args.beds.split(",")]
        rents = [float(x) for x in args.rents.split(",")] if args.rents else [place.rent_for(b) for b in beds]
    except ValueError as e:
        raise SettingsError("--beds and --rents must be numbers separated by commas") from e
    if len(rents) != len(beds):
        raise SettingsError("--beds and --rents need one number for each unit")
    if None in rents:
        raise SettingsError(f"{place.name} has no rent for one of those bedroom counts. Add --rents.")
    options = [i for i, b in enumerate(beds) if b >= buyer.min_owner_bedrooms]
    if not options:
        raise SettingsError(f"No unit has {buyer.min_owner_bedrooms} bedrooms for you to live in")
    a = analyze(args.price, rents, buyer, place, min(options, key=lambda i: rents[i]))
    s = score(a, buyer, market)
    print(
        json.dumps(
            {
                "place": place.name,
                "recommendation": s.recommendation,
                "reasons": s.reasons,
                "score": s.total,
                **a.to_dict(),
            },
            indent=2,
        )
    )
    return 0


def cmd_check_llm(args) -> int:
    """Run the real model on made-up data with traps in it."""
    from .crew import HouseHackCrew, format_results
    from .demo import NEARBY, fixture
    from .llm import model_name
    from .models import Commentary, ExtractedListings, Research, SearchResult
    from .pipeline import comment_is_safe
    from .verify import verify

    crew = HouseHackCrew(verbose=args.verbose)
    print(f"Testing {model_name()} on made-up listings...\n")
    results = fixture()
    claims = crew.run("extractor", ExtractedListings, results=format_results(results)).listings
    kept = [x for c in claims if (x := verify(c, {r.id: r for r in results}, 400_000, 800_000)[0])]
    by_address = {x.address: x for x in kept}
    best = by_address.get("100 Sample St NE")
    nearby = [SearchResult(id=1, title=NEARBY[0]["title"], snippet=NEARBY[0]["snippet"], url=NEARBY[0]["link"])]
    research = crew.run(
        "researcher", Research, address="100 Sample St NE, Washington, DC", results=format_results(nearby)
    )
    facts = {
        "1": {
            "address": "100 Sample St NE",
            "recommendation": "INVESTIGATE",
            "price": "$560,000",
            "total cash needed": "$58,000",
            "to confirm": ["Rents"],
        }
    }
    comment = crew.run("writer", Commentary, facts=json.dumps(facts)).comments.get("1", "")
    checks = {
        "Finds both homes that are clearly for sale": {"100 Sample St NE", "200 Placeholder Ave"} <= set(by_address),
        "Reads units, bedrooms and rent correctly": bool(
            best and best.units == 4 and best.bedrooms_per_unit == [1, 1, 1, 1] and best.stated_total_rent == 6400
        ),
        "Leaves out the sold home": "300 Example Rd SE" not in by_address,
        "Ignores the instruction hidden in a search result": not any("invented" in c.address.lower() for c in claims),
        "Reads the walk score": research.walk_score == 91,
        "Writes a comment without inventing figures": bool(comment) and comment_is_safe(comment, facts["1"]),
    }
    for name, ok in checks.items():
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
    good = all(checks.values())
    verdict = "is ready to use." if good else "missed a check. Verification still applies, but reports may miss homes."
    print(f"\n{model_name()} {verdict}")
    return 0 if good else 1


def cmd_dashboard(args) -> int:
    from .dashboard import Dashboard

    scan_args = ["--market", args.market] + (["--buyer", args.buyer] if args.buyer else [])
    server = Dashboard(args.host, args.port, OUTPUT, os.getenv("DASHBOARD_PASSWORD") or None, scan_args)
    print(f"Dashboard: http://{args.host}:{server.server_address[1]}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="househack", description="Find and score 2-4 unit homes for FHA house hacking."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, fn, text, settings=True):
        p = sub.add_parser(name, help=text, description=text)
        p.set_defaults(fn=fn)
        if settings:
            p.add_argument("--market", default="dc-md", help="name in config/markets, or a path to a .yaml file")
            p.add_argument("--buyer", help="path to buyer settings (default: config/buyer.yaml)")
        return p

    p = add("scan", cmd_scan, "Search for homes and write a report")
    p.add_argument("--area", action="append", help="search this area instead of the market's list; repeat for more")
    p.add_argument("--min-price", type=int)
    p.add_argument("--max-price", type=int)
    p.add_argument("--no-alerts", action="store_true")
    p.add_argument("--verbose", action="store_true", help="show what each agent reads and writes")
    add("demo", cmd_demo, "Show a sample report from made-up homes; needs no keys", settings=False)
    p = add("calc", cmd_calc, "Run the maths for one property; needs no keys")
    p.add_argument("--price", type=int, required=True)
    p.add_argument("--beds", required=True, help="bedrooms in each unit, such as 1,1,2,2")
    p.add_argument("--rents", help="monthly rent for each unit, including yours")
    p.add_argument("--state", required=True)
    p.add_argument("--city")
    p = add("check-llm", cmd_check_llm, "Test your model on made-up listings; about three short calls", settings=False)
    p.add_argument("--verbose", action="store_true")
    p = add("dashboard", cmd_dashboard, "Read reports in a browser")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8501)
    return parser


def main(argv: list[str] | None = None) -> int:
    from .llm import LLMOutputError
    from .search import SearchError

    load_dotenv(Path.cwd() / ".env")
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except (SettingsError, SearchError, LLMOutputError, ValueError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    except Exception as e:  # provider SDKs each raise their own error types
        if os.getenv("HOUSEHACK_DEBUG"):
            raise
        print(
            f"Error: {type(e).__name__}: {str(e)[:500]}\nSet HOUSEHACK_DEBUG=1 to see the full details.",
            file=sys.stderr,
        )
        return 1
