# P1-8 Part B: grounding a claim over a derived quantity (design draft, nothing implemented)

Status: draft for a user decision. No code, schema, gate or manifest change accompanies this note.
Follows `p1_8_fixed_value_claims_and_capacity_design.md` (Part B there is the short form; this is the working design).

## 1. The problem in one paragraph

A claim is graded only if every number in its lowered expression appears in the prompt quote it cites
(`ir/provenance.py:bind_obligation_provenance`: `expression_numbers <= quote_numbers`). Otherwise the obligation is `AUXILIARY` and the
run is claimless (`COMPUTED_NO_CLAIM`). The rule exists so a model cannot smuggle a number the user never wrote into the claim. It
misfires when the claim reads a DERIVED quantity whose definition was expanded by the compiler, because `ir/lower.py:_inline_lets`
substitutes the definition into the claim text before grounding, and the compiler-generated literals (a `comb(n,k)` integer, an
unrolled index, a hoisted `BPR_n` probability) are not in the prompt.

## 2. Pin-down result (reproduced, zero LLM calls; tests in `tests/test_threshold_grounding.py`)

**The failure on the exact M = 8 model is NOT the inlined constants. It is a text-versus-number comparison.**
`bind_obligation_provenance` requires `set(provenance.thresholds) <= quote_numbers` as exact STRINGS, while the expression's numbers are
compared as `Decimal`. The thresholds come from the claim predicate's own spelling (`nl/lower_sciir.py`, `_NUMBER.findall(predicate)`)
and the quote numbers include any sign, so a numerically identical threshold written differently does not ground:

| prompt quote | predicate | result |
|---|---|---|
| `0.50` | `>= 0.50` | grounded |
| `0.50` | `>= 0.5` | AUXILIARY (trailing zero dropped) |
| `0.5` | `>= 0.50` | AUXILIARY (trailing zero added) |
| `+0.50` | `>= 0.50` | AUXILIARY (explicit sign; the `test_4` wording "by at least +0.50") |
| `1e-1` | `>= 0.1` | AUXILIARY (scientific notation) |
| `0.50` | `>= 0.6`, `0.05`, `5.0`, `-0.50` | AUXILIARY (correct: a different number must never ground) |

**Why two passes disagreed:** `nl/fidelity.py` and `nl/normalize.py` bind with `thresholds = []`, so the subset test is vacuously true and
they say `HYPOTHESIS_TARGET`; the authoritative lowering pass in `nl/lower_sciir.py` records the predicate's spelling and says
`AUXILIARY`. The claim then lowers as an auxiliary obligation and the run is claimless.

**Consequence for the design.** This is a smaller, safer fix than B1 and independent of it: compare thresholds numerically, as the
expression already is (`Decimal(t) in {Decimal(q)}`, same sign handling). It admits no new number, because the expression check
already is numeric and the threshold set is still required to be a subset of the quote's values. It does not touch derived constants.
The inlined-coefficient failure described in section 1 of the parent note still applies to claims over `let`-bound derived quantities
and remains the job of B1; it has not been re-measured here.

The four `xfail(strict)` cases state the intended behaviour and will fail loudly (flip) when the comparison is made numeric; the
controls (identical spelling grounds; a different number never grounds) must keep passing.

## 3. Options

### B0. Compare thresholds numerically (new; recommended first, independent of B1)
Change `set(thresholds) <= quote_numbers` to a comparison of `Decimal` values with the sign normalised the same way the expression side
already is. Soundness: the set of admitted numbers is exactly the set of numbers already admitted on the expression side; the
smuggling controls in `tests/test_threshold_grounding.py` must stay green. Touches `ir/provenance.py` only, but it is the grounding
rule, so it needs your approval like any certification-path change.

### B1. Ground the claim's own numbers; record compiler-generated constants separately (recommended, after the pin-down)
1. Ground the claim against its expression BEFORE `let` inlining: the claim `P_hi - P_lo >= 0.95` has one number, `0.95`, which is quoted.
2. Model-internal literals must still each be justified, by one of: quoted in the prompt; ledgered with an origin; or a new origin
   `COMPILER_DERIVED` for literals produced by deterministic expansion (`comb(n,k)` coefficients, unrolled indices, hoisted `BPR_n`).
   Each such literal records its generator and inputs (for example `comb(8,3)`), so replay regenerates it and compares.
