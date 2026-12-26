"""The prompts repeat the code's rules in words, so check that the two still agree."""

import re
import runpy
from pathlib import Path

import pytest

from househack_crew.finance import analyze
from househack_crew.pipeline import money
from househack_crew.scoring import WEIGHTS

PROMPTS = Path(__file__).resolve().parents[1] / "prompts"
CORE = (PROMPTS / "core.md").read_text()
BUILD = runpy.run_path(str(PROMPTS / "build.py"))


@pytest.mark.parametrize("name", BUILD["TARGETS"])
def test_prompt_is_up_to_date(name):
    assert (PROMPTS / name).read_text() == BUILD["render"](name)


def test_worked_example_matches_the_code(buyer, market):
    a = analyze(560_000, [1600] * 4, buyer, market.find_jurisdiction("DC", None))
    for figure in (a.housing_payment, a.net_monthly_cost, a.monthly_savings, a.total_cash_needed):
        assert money(figure) in CORE


def test_score_weights_match_the_code():
    assert [int(n) for n in re.findall(r"^\| [A-Z][^|]*\((\d+)\) \|", CORE, re.M)] == list(WEIGHTS.values())
