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
