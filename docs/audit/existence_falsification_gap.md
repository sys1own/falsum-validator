# Why a false claim over an algebraic model can end INCONCLUSIVE_UNVERIFIED (2026-12-12)

Baseline `main` @ `7fadcde`. Follow-up to section 5 of `addendum_2026-12-12_front_end.md`. Offline replays of hand-written
`IntentCore` responses, no LLM calls. **Nothing in the certified path was changed.** Tests:
`tests/test_existence_falsification_gap.py` (on current code: 12 pass, 6 strict xfails).

> **Do not apply the patch on its own. Its soundness argument below was wrong.** The certifiers refute over the certified
> box, and for an input the prompt does not bound, that box comes from the model's response. Two refusals this patch
> removes were accidentally protecting true claims. Measured on claims that are true over the unbounded inputs
> (bounds for x in [2, 4], z in [1, 3] supplied by the response):
>
> | Claim | Stated in the prompt | Today | Repair (A) | A + B |
> |---|---|---|---|---|
> | exists `x + z >= 9` | x only | inconclusive | **falsified** | **falsified** |
> | exists `x*z >= 20` | x only | inconclusive | **falsified** | **falsified** |
> | exists `x*z >= 20` | nothing | inconclusive | inconclusive | **falsified** |
> | exists `x + z >= 9` | nothing | **falsified** | **falsified** | **falsified** |
>
> The last row is already true of today's code. A stated-domain gate (see `unstated_domain_falsification.md`) has to
> land first; this patch and that gate have **not** been tested together.

Model: `y = f(x, z)`, x in [2, 4], z in [1, 3].

| Claim | Claim sentence only (*) | Prompt states the box | Cause |
|---|---|---|---|
| exists, `x + z >= 9` | falsified | `FINAL_CLAIM_INFEASIBLE` | A |
| exists, `x*z/(1+x) >= 5` | falsified | `FINAL_CLAIM_INFEASIBLE` | A |
| exists, `x*z >= 20` | `IDENTIFIABILITY_FAILED` | `FINAL_CLAIM_INFEASIBLE` | B, then A |
| for all, `x*z <= 5` | `IDENTIFIABILITY_FAILED` | `IDENTIFIABILITY_FAILED` | B |

(*) With no stated box the inputs are unbounded, so these existence claims are in fact true and "falsified" is wrong.
Only the "box stated" column holds false claims.

There are **two independent causes**. All of it fails closed.

## Cause A: the observable's model-derived range is used as if it were not the model

The range of `x + z` over the box is [3, 7]. It reaches two gates as a plain bound on `y`.

1. **Contract audit** (`meaningfulness.py`, `_classify`). Q1-Q5 are meant to be answered without the model. When the claim
   box is set, they get `_with_derived_enclosures(claim_box)`, which adds the range of every algebraic observable whose
   inputs are all bounded. The claim box comes from the intervals the prompt states (`ir/lower.py`, `claim_bounds`). So
   with the box stated, `env and y >= 9` is UNSAT and the claim is classed `INFEASIBLE` (contradicts its own premises)
   instead of `INFEASIBLE_UNDER_MODEL` (refuted by the model). The router heals on `INFEASIBLE`, and the nontriviality
   gate reports `FINAL_CLAIM_INFEASIBLE`. With the claim sentence only, the claim box is empty and `y` stays free.
2. **Mode 1** (`falsification.py`, `_run_mode1_locked`). The constraint set includes `domain:y:lo/hi` from the certified
   box, which holds the same range. `{h_user, domain:y:hi}` is already UNSAT, so the minimal core names no `model:`
   constraint and is refused as `UNJUSTIFIED_OR_NONMINIMAL_CORE`. Only the second gate is visible after the first is fixed.
   Mode 1 runs for existence claims only when there are environmental assumptions, so the claim-sentence-only run takes
   Mode 2B, which substitutes the model and ignores the range of `y`.

## Cause B: the identifiability gate requires full rank, also to refute

