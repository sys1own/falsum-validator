"""Advisory statistical evidence on a sealed Monte Carlo run (P1-7, option A). Zero LLM calls.

The evidence is attached to the result and the report AFTER the verdict and the certificate are final. It must never change
either: the verdict stays what the 8-gate engine decided (a computation with no claim), whatever the statistical statement is.
"""
from __future__ import annotations

import asyncio
import json

import pytest

from hypo_verify.research.epistemic import parse_run_certificate
from hypo_verify.research.mc_replicates import collect_statistical_evidence, plan_from_blueprint, render_statistical_evidence
from tests.audit.authored import claim, core, eq, fn, q
from tests.test_capability_contract import _core_calls, _result_verdict, _run_result

QUOTE = "Does the readout probability rise by at least 0.50?"
TRUE_DIFF = 0.63671875 - 0.0050  # P(Bin(8,.5) > 3) - P(Bin(8,.1) > 3), exact to ~1e-4


def _response(delta: str, *, op: str = ">="):
    quantities = [q("X", "1", "observable", "", low="0", high="8"), q("Y", "1", "observable", "", low="0", high="8")]
    equations = [eq("x", "algebraic_explicit", "X", "rand_binomial(8, 0.5, 1)"), eq("y", "algebraic_explicit", "Y", "rand_binomial(8, 0.1, 2)")]
    functionals = [dict(fn("Pa", "prob_exceed", "X"), level="3"), dict(fn("Pb", "prob_exceed", "Y"), level="3")]
    return core(scientific_domain="ENGINEERING_CTRL", problem_summary="two binomial arms probability contrast",
                archetype_hint="MONTE_CARLO", quantities=quantities, equations=equations, functionals=functionals, question_kind="POLAR",
                claims=[claim("Pa - Pb", op, delta, f"Is the difference at least {delta}?" if op == ">=" else QUOTE, "1",
                              quantifier="point_eval", time_scope="none")])


def _run(delta: str, op: str = ">="):
    quote = f"Is the difference at least {delta}?" if op == ">=" else QUOTE
    return asyncio.run(_run_result(quote, _core_calls(_response(delta, op=op))))


@pytest.mark.parametrize("delta, verdict", [("0.5", "SUPPORTED"), ("0.7", "REFUTED")])
def test_the_evidence_states_the_certified_result_and_never_touches_the_verdict(delta, verdict):
    result = _run(delta)
    assert type(result).__name__ == "ResearchRunState"
    assert _result_verdict(result) == "COMPUTED_NO_CLAIM"  # unchanged: no gate consumed the statistical result
    assert result.status == "COMPUTED_NO_CLAIM"
    parse_run_certificate(result.meaningfulness_certificate)  # the certificate and its receipt are intact
    evidence = result.statistical_evidence
    assert evidence["advisory"] is True and evidence["schema"] == "invar.mc_statistical_evidence.v1"
    [claim_ev] = evidence["claims"]
    assert claim_ev["verdict"] == verdict
    lo, hi = claim_ev["interval"]
    assert lo <= TRUE_DIFF <= hi  # the certified interval encloses the exact difference
    assert claim_ev["provenance"]["engine"] == "native-sciir-mc" and len(claim_ev["provenance"]["model_digest"]) == 64


def test_the_report_labels_the_section_as_advisory_and_not_a_verdict():
    result = _run("0.5")
    assert "## Statistical evidence (advisory, not a verdict)" in result.report
    assert "NOT an epistemic verdict" in result.report and "Clopper-Pearson" in result.report
    assert "Pa - Pb >= 1/2" in result.report and "SUPPORTED" in result.report
    assert result.report.index("Statistical evidence (advisory") > result.report.index("COMPUTED_NO_CLAIM")  # after the verdict section
    assert "VERIFIED_" not in result.report.split("Statistical evidence (advisory")[1]


