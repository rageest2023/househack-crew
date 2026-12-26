"""Write a scan as Markdown (to read) and JSON (for the dashboard)."""

from __future__ import annotations

import json
import re
from pathlib import Path

from .pipeline import Lead, ScanResult, money

NOTICE = (
    "These are unverified leads from search snippets, not advice. Snippets can be out of date. Before you act, "
    "open the listing to confirm it is still for sale, and check the unit count, rents, taxes and loan terms with "
    "a licensed agent and lender."
)


def _text(s: str) -> str:
    """Neutralize Markdown and HTML in anything that came from the web or an LLM."""
    s = re.sub(r"\s+", " ", s).strip().replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return re.sub(r"([\\`*_\[\]|])", r"\\\1", s)


def _url(u: str) -> str:
    return re.sub(r"[()<>\s\"']", lambda m: f"%{ord(m[0]):02X}", u)


def lead_dict(x: Lead) -> dict:
    where = ", ".join(p for p in (x.listing.address, x.listing.city, x.listing.state) if p)
    return {
        "address": where,
        "jurisdiction": x.place.name,
        "url": x.listing.url,
        "status": x.listing.status,
        "recommendation": x.score.recommendation,
        "reasons": x.score.reasons,
        "score": x.score.total,
        "score_completeness_pct": x.score.completeness_pct,
        "score_points": x.score.points,
        "walk_score": x.walk_score,
        "comment": x.comment,
        "analysis": x.analysis.to_dict(),
        "to_confirm": x.listing.notes + x.assumptions,
        "facts": [{"text": f.text, "url": f.url} for f in x.facts],
        "rules": [r.model_dump() for r in x.place.rules],
    }


def to_dict(r: ScanResult) -> dict:
    return {
        "created": r.created.isoformat(timespec="seconds"),
        "market": r.market.name,
        "notice": NOTICE,
        "leads": [lead_dict(x) for x in r.leads],
        "incomplete": [
            {"address": i.address, "price": i.price, "url": i.url, "reason": why} for i, why in r.incomplete
        ],
        "rejected": r.rejected,
        "warnings": r.warnings,
        "results_read": r.results_read,
        "current_monthly_rent": r.buyer.current_monthly_rent,
    }


def _sufficiency(a: dict) -> str:
    return "Not required for 2 units" if a["units"] == 2 else _passed(a["self_sufficient"])


def _passed(ok: bool | None) -> str:
    return "Not checked" if ok is None else "Pass" if ok else "Fail"


def to_markdown(r: ScanResult) -> str:
    d = to_dict(r)
    out = [
        f"# House hack leads: {_text(r.market.name)}",
        "",
        f"{r.created:%B %d, %Y at %I:%M %p}",
        "",
        f"> {NOTICE}",
        "",
    ]
    count = {k: sum(x["recommendation"] == k for x in d["leads"]) for k in ("SHORTLIST", "INVESTIGATE", "SKIP")}
    out += [
        f"**{count['SHORTLIST']}** shortlisted, **{count['INVESTIGATE']}** to investigate, "
        f"**{count['SKIP']}** to skip, "
        f"**{len(d['incomplete'])}** missing key facts.",
        "",
    ]
    if d["leads"]:
        out += [
            "| Property | Price | Units | Monthly cost | Saves vs rent | Cash needed | Score | Result |",
            "|---|---:|---:|---:|---:|---:|---:|---|",
        ]
        for x in d["leads"]:
            a = x["analysis"]
            out.append(
                f"| {_text(x['address'])} | {money(a['price'])} | {a['units']} | {money(a['net_monthly_cost'])} | "
                f"{money(a['monthly_savings'])} | {money(a['total_cash_needed'])} | {x['score']} | "
                f"{x['recommendation']} |"
            )
        out.append("")
    for x in d["leads"]:
        a = x["analysis"]
        out += [f"## {_text(x['address'])}", "", f"**{x['recommendation']}**: {_text('; '.join(x['reasons']))}.", ""]
        if x["comment"]:
            out += [_text(x["comment"]), ""]
        out += [
            "| | |",
            "|---|---:|",
            f"| Loan, tax, insurance and mortgage insurance | {money(a['housing_payment'])} |",
            f"| Rent from the other units, after vacancy | {money(-a['rental_income'])} |",
            f"| Maintenance | {money(a['maintenance'])} |",
            f"| **Your monthly cost** | **{money(a['net_monthly_cost'])}** |",
            f"| Down payment | {money(a['down_payment'])} |",
            f"| Closing costs and prepaids | {money(a['closing_costs'] + a['prepaids'])} |",
            f"| Reserves left after closing | {money(a['reserves'])} |",
            f"| **Total cash needed** | **{money(a['total_cash_needed'])}** |",
            f"| Cap rate | {a['cap_rate_pct']:.1f}% |",
            f"| Estimated equity after five years | {money(a['five_year_equity'])} |",
            f"| FHA loan limit | {_passed(a['within_loan_limit'])} |",
            f"| FHA self-sufficiency test | {_sufficiency(a)} |",
            "",
            f"Score {x['score']} of 100, using {x['score_completeness_pct']}% of the scoring criteria.",
            "",
        ]
        out += ["**Confirm first**", "", *[f"- {_text(n)}" for n in x["to_confirm"]]]
        if x["status"] != "active":
            out.append("- Whether it is still for sale")
        out.append("")
        if x["facts"]:
            out += [
                "**Neighborhood**",
                "",
                *[f"- {_text(f['text'])} ([source](<{_url(f['url'])}>))" for f in x["facts"]],
                "",
            ]
        if x["rules"]:
            out += [
                f"**Landlord rules** (checked {r.market.checked_on:%B %d, %Y})",
                "",
                *[f"- {_text(f['text'])} ([source](<{_url(f['source'])}>))" for f in x["rules"]],
                "",
            ]
        if x["url"]:
            out += [f"[Open the listing](<{_url(x['url'])}>)", ""]
    if d["incomplete"]:
        out += [
            "## Missing key facts",
            "",
            "These look relevant, but were not scored because a guess could mislead you.",
            "",
        ]
        out += [
            f"- [{_text(i['address'])}](<{_url(i['url'])}>), {money(i['price'])}: {_text(i['reason'])}"
            for i in d["incomplete"]
        ]
        out.append("")
    out += ["## About this scan", "", f"- Search results read: {d['results_read']}"]
    out += [f"- Rejected ({n}): {_text(why)}" for why, n in sorted(d["rejected"].items())]
    out += [f"- Warning: {_text(w)}" for w in d["warnings"]]
    return "\n".join(out) + "\n"


def save(r: ScanResult, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    folder.chmod(0o700)
    stem = f"report_{r.created:%Y%m%d_%H%M%S}"
    (folder / f"{stem}.json").write_text(json.dumps(to_dict(r), indent=2, ensure_ascii=False), encoding="utf-8")
    path = folder / f"{stem}.md"
    path.write_text(to_markdown(r), encoding="utf-8")
    return path
