"""Pin-down of the P1-8 Part B grounding failure (no rule change). Zero LLM calls.

`bind_obligation_provenance` compares the expression's numbers NUMERICALLY (Decimal) but the recorded claim thresholds against the
quote's numbers as exact TEXT. A claim whose predicate spells the threshold differently from the quote ("0.5" vs "0.50", "0.50" vs
"+0.50", "0.1" vs "1e-1") is therefore not grounded and the run is claimless, although the value is the one the user wrote.
The xfail tests state the intended behaviour and flip (strict) when the comparison is made numeric; the control tests must keep
passing after any fix, because a genuinely different number must never ground.
"""
from __future__ import annotations

import pytest

from hypo_verify.ir.provenance import bind_obligation_provenance


def _class(quote: str, expression: str, thresholds: list[str]) -> str:
    prompt = f"Does the gain g increase, that is, is {quote}?"
    out = bind_obligation_provenance(
        prompt, {"id": "c", "expression": expression,
                 "provenance": {"origin": "USER_PROMPT", "quote": quote, "thresholds": thresholds, "span": None}},
        question_kind="POLAR")
    return out["obligation_class"]


def test_control_identical_spelling_grounds():
    assert _class("g is at least 0.50", "g >= 0.50", ["0.50"]) == "HYPOTHESIS_TARGET"


@pytest.mark.parametrize("value", ["0.6", "0.05", "5.0", "-0.50"])
def test_control_a_genuinely_different_number_never_grounds(value):
    assert _class("g is at least 0.50", f"g >= {value}", [value]) == "AUXILIARY"


@pytest.mark.xfail(strict=True, reason="P1-8 B: thresholds are compared as text, the expression as a number")
@pytest.mark.parametrize("quote, expression, thresholds", [
    ("g is at least 0.50", "g >= 0.5", ["0.5"]),          # trailing zero dropped by the predicate
    ("g is at least 0.5", "g >= 0.50", ["0.50"]),         # trailing zero added by the predicate
    ("g is at least +0.50", "g >= 0.50", ["0.50"]),       # explicit plus sign in the prompt (the test_4 wording)
    ("g is at least 1e-1", "g >= 0.1", ["0.1"]),          # scientific notation in the prompt
])
def test_numerically_equal_threshold_should_ground(quote, expression, thresholds):
    assert _class(quote, expression, thresholds) == "HYPOTHESIS_TARGET"


def test_the_fidelity_pass_records_no_thresholds_so_it_grounds_where_lowering_does_not():
    """Why two passes disagree on one claim: nl/fidelity.py and nl/normalize.py bind with thresholds=[] (the subset test is then
    vacuous), while nl/lower_sciir.py records the predicate's own spelling."""
    assert _class("g is at least +0.50", "g >= 0.50", []) == "HYPOTHESIS_TARGET"
    assert _class("g is at least +0.50", "g >= 0.50", ["0.50"]) == "AUXILIARY"
