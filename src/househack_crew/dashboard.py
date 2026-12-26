"""A small web page for reading reports and starting scans.

It listens on this computer only unless a password is set. See docs/DEPLOYMENT.md
for reaching it from elsewhere through an SSH tunnel or HTTPS.
"""

from __future__ import annotations

import base64
import hmac
import json
import re
import secrets
import subprocess
import sys
import threading
from datetime import datetime
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .pipeline import money
from .settings import SettingsError

REPORT = re.compile(r"^/report/(report_\d{8}_\d{6})$")
LOCAL = {"127.0.0.1", "localhost", "::1"}

CSS = """:root{color-scheme:light dark;--bg:#f6f7f4;--card:#fff;--ink:#1c2321;--soft:#5b6662;--line:#d9ded9;--go:#1d6b4f}
@media(prefers-color-scheme:dark){:root{--bg:#121614;--card:#1b211e;--ink:#e8edea;--soft:#9daaa4;--line:#323b37;--go:#6fcaa6}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,sans-serif}
main{max-width:1100px;margin:auto;padding:24px 16px}a{color:var(--go)}h1{font-size:1.6rem}h2{font-size:1.2rem;margin:0 0 4px}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:16px;margin:16px 0}
.wide{overflow-x:auto}table{border-collapse:collapse;width:100%}th,td{padding:8px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
th:first-child,td:first-child{text-align:left}th{color:var(--soft);font-weight:600;white-space:normal}.soft{color:var(--soft)}
button{background:var(--go);color:var(--bg);border:0;border-radius:6px;padding:10px 16px;font:inherit;font-weight:600;cursor:pointer}"""


def _link(url: str, label: str) -> str:
    if not url.startswith(("http://", "https://")):
        return escape(label)
    return f'<a href="{escape(url, quote=True)}" rel="noopener noreferrer" target="_blank">{escape(label)}</a>'


def page(title: str, body: str) -> str:
    return (
        f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,'
        f'initial-scale=1"><title>{escape(title)}</title><style>{CSS}</style><main>{body}</main></html>'
    )


def render_report(d: dict) -> str:
    rows = "".join(
        f"<tr><td>{escape(x['address'])}</td><td>{money(x['analysis']['price'])}</td><td>{x['analysis']['units']}</td>"
        f"<td>{money(x['analysis']['net_monthly_cost'])}</td><td>{money(x['analysis']['monthly_savings'])}</td>"
        f"<td>{money(x['analysis']['total_cash_needed'])}</td><td>{x['score']}</td><td>{escape(x['recommendation'])}</td></tr>"
        for x in d["leads"]
    )
    table = (
        "<div class='card wide'><table><tr><th>Property</th><th>Price</th><th>Units</th><th>Monthly cost</th>"
        f"<th>Saves vs rent</th><th>Cash needed</th><th>Score</th><th>Result</th></tr>{rows}</table></div>"
        if rows
        else "<p>No scored leads in this scan.</p>"
    )
    cards = ""
    for x in d["leads"]:
        confirm = "".join(f"<li>{escape(n)}</li>" for n in x["to_confirm"])
        facts = "".join(f"<li>{escape(f['text'])} ({_link(f['url'], 'source')})</li>" for f in x["facts"])
        rules = "".join(f"<li>{escape(f['text'])} ({_link(f['source'], 'source')})</li>" for f in x["rules"])
        cards += (
            f"<section class='card'><h2>{escape(x['address'])}</h2><p><strong>{escape(x['recommendation'])}</strong>: "
            f"{escape('; '.join(x['reasons']))}. {_link(x['url'], 'Open the listing')}</p><p>{escape(x['comment'])}</p>"
            f"<p>Confirm first:</p><ul>{confirm}</ul>"
            + (f"<p>Neighborhood:</p><ul>{facts}</ul>" if facts else "")
            + (f"<p>Landlord rules:</p><ul>{rules}</ul>" if rules else "")
            + "</section>"
        )
    missing = "".join(
        f"<li>{_link(i['url'], i['address'])}, {money(i['price'])}: {escape(i['reason'])}</li>" for i in d["incomplete"]
    )
    if missing:
        cards += f"<section class='card'><h2>Missing key facts</h2><ul>{missing}</ul></section>"
    warnings = "".join(f"<li>{escape(w)}</li>" for w in d["warnings"])
    if warnings:
        cards += f"<section class='card'><h2>Warnings</h2><ul>{warnings}</ul></section>"
    when = datetime.fromisoformat(d["created"]).strftime("%B %d, %Y at %I:%M %p")
    return page(
        "House hack leads",
        f"<p><a href='/'>All reports</a></p><h1>{escape(d['market'])}</h1>"
        f"<p class='soft'>{when}</p><p>{escape(d['notice'])}</p>{table}{cards}",
    )


