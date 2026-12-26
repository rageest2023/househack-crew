"""Optional alerts for shortlisted leads: Slack, and WhatsApp through CallMeBot."""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request

from .pipeline import ScanResult, money


def message(r: ScanResult) -> str | None:
    picks = [x for x in r.leads if x.score.recommendation == "SHORTLIST"][:3]
    if not picks:
        return None
    lines = ["House hack leads to verify:"]
    for x in picks:
        lines.append(
            f"{x.listing.address}, {money(x.analysis.price)}, {x.analysis.units} units, "
            f"about {money(x.analysis.net_monthly_cost)}/month after rent. {x.listing.url}"
        )
    return "\n".join(lines)


def _send(request, what: str) -> str | None:
    try:
        with urllib.request.urlopen(request, timeout=30):
            return None
    except Exception as e:  # an alert must never break a scan, and errors must not print the secret URL
        return f"{what} alert failed ({type(e).__name__})"


def send(r: ScanResult) -> list[str]:
    text = message(r)
    if not text:
        return []
    problems = []
    if hook := os.getenv("SLACK_WEBHOOK_URL"):
        problems.append(
            _send(
                urllib.request.Request(
                    hook, data=json.dumps({"text": text}).encode(), headers={"Content-Type": "application/json"}
                ),
                "Slack",
            )
        )
    for n in (1, 2):
        phone, key = os.getenv(f"WHATSAPP_PHONE_{n}"), os.getenv(f"WHATSAPP_APIKEY_{n}")
        if phone and key:
            query = urllib.parse.urlencode({"phone": phone, "text": text[:1500], "apikey": key})
            problems.append(_send(f"https://api.callmebot.com/whatsapp.php?{query}", f"WhatsApp {n}"))
    return [p for p in problems if p]