`default_verification.py` sets `coupling_passed = not dead and rank == len(mechanism_parameters)`. For `y = x*z` (also
`x*z*5`, `a*b*h`) the relative sensitivities of the two parameters are equal at every anchor, so the rank is 1 although
neither parameter is dead. The runner then returns no witness, the router answers `DEGENERATE_UNCOUPLED_STAGE`, and the
certificate reports `IDENTIFIABILITY_FAILED`. This is wider than first reported: it also blocks Mode 2A, so a false
**universal** claim over a product is not falsified either, and a true one can never be verified. `x*z/(1+x)` passes only
because its two sensitivities happen to differ.

This is the code doing what it says, so it is a design decision, not a slip. The native report already separates the two
cases (`active_coupling = no dead parameter`, `dimensionless_group_collinearity` as a flag); Python demands both. The full
rank demand makes sense for "this mechanism is identified". It adds nothing to the soundness of a counterexample or of an
exhaustive refutation.

## Proposed fix and soundness argument

Prototyped on a copy; the patch is not committed.

* **A1** (`_classify`). If a query is UNSAT only with the added ranges, ask it again without them, and take that answer if
  it is SAT. A SAT answer is a concrete model of the query without the model, so it is the correct status; an UNKNOWN keeps
  today's result. This produces no verdict. It only lets a later certifier run. Where it changes Q2, the claim was UNSAT over
  the whole claim box under an outward-rounded enclosure of the model, so the claim really is false there. It applies only
  when some claim-box interval has `lo < hi`: see the P1.8 note below.
* **A2** (Mode 1). If the minimal core names no `model:` constraint, extract it again without the ranges of observables
  that the model defines and the user did not bound. UNSAT of a subset implies UNSAT of the full set, the core must still
  contain `h_user` and a `model:` constraint and be minimal, and the branch runs only where no certificate was issued before.
* **B** (runner, router, `phi_active`). When the margin is negative beyond its uncertainty and no parameter is dead, let a
  collinear model reach Mode 2A / 2B, and accept a passed falsification certificate for `phi_active`. Both certifiers
  establish the refutation from the model and the box; neither uses the sensitivity rank. Verification and boundary routes
  are unchanged.

Neither A nor B may land before the stated-domain gate (warning above). B also relaxes a gate and needs a yes.

**P1.8 note.** The first A1, without the `lo < hi` condition, also turned a false fixed-value claim (`a = 2`, `b = 3`,
`y = a*b >= 10`) into `VERIFIED_FALSIFICATION`, and two tests in `tests/test_fixed_claim_check.py` caught it. That is
option A1 of `p1_8_fixed_value_claims_and_capacity_design.md`, which needs an explicit decision (A2, advisory only, was
built). The condition keeps fixed-input models as they are.

Limit of the argument: Mode 1 and 2B refute over the certified box. The core lowering makes it equal to the claim box for
claim-bounded symbols, but `IhcgGraph` allows a wider claim box. That exposure exists today (an empty claim box reaches the
same certifiers); requiring `claim_bounds` within `omega` for falsification would close it and is not in the patch.

## Measured on the prototype

* A1 + A2: the three stated-box cases become `VERIFIED_FALSIFICATION`.
* A1 + A2 + B: the product cases too.
* 24 runs over true claims (12 claims, with and without a stated box; corner and near-corner thresholds): no
  `VERIFIED_FALSIFICATION`. Those claims are true over the box; the runs did not cover claims that are true only because
  an input is unbounded, which is where the patch fails (warning above).
* With the corrected test file, the two `test_true_claim_with_one_input_unbounded_is_never_falsified` cases fail on the
  patched copies, with the repair alone and with A + B.
* Offline suite (`-m "not live"`), on `7fadcde`, with the first version of the new test file: apart from its strict xfails turning into XPASS, exactly one test
  fails, with A1 + A2 and with all three (1178 passed, 1 skipped). It is
  `tests/nl/test_target_schemas.py::test_an_existence_form_never_corroborates_a_false_claim`, which pins this very gap.
  Landing the fix means updating that assertion and removing the xfail markers it satisfies.

## Seen on the way, not addressed

* **Falsification over a box the prompt never states**: confirmed and followed up in `unstated_domain_falsification.md`.
* A **true** universal claim with a stated box (`x + z <= 8`) is refused at planning as `TAUTOLOGICAL_TARGET /
  DOMAIN_ENTAILED`, again because the observable's range is read as a domain. Fails closed; the patch does not change it.
