"""Short sums with literal bounds are unrolled into explicit terms (P1-7 item 4); everything else fails closed."""
from __future__ import annotations

import asyncio

import pytest

from hypo_verify.nl.assemble import AssemblyError, assemble_blueprint
from hypo_verify.nl.core_schema import IntentCore
from hypo_verify.nl.sum_unroll import SumUnrollError, has_indexed_sum, unroll_sums
from tests.audit.authored import claim, core, eq, fn, q
from tests.test_capability_contract import _core_calls, _result_verdict, _run_result
from tests.test_rand_binomial import _compile, _slot_mean, _with


def test_a_sum_becomes_exactly_its_explicit_terms():
    text, n = unroll_sums("sum_{i=1}^{4} (i * x)")
    assert n == 4 and text == "(((1) * x) + ((2) * x) + ((3) * x) + ((4) * x))"
    assert unroll_sums("\\sum_{k=2}^{3} (k)")[0] == "(((2)) + ((3)))"
    assert unroll_sums("no sum here")[0] == "no sum here" and not has_indexed_sum("no sum here")


def test_bounds_may_be_declared_integer_constants_and_outer_indices():
    assert unroll_sums("sum_{k=0}^{M} (k)", {"M": 2})[1] == 3
    text, n = unroll_sums("sum_{k=1}^{3} (sum_{j=0}^{k-1} (j))")
    assert n == 9  # 3 outer + (1 + 2 + 3) inner terms; the inner bound depends on the outer index


@pytest.mark.parametrize("bad", [
    "sum_{i=1}^{4} i * x",            # unparenthesised body: where it ends is ambiguous
    "sum_{i=1}^{n} (i)",              # symbolic bound
    "sum_{i=1}^{2.5} (i)",            # non-integer bound
    "sum_{i=1}^{65} (i)",             # over the per-sum limit
    "sum_{i=3}^{1} (i)",              # empty
    "sum_{i=1}^{3} (i",               # unbalanced
    "sum_{i=1}^{__import__('os')} (i)",  # not integer arithmetic
    "sum_{i=1}^{8} (sum_{j=1}^{64} (sum_{k=1}^{64} (1)))",  # nested blow-up
])
def test_anything_unreadable_or_unbounded_fails_closed(bad):
    with pytest.raises(SumUnrollError):
        unroll_sums(bad)


def test_the_unrolled_sum_has_the_exact_numeric_value():
    text, _ = unroll_sums("sum_{i=1}^{10} (i * i) + sum_{k=0}^{3} (pow(2, k))")
    ir = _compile([q("G", "1", "observable", "", low="0", high="1000"), q("R", "1", "observable", "", low="0", high="1")],
                  [eq("g", "algebraic_explicit", "G", text), eq("r", "algebraic_explicit", "R", "rand_uniform01()")])
    assert _slot_mean(_with(ir, 4), "G") == pytest.approx(385 + 15)  # sum of squares 1..10 + (1 + 2 + 4 + 8)


def test_unrolled_random_terms_are_independent_draws():
    """Sixteen Bernoulli(0.3) trials: mean 4.8 and E[C^2] = 26.4 when independent (76.8 if the 16 copies were one draw)."""
    text, _ = unroll_sums("sum_{i=1}^{16} (step(rand_uniform01() - 0.7))")
    ir = _compile([q("C", "1", "observable", "", low="0", high="16"), q("V", "1", "observable", "", low="0", high="256")],
                  [eq("c", "algebraic_explicit", "C", text), eq("v", "algebraic_explicit", "V", "C * C")])
    j = _with(ir, 20000)
    assert _slot_mean(j, "C") == pytest.approx(4.8, abs=0.05)
    assert _slot_mean(j, "V") == pytest.approx(26.4, abs=0.4)


def _sum_core(rhs: str, params=("16",)):
    qs = [q("M", "1", "parameter", params[0]), q("C", "1", "observable", "", low="0", high="64")]
    return IntentCore.model_validate(core(quantities=qs, equations=[eq("count", "algebraic_explicit", "C", rhs)], functionals=[],
                                          archetype_hint="MONTE_CARLO", question_kind="COMPUTE", claims=[]))


def test_assembly_unrolls_with_declared_integer_constants_and_records_a_note():
    result = assemble_blueprint(_sum_core("sum_{i=1}^{M} (step(rand_uniform01() - 0.5))"))
    rhs = next(e.rhs for e in result.blueprint.equations if e.lhs == "C")
    assert "sum_" not in rhs and rhs.count("rand_uniform01()") == 16
    assert "unrolled_sum:count:16_terms" in result.notes


def test_assembly_refuses_a_non_integer_constant_bound_with_the_rule():
    with pytest.raises(AssemblyError, match="integer"):
        assemble_blueprint(_sum_core("sum_{i=1}^{M} (i)", params=("2.5",)))


def test_a_stochastic_resonance_array_written_as_sixteen_explicit_comparators_gets_the_certified_interval():
    """The prompt's array, as a sum of 16 independent comparator draws (no closed-form p needed); analytic gain 0.8942."""
    from tests.test_mc_statistical_evidence import SR_PROMPT, SR_QUOTE, _exact_discrimination

    def count(name: str, s: float, sigma: float):
        return eq(f"eq_{name}", "algebraic_explicit", name, f"sum_{{i=1}}^{{M}} (step({s} + {sigma} * rand_normal01() - 0.5))")

    names = ["C1_lo", "C2_lo", "C1_hi", "C2_hi"]
    quantities = [q("M", "1", "parameter", "16"), *[q(n, "1", "observable", "", low="0", high="16") for n in names]]
    equations = [count("C1_lo", 0.25, 0.02), count("C2_lo", 0.40, 0.02), count("C1_hi", 0.25, 0.20), count("C2_hi", 0.40, 0.20)]
    functionals = [dict(fn("P_lo", "prob_exceed", "C2_lo - C1_lo"), level="0"), dict(fn("P_hi", "prob_exceed", "C2_hi - C1_hi"), level="0")]
    response = core(scientific_domain="ENGINEERING_CTRL", problem_summary="stochastic resonance of a 16-comparator threshold array",
                    archetype_hint="MONTE_CARLO", question_kind="POLAR", quantities=quantities, equations=equations, functionals=functionals,
                    claims=[claim("P_hi - P_lo", ">=", "0.50", SR_QUOTE, "1", quantifier="point_eval", time_scope="none")])
    result = asyncio.run(_run_result(SR_PROMPT, _core_calls(response)))
    assert type(result).__name__ == "ResearchRunState" and _result_verdict(result) == "COMPUTED_NO_CLAIM"
    [ev] = result.statistical_evidence["claims"]
    truth = _exact_discrimination(0.20) - _exact_discrimination(0.02)
    assert ev["verdict"] == "SUPPORTED" and ev["interval"][0] <= truth <= ev["interval"][1]