def test_a_claim_at_the_boundary_is_reported_undecided_not_guessed():
    result = _run("0.6317")  # within the Monte Carlo resolution of the true difference at every scheduled look
    assert result.statistical_evidence["claims"][0]["verdict"] == "UNDECIDED"
    assert _result_verdict(result) == "COMPUTED_NO_CLAIM"


def test_a_model_without_probability_estimands_carries_no_evidence():
    quantities = [q("X", "1", "observable", "", low="0", high="8")]
    resp = core(scientific_domain="ENGINEERING_CTRL", problem_summary="a single binomial count", archetype_hint="MONTE_CARLO",
                quantities=quantities, equations=[eq("x", "algebraic_explicit", "X", "rand_binomial(8, 0.5, 1)")],
                claims=[claim("X", ">=", "0", "The count X is at least 0", "1", quantifier="point_eval", time_scope="none")])
    result = asyncio.run(_run_result("The count X is at least 0", _core_calls(resp)))
    assert getattr(result, "statistical_evidence", None) is None
    assert "Statistical evidence (advisory" not in (result.report or "")


def test_extraction_failures_are_reported_as_advisory_errors_never_raised():
    blueprint = {"symbols": [{"name": "IND_Pa"}, {"name": "IND_Pb"}],
                 "intent_items": [{"id": "c1", "role": "HYPOTHESIS_CLAIM", "predicate_expr": "IND_Pa * IND_Pb >= 0.1"}]}
    out = collect_statistical_evidence("{}", blueprint)
    assert out["error"].startswith("E_CONTRAST_FORM") and out["claims"] == []
    assert "unavailable" in render_statistical_evidence(out)
    no_claim = {"symbols": [{"name": "IND_Pa"}], "intent_items": []}
    assert collect_statistical_evidence("{}", no_claim)["error"] == "NO_PROBABILITY_CLAIM"
    assert collect_statistical_evidence("{}", {"symbols": [], "intent_items": []}) is None
    assert plan_from_blueprint({"symbols": [], "intent_items": []}) is None
    assert render_statistical_evidence(None) == ""


@pytest.mark.parametrize("threshold_text", ["0.5", "0.50", "0.500"])
def test_planning_does_not_depend_on_how_the_threshold_is_written(threshold_text):
    """A probability claim used to become a gated target only when the prompt spelled the number exactly as the model did; it must
    be a statistical claim either way, with no deterministic obligation and no NONTRIVIALITY_UNDECIDED planning failure."""
    quote = f"Does the probability rise by at least {threshold_text}?"
    resp = _response("0.5")
    resp["claims"][0]["source_quote"] = quote
    result = asyncio.run(_run_result(quote, _core_calls(resp)))
    assert type(result).__name__ == "ResearchRunState" and _result_verdict(result) == "COMPUTED_NO_CLAIM"
    assert result.statistical_evidence["claims"][0]["verdict"] == "SUPPORTED"
    assert not any("IND_" in o.expression for o in result.ihcg.obligations)  # no per-draw obligation over a probability


def test_a_claim_mixing_a_probability_with_a_per_draw_quantity_is_refused_at_assembly():
    from hypo_verify.nl.assemble import AssemblyError, assemble_blueprint
    from hypo_verify.nl.core_schema import IntentCore

    resp = _response("0.5")
    resp["claims"][0]["lhs"] = "Pa - X"
    with pytest.raises(AssemblyError, match="E_CONTRAST_MIXED|E_CONTRAST_FORM"):
        assemble_blueprint(IntentCore.model_validate(resp))


def test_the_report_carries_the_advisory_section_and_the_certificate_is_still_valid():
    result = _run("0.5")
    assert "## Statistical evidence (advisory, not a verdict)" in result.report
    cert = parse_run_certificate(result.meaningfulness_certificate)
    assert cert.schema_version == "computation_no_claim.v1" and result.epistemic_verdict == "COMPUTED_NO_CLAIM"
    assert json.dumps(result.statistical_evidence, allow_nan=False)  # JSON-clean for the API payload
