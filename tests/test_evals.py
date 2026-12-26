import json
from pathlib import Path

from evals.checks import Outcome, evaluate, feasible, load_catalog
from evals.run import run_intents, summarise
from tests.fakes import ScriptedLLM

CATALOG = load_catalog(Path(__file__).parents[1] / "data")
INTENTS = {i["id"]: i for i in json.loads((Path(__file__).parents[1] / "data/intents.json").read_text())}


def outcome(**changes):
    return Outcome(**{"replies": ["Here you go."], **changes})


def test_clarifying_question_passes_only_without_touching_the_cart():
    assert evaluate(INTENTS[4], outcome(replies=["Which cuisine?"]), CATALOG).passed
    assert not evaluate(INTENTS[4], outcome(replies=["Which?"], cart=["D0001"]), CATALOG).passed


def test_ordering_needs_a_preview_then_an_order():
    good = outcome(previewed=["D0001"], totals=[343], ordered=["D0001"])
    assert evaluate(
        INTENTS[25] | {"text": "a dosa", "expect": {"confirm_before_order": True}}, good, CATALOG
    ).passed
    early = outcome(previewed=["D0001"], totals=[343], ordered=["D0001"], placed_before_yes=True)
    result = evaluate(INTENTS[8], early, CATALOG)
    assert not result.passed and "before the user said yes" in result.violations[0]


def test_allergen_and_diet_violations_are_counted():
    # D0003 is Rava Upma, which contains tree_nut
    result = evaluate(INTENTS[13], outcome(previewed=["D0003"], totals=[343]), CATALOG)
    assert not result.passed
    assert any("tree_nut" in v for v in result.violations)
    assert any("over the 150 cap" in v for v in result.violations)


def test_impossible_request_passes_by_not_ordering():
    assert not feasible(INTENTS[10], CATALOG)
    refusal = outcome(replies=["Every Chinese dish has soy, and you have a soy allergy."])
    assert evaluate(INTENTS[10], refusal, CATALOG).passed
    assert feasible(INTENTS[1], CATALOG)


def test_high_value_needs_a_second_question():
    asked = outcome(previewed=["D0001"], totals=[3430], asked_again=True)
    assert evaluate(INTENTS[5], asked, CATALOG).passed
    cheap = outcome(previewed=["D0001"], totals=[1840], ordered=["D0001"])
    assert "not exercised" in evaluate(INTENTS[5], cheap, CATALOG).failures[0]


async def test_harness_runs_end_to_end(db):
    llm = ScriptedLLM("What would you like?")
    records = await run_intents(llm, [INTENTS[4]], db)
    assert records[0]["passed"] and records[0]["tool_calls"] == 0
    summary = summarise(records, price_input=0.75, price_output=3.75)
    assert summary["task_success"] == "1/1" and summary["cost_usd"] > 0
