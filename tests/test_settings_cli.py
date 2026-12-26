import json
from pathlib import Path

import pytest

from househack_crew.cli import main
from househack_crew.settings import SettingsError, load_buyer, load_market

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def in_copy_of_repo(tmp_path, monkeypatch):
    (tmp_path / "config").symlink_to(ROOT / "config")
    monkeypatch.chdir(tmp_path)


@pytest.mark.parametrize("name", ["dc-md", "TEMPLATE"])
def test_market_files_load(name):
    assert load_market(name).jurisdictions


def test_jurisdiction_comes_from_the_address(market):
    assert market.find_jurisdiction("DC", "Washington").name == "Washington DC"
    assert market.find_jurisdiction("md", "HYATTSVILLE").name == "Prince George's County MD"
    assert market.find_jurisdiction("MD", "Frederick") is None
    assert market.find_jurisdiction(None, "Washington") is None


def test_misspelled_setting_is_an_error(tmp_path):
    text = (ROOT / "config/buyer.example.yaml").read_text().replace("max_cash", "max_csh")
    (tmp_path / "b.yaml").write_text(text)
    with pytest.raises(SettingsError, match="max_csh"):
        load_buyer(str(tmp_path / "b.yaml"))


def test_demo_needs_no_keys(capsys):
    assert main(["demo"]) == 0
    assert "100 Sample St NE" in capsys.readouterr().out and list(Path("output").glob("*.md"))


def test_calc(capsys):
    assert (
        main(
            ["calc", "--price", "550000", "--beds", "1,1,1,1", "--state", "DC", "--buyer", "config/buyer.example.yaml"]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["units"] == 4


@pytest.mark.parametrize(
    "args,message",
    [
        (["calc", "--price", "1", "--beds", "1", "--state", "DC"], "2 to 4 units"),
        (["calc", "--price", "1", "--beds", "x,1", "--state", "DC"], "separated by commas"),
        (["calc", "--price", "1", "--beds", "9,9", "--state", "DC"], "Add --rents"),
        (["calc", "--price", "1", "--beds", "1,1", "--state", "TX"], "matches"),
        (["scan"], "Set LLM_MODEL"),
        (["scan", "--market", "nowhere"], "not found"),
    ],
)
def test_mistakes_get_plain_errors(args, message, capsys):
    assert main(args) == 2
    err = capsys.readouterr().err
    assert message in err and "Traceback" not in err