class Dashboard(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, host: str, port: int, folder: Path, password: str | None, scan_args: list[str]):
        if host not in LOCAL and not password:
            raise SettingsError("Set DASHBOARD_PASSWORD in .env before letting other computers reach the dashboard.")
        if password and len(password) < 12:
            raise SettingsError("DASHBOARD_PASSWORD must have at least 12 characters.")
        self.folder, self.password, self.scan_args = folder, password, scan_args
        self.check_host = host in LOCAL
        self.csrf = secrets.token_urlsafe(32)
        self.lock = threading.Lock()
        self.state = "No scan has run since the dashboard started."
        super().__init__((host, port), Handler)

    def start_scan(self) -> None:
        if self.lock.acquire(blocking=False):
            self.state = "Scanning now. Reload this page in a few minutes."
            threading.Thread(target=self._scan, daemon=True).start()

    def _scan(self) -> None:
        try:
            done = subprocess.run(  # noqa: S603  fixed arguments, no shell
                [sys.executable, "-m", "househack_crew", "scan", *self.scan_args],
                capture_output=True,
                text=True,
                timeout=1800,
            )
            last = (done.stderr.strip().splitlines() or ["unknown error"])[-1]
            self.state = "The last scan finished." if done.returncode == 0 else f"The last scan failed: {last[:300]}"
        except subprocess.TimeoutExpired:
            self.state = "The last scan was stopped after 30 minutes."
        finally:
            self.lock.release()


class Handler(BaseHTTPRequestHandler):
    server: Dashboard
    server_version, sys_version = "HouseHack", ""

    def log_message(self, *args) -> None:
        pass

    def _send(self, code: int, body: str, extra: dict | None = None) -> None:
        data = body.encode()
        self.send_response(code)
        headers = {
            "Content-Type": "text/html; charset=utf-8",
            "Content-Length": str(len(data)),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
            "frame-ancestors 'none'; base-uri 'none'",
            **(extra or {}),
        }
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _allowed(self) -> bool:
        if self.server.check_host:  # stops other websites reaching a local dashboard through DNS tricks
            if (urlsplit(f"//{self.headers.get('Host', '')}").hostname or "") not in LOCAL:
                self._send(403, page("Not allowed", "<h1>Not allowed</h1>"))
                return False
        if self.server.password:
            given = b""
            kind, _, token = self.headers.get("Authorization", "").partition(" ")
            if kind.lower() == "basic":
                try:
                    given = base64.b64decode(token, validate=True).partition(b":")[2]
                except ValueError:
                    given = b""
            if not hmac.compare_digest(given, self.server.password.encode()):
                self._send(
                    401,
                    page("Sign in", "<h1>Sign in</h1>"),
                    {"WWW-Authenticate": 'Basic realm="HouseHack", charset="UTF-8"'},
                )
                return False
        return True

    def do_GET(self) -> None:
        if not self._allowed():
            return
        path = urlsplit(self.path).path
        if path == "/":
            return self._home()
        # Only names made of a date and time are accepted, so a path can never leave the reports folder.
        if match := REPORT.match(path):
            try:
                return self._send(
                    200,
                    render_report(json.loads((self.server.folder / f"{match[1]}.json").read_text(encoding="utf-8"))),
                )
            except (OSError, ValueError, KeyError):
                pass
        self._send(404, page("Not found", "<h1>Not found</h1><p><a href='/'>All reports</a></p>"))

    do_HEAD = do_GET

    def do_POST(self) -> None:
        if not self._allowed():
            return
        length = self.headers.get("Content-Length", "0")
        if urlsplit(self.path).path != "/scan" or not length.isdigit() or int(length) > 1000:
            return self._send(404, page("Not found", "<h1>Not found</h1>"))
        form = parse_qs(self.rfile.read(int(length)).decode("utf-8", "replace"))
        if not hmac.compare_digest(form.get("csrf", [""])[0].encode(), self.server.csrf.encode()):
            return self._send(403, page("Not allowed", "<h1>Not allowed</h1><p>Reload the page and try again.</p>"))
        self.server.start_scan()
        self._send(303, "", {"Location": "/"})

    def _home(self) -> None:
        items = ""
        for f in sorted(self.server.folder.glob("report_*.json"), reverse=True)[:100]:
            if REPORT.match(f"/report/{f.stem}"):
                when = datetime.strptime(f.stem, "report_%Y%m%d_%H%M%S").strftime("%B %d, %Y at %I:%M %p")
                items += f"<li><a href='/report/{f.stem}'>{when}</a></li>"
        self._send(
            200,
            page(
                "HouseHack Crew",
                (
                    "<h1>HouseHack Crew</h1>"
                    f"<form method='post' action='/scan'><input type='hidden' name='csrf' value='{self.server.csrf}'>"
                    "<button>Run a new scan</button></form>"
                    f"<p class='soft'>{escape(self.server.state)}</p><section class='card'><h2>Reports</h2>"
                    + (f"<ul>{items}</ul>" if items else "<p>No reports yet.</p>")
                    + "</section>"
                ),
            ),
        )