3. An LLM-written literal keeps requiring a quote or a ledger origin. Only the compiler's own expansion can mint `COMPILER_DERIVED`.

Touches: `ir/provenance.py` (origin enum, rule), `ir/lower.py` (grounding order), `nl/sum_unroll.py` (emit generator records),
the Claim Lock domain separation (the lock must still cover the claim and its threshold exactly as quoted), and
`nl/fidelity.py` (invented model constants must still be ledgered).

### B2. Relax the rule generally
Rejected: weakens the anti-smuggling property for every target.

### B3. Leave as is
A true or false claim over a derived quantity stays claimless. With A2 the user still gets the advisory `HOLDS` / `REFUTED` and the
enclosure, which is the honest ceiling (a true claim can never be `VERIFIED_DISCOVERY` anyway). B1 only matters if A1 (a certified
verdict for a false fixed-value claim) is approved, because A1 needs the claim to be a graded target.

## 4. Soundness requirements for B1

- **Smuggling control (must fail):** a model whose definition contains a hand-written literal not in the prompt (for example
  `y = 0.97 * x`, claim `y >= 5`) must stay `AUXILIARY`. A literal that merely LOOKS compiler-derived but was written by the model
  (spoofed generator record) must also stay `AUXILIARY`: the generator record is produced and verified by the compiler, never accepted
  from the draft.
- **Replay:** every `COMPILER_DERIVED` literal is regenerated from its recorded generator during replay and must match bit for bit;
  a mismatch fails the run closed.
- **Claim Lock:** the lock digest is unchanged for a claim whose own numbers are unchanged, and changes if the threshold changes.
- **Vault:** manifest v2 receipts still verify; the derived-constant records are covered by the receipt, not an unsigned side channel.
- **No verdict widening:** B1 alone changes which obligations are graded, so it can move a run from `COMPUTED_NO_CLAIM` to a graded
  verdict. Every graded outcome must still pass the 8 gates unchanged. A false-verdict control suite (true claim never refuted,
  boundary claim never refuted, spoofed constant never grounded) is part of acceptance.

## 5. Acceptance

All offline gates green (`cargo test --release`, `ruff --select F821,PLW1514`, `pytest -m "not live"`, `tests/test_import_dag.py`);
no new `eval`/`exec`; DAG unchanged; the pin-down test from section 2 fails before the change and passes after it; the smuggling and
spoof controls above; `vault verify` passes on a graded run. End to end: the M = 8 exact model with claim "at least 0.95" is a graded
target (not claimless) and, with A1, the only route to `VERIFIED_FALSIFICATION` for it.

## 6. Decision requested

1. Approve B0 (numeric threshold comparison; one function, the strict xfail tests become ordinary tests). Recommended.
2. Then decide whether B1 is still needed (re-measure a claim over a `let`-bound derived quantity after B0), and whether to pair it with A1.

## 7. Update: B0 implemented, and what it changed (read this)

**Built.** `ir/provenance.py`: the recorded thresholds and the expression's numbers are both compared by `Decimal` VALUE against the
quote's values (`_decimal`; an unparseable numeral is `None`, which never matches, so it fails closed). The four former `xfail`
cases are ordinary passing tests, and new smuggling controls pass: a different number, a number outside the quote in either the
expression or the threshold list, an unparseable threshold, and partial overlap all stay `AUXILIARY`.

