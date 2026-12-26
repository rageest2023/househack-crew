import base64
import http.client
import json
import threading

import pytest

from househack_crew import report
from househack_crew.dashboard import Dashboard, render_report
from househack_crew.demo import DemoCrew, demo_search
from househack_crew.pipeline import scan
from househack_crew.settings import SettingsError

PASSWORD = "correct horse battery"  # noqa: S105


@pytest.fixture
def make(tmp_path, monkeypatch, buyer, market):
    (tmp_path / ".env").write_text("ANTHROPIC_API_KEY=TOP-SECRET")
    report.save(scan(buyer, market, DemoCrew(), demo_search, lambda *_: None), tmp_path / "output")
    started = []
    monkeypatch.setattr(Dashboard, "start_scan", lambda self: started.append(1))
    servers = []

    def start(password=None):
        s = Dashboard("127.0.0.1", 0, tmp_path / "output", password, [])
        s.started = started
        threading.Thread(target=s.serve_forever, daemon=True).start()
        servers.append(s)
        return s

    yield start
    for s in servers:
        s.shutdown()
        s.server_close()


def ask(s, path, method="GET", body=None, **headers):
    c = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=5)
    c.request(method, path, body, headers)
    r = c.getresponse()
    return r.status, r.read().decode()


@pytest.mark.parametrize(
    "path",
    [
        "/digest/../.env",
        "/report/../.env",
        "/report/../../.env",
        "/report/%2e%2e/.env",
        "/report/..%2f.env",
        "/.env",
        "//.env",
        "/report/report_20260101_000000/../../.env",
        "/report/%00",
    ],
)
def test_files_outside_reports_cannot_be_read(make, path):
    """April 2026 bug: /digest/../.env returned the API keys."""
    status, body = ask(make(), path)
    assert status == 404 and "TOP-SECRET" not in body


def test_home_and_report_open(make):
    s = make()
    name = next(s.folder.glob("*.json")).stem
    assert name in ask(s, "/")[1]
    status, body = ask(s, f"/report/{name}")
    assert status == 200 and "100 Sample St NE" in body


def test_password(make):
    s = make(PASSWORD)
    good = base64.b64encode(f"me:{PASSWORD}".encode()).decode()
    bad = base64.b64encode(b"me:wrong").decode()
    assert ask(s, "/")[0] == 401
    assert ask(s, "/", Authorization=f"Basic {bad}")[0] == 401
    assert ask(s, "/", Authorization="Basic !!!")[0] == 401
    assert ask(s, "/", Authorization=f"Basic {good}")[0] == 200


def test_scan_needs_a_form_token(make):
    """April 2026 bug: any visitor, or a link preview, could start a paid scan."""
    s = make()
    assert ask(s, "/scan")[0] == 404
    assert ask(s, "/scan", "POST", "csrf=wrong")[0] == 403 and not s.started
    assert ask(s, "/scan", "POST", f"csrf={s.csrf}")[0] == 303 and s.started


def test_other_host_names_are_refused_locally(make):
    assert ask(make(), "/", Host="evil.example")[0] == 403


def test_open_dashboard_needs_a_strong_password(tmp_path):
    for password in (None, "short"):
        with pytest.raises(SettingsError):
            Dashboard("0.0.0.0", 0, tmp_path, password, [])  # noqa: S104


def test_report_page_escapes_web_text(make):
    s = make()
    d = json.loads(next(s.folder.glob("*.json")).read_text())
    d["leads"][0].update(comment="<script>x</script>", url="javascript:alert(1)")
    page = render_report(d)
    assert "<script>" not in page and "javascript:" not in page
