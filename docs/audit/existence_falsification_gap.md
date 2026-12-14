# Why a false claim over an algebraic model can end INCONCLUSIVE_UNVERIFIED (2026-12-12)

Follow-up to section 5 of `addendum_2026-12-12_front_end.md`. Offline replays of hand-written `IntentCore` responses, no
LLM calls. Investigated on `7fadcde`.

**Status.** Cause A is fixed (the repair A1 + A2 below), on top of the stated-domain gate of `76f2131`. Cause B is fixed for
refutation, with the owner's approval on 2026-12-14 (section "B as built"). The measurements below up to that section
describe the tree before B. Tests: `tests/test_existence_falsification_gap.py`.

With the repair in, on top of the gate:

* False claims with a stated box: the three existence cases below are `VERIFIED_FALSIFICATION`. A false "for all" over a
  product is still `IDENTIFIABILITY_FAILED`.
* Offline suite (`-m "not live"`): 1198 passed, 1 skipped, 1 xfailed. The one test that pinned this gap
  (`tests/nl/test_target_schemas.py`) now expects the falsification.
* True claims: 24 runs over 12 claims with and without a stated box, and four that are true only because an input is
  unbounded: no `VERIFIED_FALSIFICATION`.

**The repair depends on the gate.** Without it, the certifiers refute over a box the model's response supplied, and two
refusals the repair removes were accidentally protecting true claims: with only x stated, `x + z >= 9` and `x*z >= 20`
both came out falsified. The first version of this note argued the patch was sound on its own; that was wrong. Do not
revert or weaken the gate without revisiting this.

Model: `y = f(x, z)`, x in [2, 4], z in [1, 3].

As found on `7fadcde`, before any fix:

| Claim | Claim sentence only (*) | Prompt states the box | Cause |
|---|---|---|---|
| exists, `x + z >= 9` | falsified | `FINAL_CLAIM_INFEASIBLE` | A |
| exists, `x*z/(1+x) >= 5` | falsified | `FINAL_CLAIM_INFEASIBLE` | A |
| exists, `x*z >= 20` | `IDENTIFIABILITY_FAILED` | `FINAL_CLAIM_INFEASIBLE` | B, then A |
| for all, `x*z <= 5` | `IDENTIFIABILITY_FAILED` | `IDENTIFIABILITY_FAILED` | B |

(*) With no stated box the inputs are unbounded, so these existence claims are in fact true and "falsified" is wrong.
Only the "box stated" column holds false claims. Since `76f2131` those runs end `CLAIM_DOMAIN_NOT_COVERED`.

There are **two independent causes**. All of it fails closed.

## Cause A (fixed): the observable's model-derived range was used as if it were not the model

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

## Cause B: the identifiability gate required full rank, also to refute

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

## Fix and soundness argument

A1 and A2 are applied. B is described as prototyped; see "B as built".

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

Both rest on the stated-domain gate (`76f2131`). B also relaxes a gate and needs a yes.

**P1.8 note.** The first A1, without the `lo < hi` condition, also turned a false fixed-value claim (`a = 2`, `b = 3`,
`y = a*b >= 10`) into `VERIFIED_FALSIFICATION`, and two tests in `tests/test_fixed_claim_check.py` caught it. That is
option A1 of `p1_8_fixed_value_claims_and_capacity_design.md`, which needs an explicit decision (A2, advisory only, was
built). The condition keeps fixed-input models as they are.

The argument rests on the certified box covering what the prompt claims. `76f2131` enforces that for swept inputs; what
it does not gate (assumed constants and single values, restrictions stated in words, time windows) is listed in
`unstated_domain_falsification.md` and applies here too.

## B as built (2026-12-14)

* **Scope.** A static model (`PARAM_SWEEP`) whose sensitivity analysis ran and found no dead parameter
  (`meaningfulness.collinear_only`). ODE, fixed-point, boundary and Monte Carlo runs are unchanged.
* **Refutation only.** The witness runner builds counterexample evidence for it; the router lets a negative margin reach
  Mode 2A / 2B; `phi_active` accepts a passed falsification certificate. Verification still requires full rank.
* **Third and later inputs.** `ir/lower.py` declares only the first two swept inputs as mechanisms, so a counterexample
  that moved another one was refused (`UNDECLARED_NULL_INTERVENTION`). A swept input held inside its own range is now
  accepted as a point of the claim's box.
* **Measured** (28 offline claims over `x*z`, `x/z`, `a*b*h`, `x^2*z`, with negative ranges, plus the test file): no true
  claim came out `VERIFIED_FALSIFICATION`; `for all x*z <= 5` is falsified, live too. `x*z >= -5.7` first ended
  `COMPUTED_NO_CLAIM`: the lowering renders `-6` as `(-(6.0))`, so grounding did not find it in the quote. Fixed in
  `ir/provenance.py`; a negative threshold now matches only the negative number.
* **What that fix exposed.** A claim on an output that only renames an input (`y = x`, `y >= 1` over `x in [2, 4]`) was
  certified as a discovery; the sign bug had hidden this for negative thresholds. It is now judged like a claim on the
  input (`verify_claim_nontriviality`): implied by the ranges alone, it proves nothing.
* **Not covered.** A collinear model still cannot verify a true claim.

## Seen on the way, not addressed

* **Falsification over a box the prompt never states**: confirmed and followed up in `unstated_domain_falsification.md`.
* A **true** universal claim with a stated box (`x + z <= 8`) is refused at planning as `TAUTOLOGICAL_TARGET /
  DOMAIN_ENTAILED`, again because the observable's range is read as a domain. Fails closed; the repair does not change it.