**Consequence 1: claims that used to be silently ungrounded are now graded targets, and the engine's existing limits apply to them.**
The exact M = 8 stochastic-resonance model used to run as a claimless computation (`COMPUTED_NO_CLAIM`) because its claim "+0.50" did
not match the predicate's "0.50" as text. It now grounds, and the engine treats it as the fixed-value claim it is:
- a TRUE claim ("at least +0.50") ends `TAUTOLOGICAL_TARGET` (the model entails it), as a planning failure;
- a FALSE claim ("at least +0.95") ends `NONTRIVIALITY_UNDECIDED` (the solver exhausts its time budget on the large expression);
- neither is ever verified or falsified (A1 would be needed), and both are fail-closed.
This is the correct behaviour for a grounded claim, but it removes a side benefit: the computed `P_hi`/`P_lo` values no longer appear
for a run that states such a claim. To limit the loss, the advisory claim check (A2) is now also attached to the
`NONTRIVIALITY_UNDECIDED` failure (it was already on one `TAUTOLOGICAL_TARGET` path), so the false claim reports
"REFUTED (enclosure of the left side [0.765822765, 0.765822765])". The other `TAUTOLOGICAL_TARGET` paths
(claim-fidelity check and blueprint preflight, message "TRIVIAL_DEDUCIBLE_WITHOUT_MODEL") now carry it too (section 9). With no claim (a compute-only request) the values and real enclosures are
reported as before.

**Consequence 2: B0 exposed a latent hole that the text mismatch had been masking.** A hand-written per-draw claim over sampled
indicators (`Gap >= 0.5`, `Gap = Ihi - Ilo`) was previously ungrounded by accident when the prompt said "0.50" and the predicate "0.5".
It now grounds. Planning refuses it (`NONTRIVIALITY_UNDECIDED`, fail closed), so no verdict is produced and no probability is judged on
one replicate, and the test asserts that. The root issue, that `is_statistical_claim` recognises only estimand-derived indicators
(`IND_*`) and not hand-written ones, is unchanged; it should be closed by making a claim over a sampled quantity ineligible for a
per-draw obligation, and is a follow-up for the P1-7 contrast form.

**Not re-measured.** B1 (`COMPILER_DERIVED` constants for claims over `let`-bound derived quantities) is still unmeasured; B0 did not
touch it.

## 8. Update: the sampled-claim gap is closed

`nl/assemble.py` now refuses, at assembly, any comparison claim that reads a quantity depending on a random draw, with the typed
message `E_CLAIM_OVER_SAMPLED_QUANTITY` (kept under the 300 characters `nl/sample.py` forwards to the Stage 2 re-ask, so a live model is
told to use a `prob_exceed` functional instead). "Depends on a random draw" is `nl/contrast.py:sampled_names`: declared random
variables and every equation target whose right side contains a sampler call, closed to a fixed point over definitions; purely
lexical and conservative. A pure probability-estimand claim (`IND_*` only) is exempt (certified statistically); a claim mixing an
indicator with a per-draw quantity is refused; a fixed-input claim inside a sampling model and every deterministic model are
unaffected (tested). This holds whether the 0/1 indicators are hand-written or estimand-derived, so the per-draw obligation can no
longer be created, instead of being caught late by the nontriviality solver.

Test fixtures that used a placeholder claim over a sampled quantity to build a model now use a compute-only request, which says what
they mean. Suite: 1064 passed, 1 skipped.

## 9. Update: the advisory is on every TAUTOLOGICAL_TARGET and NONTRIVIALITY_UNDECIDED site

`research/sealed_plan.py` has four places that refuse a grounded claim (obligation classifier, claim-fidelity check, blueprint
preflight, nontriviality). All four now append the advisory fixed-input claim check through one helper (`_with_advisory`); the failure
code, the typed error and the verdict are unchanged, and any problem in the advisory leaves the message as it was. The true M = 8
claim, refused at the claim-fidelity site, now reports "HOLDS" with the left-side enclosure (tested). The blueprint-preflight site uses
the same helper but no fixture reaches it, so it is untested directly.

## 10. Update: an advisory target for claims about a fixed value

The live sweep showed the planner had no target for a claim about a fixed value (a closed-form Gaussian tail), so it labelled it
`COMPUTE_ONLY` ("nothing is asserted"); that label reached the Stage 2 compiler, and the planner's brief failed to compile
(`NL_UNGROUNDED_CLAIM`). `ir/capabilities.py` now has a second advisory target, `FIXED_VALUE_CLAIM_CHECK` (ALGEBRAIC_CLOSURE,
verdict `INCONCLUSIVE_UNVERIFIED`, never a certified verdict). Each advisory target carries its own wording (`result_phrase`,
`prompt_line`, `planner_rule`, `compiler_line`, `evidence_note`) so the two never inherit each other's text; the Monte Carlo
wording is unchanged and a closed-form probability is explicitly sent to the new target. `infer_target_id` maps a compiled
ALGEBRAIC_CLOSURE model that has a claim to it (a pure computation stays `COMPUTE_ONLY`). The planner is told to state the formula
once and the one claim, with no auxiliary quantity (the brief that failed asked for a standardised deviation and an erfc form).
Planner block 1529 tokens (limit 1560). Offline only: whether a live planner now writes a brief that compiles has not been re-run.

