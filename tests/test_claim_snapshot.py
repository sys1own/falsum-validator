"""The compile attempt log carries the claims and quotes Stage 2 chose (live finding). Zero LLM calls.

A live failure said a claim "cannot be bound to its quote", but the stored diagnostics did not contain the quote, so the failure could
not be diagnosed after the fact.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from hypo_verify.nl.frontend import _claim_snapshot


def _claim(i, quote, role="HYPOTHESIS_CLAIM"):
    return SimpleNamespace(id=i, role=role, predicate_expr="P < 0.03", unit="", source_quote=quote)


def test_the_snapshot_lists_each_claim_with_its_quote():
    snap = _claim_snapshot(SimpleNamespace(intent_items=[_claim("claim_1", "The probability that Z exceeds 3.0 V is below 0.03")]))
    assert snap == [{"id": "claim_1", "role": "HYPOTHESIS_CLAIM", "predicate": "P < 0.03", "unit": "",
                     "source_quote": "The probability that Z exceeds 3.0 V is below 0.03"}]


def test_it_is_bounded():
    snap = _claim_snapshot(SimpleNamespace(intent_items=[_claim(f"c{i}", "q" * 5000) for i in range(40)]))
    assert len(snap) == 12 and all(len(c["source_quote"]) == 300 for c in snap)


def test_it_never_raises():
    assert _claim_snapshot(None) == [] and _claim_snapshot(SimpleNamespace(intent_items=[object()])) == []
    assert _claim_snapshot(SimpleNamespace()) == []


@pytest.mark.asyncio
async def test_a_failing_compile_stores_the_claims_in_its_attempt_log(monkeypatch):
    """End to end offline: the entry of a failing attempt keeps the claims and quotes of the blueprint that failed."""
    from tests.nl.test_frontend_repair_transaction import _broken, _caller
    from tests.fixtures.nl.golden_blueprints import TRACE2_PROMPT
    from hypo_verify.nl.frontend import run_frontend

    monkeypatch.setenv("HYPO_NL_STAGE2", "legacy")
    caller, _calls = _caller([None, None, None])
    res = await run_frontend(TRACE2_PROMPT, mode="research", llm_caller=caller)
    first = res.attempt_log[0]
    expected = [c["source_quote"] for c in _broken()["intent_items"]][:12]
    assert [c["source_quote"][:300] for c in first["claims"]] == [q[:300] for q in expected]
    assert all(set(c) == {"id", "role", "predicate", "unit", "source_quote"} for c in first["claims"])
