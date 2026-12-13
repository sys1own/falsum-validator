"""'Is there a stable equilibrium in these ranges?' is decided by the model, and only that question skips the tautology gate.

Zero LLM calls: the forms are authored and replayed through the real compiler and pipeline.
"""
from __future__ import annotations

import asyncio

import pytest

from hypo_verify.research.meaningfulness import asks_only_existence
from tests.test_capability_contract import _core_calls, _run_result


def _run(balance: str, *, adjective: str = "stable", extra: str = "", a: str = "1"):
    quote = f"Does this system admit a {adjective} equilibrium within the box x in [0.5, 4.0]"
    prompt = f"Consider the reactor dx/dt = {balance} with a = {a}{extra}. {quote}?"
    form = dict(
        schema_version="invar.form.fixed_point.v1", reasoning_notes="", verdict="FORMALISED", note="",
        problem_summary="existence", scientific_domain="MATHEMATICS",
        parameters=[dict(name="a", unit="1", value=a, sign="unspecified", origin="user_explicit")], searched=[],
        unknowns=[dict(name="x", unit="1", low="0.5", high="4.0")],
        balances=[dict(unknown="x", kind="zero_balance", expr=balance)],
        formulas=[], conditions=[dict(lhs="x", op=">=", rhs="0.5"), dict(lhs="x", op="<=", rhs="4.0")], claim_unit="1",
        source_quote=quote)
    return asyncio.run(_run_result(prompt, _core_calls(form)))


@pytest.mark.serial
@pytest.mark.parametrize("adjective, balance", [("stable", "a - x"), ("unique stable", "a - x")])
def test_an_existing_equilibrium_is_verified(adjective, balance):
    result = _run(balance, adjective=adjective)
    assert result.epistemic_verdict == "VERIFIED_DISCOVERY", result
    assert result.meaningfulness_certificate.positive_certificate.mode == "FIXED_POINT_KRAWCZYK_HURWITZ"


def _outcome(result) -> str:
    certificate = result.meaningfulness_certificate
    positive = getattr(certificate, "positive_certificate", None)
    return " ".join(str(part) for part in (result.epistemic_verdict, getattr(positive, "failure_reason", None),
                                           (getattr(certificate, "diagnostics", None) or {}).get("error")))


@pytest.mark.serial
@pytest.mark.parametrize("case, expected", [
    (dict(balance="a - x", a="5"), "VERIFIED_FALSIFICATION"),                       # the root is outside the range
    (dict(balance="(x - a) * (x + a)", a="2"), "VERIFIED_FALSIFICATION"),           # the only root is unstable
    (dict(balance="(x - a)^2 + 1"), "VERIFIED_FALSIFICATION"),                      # no real root at all
    (dict(balance="-(x - a) * (x - 2) * (x - 3)", adjective="unique stable"), "UNIQUE_EQUILIBRIUM_NOT_PROVEN"),
    (dict(balance="a - x", extra=", with x greater than a"), "TAUTOLOGICAL_TARGET"),  # the form dropped a requirement
])
def test_nothing_else_is_verified(case, expected):
    result = _run(**case)
    assert result.epistemic_verdict != "VERIFIED_DISCOVERY"
    assert expected in _outcome(result), _outcome(result)


def test_only_an_equilibrium_existence_claim_over_its_own_ranges_qualifies():
    equations = {"res_x": {"kind": "FIXED_POINT_RESIDUAL", "state_symbol": "x"}}
    ranges = {"x": (0.0, 4.0), "a": (1.0, 1.0)}
    ask = lambda claim, archetype="FIXED_POINT", quantifier="EXISTS": asks_only_existence(
        archetype, quantifier, equations, ranges, [claim])
    assert ask("x >= 0") and ask("x <= 4 and x >= 0") and ask("-1 < x") and ask("x < 5")
    assert not ask("x >= 1.5")          # a real threshold is judged by the usual gates
    assert not ask("x > 0")             # the closed range reaches 0
    assert not ask("a >= 1")            # not an unknown
    assert not ask("x * x >= 0")        # true for every value, not a range
    assert not ask("x >= 0", archetype="PARAM_SWEEP")
    assert not ask("x >= 0", quantifier="FORALL")