## 11. Update: live run of the new target, and the retrieval-numeral finding

One live plan-and-run of the Gaussian-tail prompt (core compiler): the plan now matches `FIXED_VALUE_CLAIM_CHECK` (`OPTIMAL_DIRECT`),
so the routing fix works, but the brief did not compile. The stored diagnostics show the real cause: attempts 1 and 2 had no diagnostics
and their repairs were rejected for rewriting equations that do not exist (`eq1`, `eq_prob`); at attempt 3 the fidelity gate raised
`E_NUMERIC_LITERAL_LOST` for `2.0`, which appeared only in the brief's Literature Retrieval Directives ("... for z = 2.0", "... at 2.0 for
cross-checking"). The gate requires every numeral of the brief to appear in the compiled model, and a search query is not a model input.
(The earlier `eq_y`, `eq_z_score` repair failures may have had the same hidden cause; not checked.)

Change (prompt only, `research/expert_prompt.py`): the template now says the retrieval queries are made of words only, with no digit or
numeral (tested, including that the rule line itself contains no digit). The fidelity gate is unchanged. The alternative, exempting
that section from the numeric-literal scan, is more robust but touches the gate and was not done. Not re-run live.

## 12. Update: second live run, and the rule is narrowed

With the no-numerals rule in place the second live run no longer raised `E_NUMERIC_LITERAL_LOST`, but it failed differently:
`NL_UNGROUNDED_CLAIM` ("claim_1 cannot be bound to its quote"), and the fidelity gate reported the clause "The probability that Z exceeds
3.0 V is below" as not covered by any bound claim. That draw's Objective spelled its inputs out in words ("three point zero volts"),
while the claim sentence kept digits, so the likely cause is the no-numerals rule leaking beyond the retrieval section (one draw; not
confirmed, and I deleted the workspace before reading Stage 2's quote). An offline replay of the same model shape (observable or
derived tail probability, claim over the quote) compiled and ran to `INCONCLUSIVE_UNVERIFIED`, so this is not the derived-constant
grounding problem (B1) and I could not reproduce it offline.

Change (prompt only): the rule now says it applies to the queries ONLY and that everywhere else every number stays a digit, copied
verbatim, never spelled out in words (tested). Not re-run live. Keep a failed run's diagnostics until they are read.

## 13. Update: third and fourth live runs, and the planner template is tightened

The stored brief of the fourth run is clean about the claim (one sentence, "The probability that Z exceeds 3.0 V is below 0.03") but
restates the event elsewhere: the Objective wrote `P(Z > 3.0 V)` and "exceeds the level", the Governing section wrote `P(Z > 3.0)`, and
the falsification paragraph used a comparator in words ("greater than or equal to the stated threshold"). The fidelity gate listed
exactly such sentences as testable clauses not covered by any bound claim, and the claim itself failed to bind
(`E_UNGROUNDED_CLAIM`; once surfaced as a `NEEDS_CLARIFICATION` question). The raw prompt, which states the claim once, compiles.
The quote Stage 2 chose for the claim was still not captured (the clarification route stored nothing; fixed in `6eae5c4`, not
re-run live), so "the restated event is what stops the claim binding" is the likely cause, not a confirmed one.

Change (prompt only, `research/expert_prompt.py`): the Objective names each quantity by a symbol or phrase and writes no event,
threshold or comparator; the Governing section defines the named quantity by its formula and never restates the event; the
falsification is described without a number, a comparator symbol or any of exceeds / above / below / greater / less / at least /
at most; the event, comparator and threshold appear once, in the claim sentence. Tested offline. Not re-run live.
