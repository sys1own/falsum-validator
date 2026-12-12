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

## 2. What was measured, and what was not (read before deciding)

Reproduced in this session, zero LLM calls, on the exact stochastic-resonance fixture (M = 8, claim "gain at least 0.50"):

- The claim ends `COMPUTED_NO_CLAIM`, and the new advisory claim check states it `HOLDS` with margin 0.2658227646550.
- In that fixture the claim is written over two OBSERVABLES (`P_hi - P_lo >= 0.5`), which `_inline_lets` does not expand, so the
  expression handed to grounding has a single number. One grounding pass classified it `HYPOTHESIS_TARGET` and another `AUXILIARY`.
  Direct calls with the same quote returned `AUXILIARY` for every spelling of the threshold (`0.50`, `0.5`) tried.

So the mechanism recorded in the earlier note (inlined coefficients) is real for claims over `let`-bound derived quantities, but in this
fixture the deciding difference is something else (the quote's thresholds and number spans, or which of the two passes is authoritative).
**The first task of B1 is to pin that down with a failing test before any rule changes.** Acting on a mechanism not yet reproduced would
loosen a security rule for no gain. I did not find it in the time available and say so rather than guess.

## 3. Options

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

1. Authorize the pin-down step only (a failing test and a written finding, no rule change). Recommended.
2. After the finding, decide B1 (and whether to pair it with A1) or B3.
