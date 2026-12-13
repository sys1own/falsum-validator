"""A question that asks for a UNIQUE stable equilibrium is not answered by finding one of several.

Zero LLM calls: the forms are authored and replayed through the real compiler and pipeline.
"""
from __future__ import annotations

import asyncio

import pytest

from hypo_verify.research.equilibria import asks_uniqueness
from tests.test_capability_contract import _core_calls, _run_result


def _run(wording: str, balance: str):
    quote = f"Does there exist {wording} x in [0, 4] with x >= 0.5"
    prompt = f"{quote} of 0 = {balance}, where a = 1?"
    form = dict(
        schema_version="invar.form.fixed_point.v1", reasoning_notes="", verdict="FORMALISED", note="",
        problem_summary="cubic", scientific_domain="MATHEMATICS",
        parameters=[dict(name="a", unit="1", value="1", sign="unspecified", origin="user_explicit")], searched=[],
        unknowns=[dict(name="x", unit="1", low="0", high="4")],
        balances=[dict(unknown="x", kind="zero_balance", expr=balance)],
        formulas=[], conditions=[dict(lhs="x", op=">=", rhs="0.5")], claim_unit="1", source_quote=quote)
    return asyncio.run(_run_result(prompt, _core_calls(form)))


BISTABLE = "-(x - a) * (x - 2) * (x - 3)"  # stable at 1 and 3, unstable at 2
ONE_ROOT = "a - x"


@pytest.mark.serial
@pytest.mark.parametrize("wording, balance, verified", [
    ("a unique stable equilibrium", BISTABLE, False),
    ("exactly one stable equilibrium", BISTABLE, False),
    ("a stable equilibrium", BISTABLE, True),
    ("a unique stable equilibrium", ONE_ROOT, True),
])
def test_uniqueness_is_proven_before_it_is_certified(wording, balance, verified):
    result = _run(wording, balance)
    assert (result.epistemic_verdict == "VERIFIED_DISCOVERY") is verified, result.epistemic_verdict
    if not verified:
        assert result.meaningfulness_certificate.positive_certificate.failure_reason == "UNIQUE_EQUILIBRIUM_NOT_PROVEN"


def test_uniqueness_wording():
    assert asks_uniqueness("Does this system admit a unique, locally asymptotically stable equilibrium?")
    assert not asks_uniqueness("Does there exist a stable equilibrium?")
