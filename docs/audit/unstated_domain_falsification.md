# `VERIFIED_FALSIFICATION` over a box the prompt never states (2026-12-12)

Baseline `main` @ `e0ea9ff`. Offline replays of hand-written `IntentCore` responses, no LLM calls. **Fix applied in the working tree, not
committed** (strict gate and disclosure). Tests: `tests/test_unstated_domain_falsification.py`.

**Confirmed, and it is a soundness bug: a true claim can come out `VERIFIED_FALSIFICATION`.** Not checked: how often a
live model supplies bounds the prompt does not state.

## Cases

| Prompt (claim) | Response supplies | On `main` | With the fix |
|---|---|---|---|
| `y = x + z`, exists `y >= 9` | x in [2, 4], z in [1, 3], `assumed_default` | **falsified** | inconclusive |
| same | same, marked `user_explicit` | **falsified** | inconclusive |
| `y = x`, for all positive x, `y >= 0` | x in [-5, 5] | **falsified** (x = -5) | inconclusive |
| `y = x(10-x)`, x in [0, 10], `y <= max of y` | extremum box [0, 2] | **falsified** (x = 5) | inconclusive |
| `y = x + z with x in [2, 4]`, exists `y >= 9` | z in [1, 3] | inconclusive, by accident | inconclusive |

The fourth case was found while implementing: a `global_max` / `global_min` box is folded into a constant, so no swept
input is left to show that the model invented it, and a stated range on `x` did not help.

## Why (as on `main`)

* The claim's domain is `claim_bounds`, parsed from the prompt (`ir/lower.py:698`, forms `x in [a, b]`, `between`,
  `from .. to`). It is `{}` here, and the contract audit (Q1-Q5) correctly treats x and z as free.
* The certified box falls back to the response's `domain_low` / `domain_high` (`ir/lower.py:722`). Mode 1 and Mode 2B
  refute over that box. Nothing requires it to cover the claim's domain.
* Nothing checks a bound against the prompt. `nl/fidelity.py` check 2 runs one way only (prompt numbers must appear in the
  blueprint, never the reverse). The Stage 2 prompt says "Never invent a bound", unenforced, and the `E_DOMAIN_UNBOUND`
  message in `nl/structure.py` asks the model to invent the far side of a one-sided range.
* `origin` does not reach any gate, and could not be trusted if it did.

## Disclosure (as on `main`)

None. The compiled SciIR kept the assembler's "assumed_default quantity supplied by the model" notes, but
`sciir_to_research_blueprint` built the blueprint ledger from pilot entries only, so the certificate and report were silent.

## The fix

* **Gate** (`CLAIM_DOMAIN_NOT_COVERED`, universal and existence claims). `IhcgGraph.uncovered_claim_inputs()`; the three
  falsification certifiers refuse when it is not empty. An input is covered when the prompt states a range for it lying
  inside its certified range. A fixed-point unknown counts only for existence claims (its range is a root search box).
* **Marking** (sealed graph, omitted when empty): `clock_symbols` is the integration variable of an ODE model;
  `unstated_claim_inputs` names extremum box symbols whose box is not exactly the stated range. Forcing symbols were
  already identified by `forcing_schedule`.
* **Disclosure**: the blueprint ledger now lists every assumed range, and the quantities and relations the model supplied.
  It reaches the certificate and the report.

## What the gate still does not cover

* Assumed constants and one-point ranges (`z = 1` supplied by the model). Disclosed when the response marks them assumed.
* `VERIFIED_DISCOVERY` of a universal claim over an invented or narrowed range, extremum boxes included. Not gated.
* Time horizons and functional windows taken from the response. Two attempts at a false falsification through a short
  horizon ended inconclusive (`EMPTY_MODEL`); not otherwise checked.
* Restrictions stated in words on top of a stated range ("even x in [0, 10]").
* Graphs without `claim_bounds` (a hand-written blueprint): Omega is taken as the claim box, as before.
* It trusts the prompt parser (`x in [a, b]`, `between`, `from .. to`). Other phrasings, such as `0 <= x <= 1`, are
  inconclusive.

## Cost

A claim over an input with no parsed range can no longer be falsified, including a universal claim with a genuine
counterexample.

## Changed test expectations

* `test_abc_chain_forall_bmax_le_02_certifies_falsification` and its two neighbours: the shared prompt now states
  `k2 in [0.5, 1.5]`. Verdicts unchanged.
* `tests/audit/fixtures/P1_wpt_exists.0.json`: `blueprint_digest` only (the blueprint records the extremum box). Claim
  lock and verdicts unchanged.
* The no-box control in `test_existence_falsification_gap.py` had already been replaced by its author.
* One case there, `[x + z->=-6.999999-exists_domain-False]`, now passes because of the gate, so it no longer probes the
  near-corner threshold. Stating its box (`boxed=True`) would restore that.

## Interaction with `existence_falsification_gap.md`

Measured with the gate prototype on a scratch copy, before the fix was applied here: with that patch and the strict gate
together, its false stated-box claims are still falsified and its true claims with an unbounded input stay inconclusive.
That patch is **not** applied. Without the gate it falsified all four true claims tried.

## Verified

* `pytest -m "not live" -n 4` (PYTHONUTF8 empty): 1193 passed, 1 skipped, 6 xfailed.
* `cargo test`: 62 passed. `ruff check hypo_verify tests --select F821,PLW1514`: clean.
