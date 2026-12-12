# P1-8 design: grading fixed-value claims, grounding derived constants, and lifting capacity bounds

Status: DRAFT for approval. Nothing in this note is implemented. Every change below touches the certification path (the 8 gates,
provenance grounding, or native/preflight limits), so each part needs an explicit decision before code is written.

Origin: the 16-comparator stochastic-resonance prompt (`test_4.txt`). After P1-7 it compiles offline through two routes, and neither
reaches a verdict:

| Route | What it gives today | Why it stops |
|---|---|---|
| Monte Carlo (`Binomial` or a sum of independent draws, `prob_exceed`) | certified Clopper-Pearson interval, advisory `SUPPORTED`/`REFUTED` | by design no verified verdict (P1-7 option A) |
| Exact (`binom_pmf` / `comb`, nested sums) | exact value with certified enclosure | does not fit the engine at 16 trials; cannot grade the claim |

This note covers the exact route (parts A, B, C). The Monte Carlo route is a separate decision (option C of
`p1_7_binomial_mc_design.md`, a statistical falsification mode) and is not repeated here.

## 0. What the user should decide

1. Part A: may a claim about a fixed-input value be graded, and as what? (A2 advisory, A1 new verdict mode, or neither.)
2. Part B: may compiler-derived constants be excluded from prompt-number grounding? (B1 narrow, or leave.)
3. Part C: may native or preflight capacity bounds change? (C1 constant pool, C2 raise a bound, or leave.)
4. Accept the honest ceiling: a TRUE fixed-value claim can never become `VERIFIED_DISCOVERY` (section 5).

## 1. Evidence (all reproduced offline, zero LLM calls)

- **E1, the engine knows a false fixed-value claim is false but does not say so.** Model `y = a*b`, `a = 2`, `b = 3`, claim `y >= 10`
  ends `INCONCLUSIVE_UNVERIFIED`. The certificate's nontriviality audit has `classification = INFEASIBLE`, `passed = False`, with
  witness `a=2, b=3, y=5.999999999999999` and `Q2 = UNSAT` (the claim contradicts the model). `verify_claim_nontriviality`
  (`research/meaningfulness.py`) treats "claim infeasible under the fixed model" as a failed nontriviality check, not as a refutation.
  The Z3 witness is a float model (`y = 6755399441055743/1125899906842624`), so it is evidence, not a certificate.
- **E2, grounding rejects derived constants.** `ir/provenance.py:bind_obligation_provenance` grounds an obligation as
  `HYPOTHESIS_TARGET` only if `expression_numbers <= quote_numbers` (every number in the obligation expression must be in the quote).
  `ir/lower.py` inlines `let` chains (`_inline_lets`) into the obligation BEFORE this check, so a claim `P_hi - P_lo >= 0.95` over
  a derived probability carries every coefficient of its definition. Result: `AUXILIARY`, `ihcg.claimless`, `COMPUTED_NO_CLAIM`.
  The same prompt-side numbers are already checked in the other direction (`nl/fidelity.py` check 2: a prompt number lost from the
  blueprint), and invented model constants carry an origin and a ledger entry.
- **E3, capacity.** Measured on `sum_{k=0}^{M} binom_pmf(k,M,.) * sum_{j=0}^{k-1} binom_pmf(j,M,.)`:

  | M | terms | chars | outcome |
  |---|---|---|---|
  | 8 | 45 | 1630 | compiles, runs |
  | 10 | 66 | 2479 | compiles, runs |
  | 12 | 91 | 3481 | `expression JSON exceeds 32768 byte limit` |
  | 16 | 153 | 6115 | same |

  Bounds involved: `MAX_EXPR_BYTES = 32768` of AST JSON per expression (`_native/src/expr_ast.rs`), the same budget for CSEL verification
  (`csel_egraph.rs`), a 4096-node AST budget and nesting 64 in the Python formal parser (`research/meaningfulness.py:_parse`), and
  `MAX_VARIABLES = 32` slots (`meaningfulness.py:42`, `blueprint_compiler.py:1675`). Hoisting every pmf to a derived quantity avoids the
  size bound but needs 70+ slots.
- **E4, interval looseness.** `binom_pmf(k,n,p)` expands to `pow(p,k) * pow(1-p, n-k)`. `p` occurs twice, so a natural interval
  extension over-covers (sound, not tight). Not a correctness issue; it limits how sharp a certified enclosure can be.

## 2. Part A: grading a claim about a fixed-input value

Current: a model with no free variable has nothing to search; a false claim is "INFEASIBLE under the model" and a true one is
"deducible without the hypothesis" (`TRIVIAL_DEDUCIBLE_WITHOUT_MODEL`). Both end `INCONCLUSIVE_UNVERIFIED`.

### A1. New falsification mode for a zero-dimensional domain (changes the verdict set)
A certified interval enclosure of `lhs - rhs`, with outward-rounded native arithmetic over exact rational constants. If the enclosure
lies strictly on the violating side of the comparator, the claim is falsified for the single point the model defines.
- Fits the existing closed set as a degenerate `MODE2B_EXHAUSTIVE_ENCLOSURE` (one box) or as a new `MODE3_POINT_ENCLOSURE`; the
  second is clearer but widens the schema.
- Touches: `FalsificationCertificate` mode enum, the 8 gates' mode dispatch (`research/epistemic.py` actions), BLAKE3 Vault Manifest v2
  receipts, `vault verify` replay, nontriviality classification (INFEASIBLE-with-certified-enclosure becomes a falsification, not a
  failed check), report wording.
- Soundness requirements: containment (the true value lies in the enclosure) for every registered function including `erf`/
  `normal_cdf`; strictness (a claim exactly at the boundary is NOT refuted; use the same 1e-12 slack discipline as `mc_replicates`);
  applies only when every input is a fixed parameter (no sweep, no random variable, no integrated state).
- Tests: property tests against a exact-rational or high-precision oracle; boundary claims never refuted; a true claim is never
  refuted across many random models; replay under `vault verify`; Claim Lock unchanged.

### A2. Advisory claim status, no verdict change (recommended first)
After the verdict and certificate are final, attach "Claim check (advisory)": `REFUTED` / `HOLDS` / `UNDECIDED` with the certified
enclosure, labelled not a verdict, exactly like the P1-7 statistical evidence. No schema, gate, or receipt change.
- Gives the user the certified number and the comparison today; keeps `INCONCLUSIVE_UNVERIFIED` as the verdict.
- Cost: a small module plus tests; reuses the native interval evaluator.

### A3. Do nothing
The exact value is already reported with its enclosure under `COMPUTED_NO_CLAIM` (M <= 10 today).

Recommendation: A2 now. A1 only if you decide a certified point refutation may carry the name `VERIFIED_FALSIFICATION`.

## 3. Part B: grounding a claim over a derived quantity

The grounding rule exists so a claim cannot contain numbers the user never wrote. Applying it to the inlined definition of a
derived quantity conflates "the claim's own threshold" with "constants inside the model".

### B1. Ground the claim's own numbers; record compiler-generated constants separately (recommended)
- Ground against the claim expression BEFORE `let` inlining (the claim `P_hi - P_lo >= 0.95` has one number, 0.95, which is quoted).
- Model-internal literals must each be justified: user-quoted, ledgered with an origin, or COMPILER_DERIVED. Add a provenance
  origin `COMPILER_DERIVED` for literals produced by deterministic expansion (`comb(n,k)` coefficients, unrolled indices) and record
  the generator and its inputs (for example `comb(8,3)`), so replay can regenerate and compare them.
- Touches `ir/provenance.py`, `ir/lower.py` (grounding order), the Claim Lock domain separation (the lock must still cover the
  claim and its threshold exactly as quoted), and the fidelity check that invented model constants are ledgered.
- Risk: a looser rule could let a hand-planted constant ride along. Mitigation: only literals produced by the compiler's own
  expansion carry `COMPILER_DERIVED`; an LLM-written literal keeps requiring a quote or a ledger origin.

### B2. Relax the rule generally
Not recommended: it weakens the anti-smuggling property for every target.

## 4. Part C: capacity (needed only for arrays above about 11 trials)

### C1. Certified constant pool (recommended if 16 trials must work)
All inputs of the exact route are fixed numbers, so every fixed-input subtree can be reduced to a certified constant before the
search machinery sees it. Add an IR node `CertifiedConstant {lo, hi, generator_digest}` produced by the native interval evaluator,
recorded in the vault, and replayed by `vault verify`. The 153-term convolution becomes one node; slots and JSON size stop growing.
- This is the scalable fix: it removes the size problem instead of moving the bound.
- Touches: `_native` (evaluator entry point), SciIR schema, `ir/lower.py`, vault manifest and verify, the audit that nothing
  untrusted computes a constant (the folded value must come from the native evaluator, never from Python float arithmetic).
- Soundness: the enclosure is native, outward-rounded, replayable; a mismatch on replay fails closed.

### C2. Raise a bound
Raise `MAX_EXPR_BYTES` (and the matching CSEL budget) and rely on `MAX_TOTAL_TERMS = 512` as the real limit. Smaller change, but
it moves a denial-of-service bound that sits in the trusted native parser and e-graph, and 70+ slots would still exceed
`MAX_VARIABLES`. Not recommended without a measured cost study (parse, Z3, egraph time and memory at 128 KB).

### C3. Leave as is
M <= 10 stays supported; larger counts are refused at assembly with the Monte Carlo alternative (already implemented).

## 5. Honest ceiling

Falsum falsifies; it does not verify. For the original prompt the claim is TRUE (the exact gain is 0.8942, threshold 0.50).
Even with A1, B1 and C1 built, a true fixed-value claim has no counterexample, and `VERIFIED_DISCOVERY` requires a significance
audit against a null baseline, which a deterministic value does not have. The best attainable outcome on the exact route is:

- the exact `P_lo` and `P_hi` with certified enclosures, and
- an explicit "claim holds: enclosure [lo, hi] is entirely on the satisfying side" statement (advisory, A2),
- verdict `INCONCLUSIVE_UNVERIFIED` (or `COMPUTED_NO_CLAIM`), never `VERIFIED_DISCOVERY`.

Under A1 only a FALSE claim (for example "gain at least 0.95") would become `VERIFIED_FALSIFICATION`.
If a `VERIFIED_DISCOVERY` for this prompt is the goal, the only candidate is the Monte Carlo route with a new statistical mode
(P1-7 option C), which changes what the verdict names mean and is out of scope here.

## 6. Sequencing and acceptance

Dependencies: A2 is independent. A1 needs B1 (otherwise the claim is not a graded target). C1 is independent of A and B but only
useful with them. Order: A2, then B1, then A1, then C1.

Acceptance, each part: all offline gates green (`cargo test --release`, `ruff --select F821,PLW1514`, `pytest -m "not live"`,
`tests/test_import_dag.py`); no new `eval`/`exec`; the DAG unchanged; a property test suite with exact oracles; a false-verdict
control (a true claim is never refuted, a boundary claim is never refuted); `vault verify` passes on a graded run.

End-to-end acceptance for the whole program: with M = 8 and then M = 16, a false claim ("gain at least 0.95") ends
`VERIFIED_FALSIFICATION` with a verifiable receipt (A1 only), the true claim ("gain at least 0.50") ends with the advisory
"holds" statement and the enclosure of 0.8942, and the report contains no number that is not in the prompt, the ledger, or a
recorded `COMPILER_DERIVED` generator.

## 7. Not changing

The 8-gate fail-closed order, Claim Lock immutability, Vault Manifest v2, the closed set of falsification modes (unless A1 is
approved as a new mode), the layer DAG, the ban on in-process `exec`/`eval`, and the P1-7 statistical-evidence path.

## 8. Update: A2 built, with two corrections to the evidence above

**Built (A2).** `research/fixed_claims.py` evaluates each prompt claim of a fixed-input sealed model with the engine's own
outward-rounded interval evaluator (`meaningfulness._iv`, the same trusted boundary as the nontriviality audit; no new arithmetic is
trusted) and reports `REFUTED` / `HOLDS` / `UNDECIDED` with the enclosure of both sides and of `lhs - rhs`. It runs after the verdict
and certificate are final (`_attach_claim_check`), adds a report section "Claim check (advisory, not a verdict)" and the payload
field `claim_check`, and nothing reads it: a test shows the verdict and the certificate receipt are identical with and without it.
Soundness controls (`tests/test_fixed_claim_check.py`): exact-oracle verdicts, the exact boundary stays `UNDECIDED`, and a randomized
control against `Fraction` oracles never holds a false claim nor refutes a true one. The check judges the SEALED model (decimal
constants are stored as doubles; a relative slack of 1e-9 keeps boundary cases conservative). For the exact stochastic-resonance
model (M = 8) the margin enclosure `[0.265822764654940, 0.265822764655106]` contains the exact 0.265822764655025, so the claim "gain
at least 0.50" is `HOLDS` and "at least 0.95" is `REFUTED`, both with the verdict still `COMPUTED_NO_CLAIM`.

**Correction 1: the exact route did not report certified enclosures.** `pipeline._claimless_certificate` stores each observable as
`lo = hi = value, epsilon_total = 0.0, method = "ALGEBRAIC_INTERVAL"`: a plain kernel float labelled as a zero-width interval, and the
report line "carry certified enclosures" repeats it. Earlier notes (including section 1 above and the P1-7 note) said the exact route
reports certified enclosures; that was an overstatement.

**Fixed (user-approved certification-path change).** `_claimless_certificate` now gives a value a real interval only when the sealed
model is fixed-input (`fixed_claims.enclosures`, the same outward-rounded evaluator) AND the enclosure contains the kernel value; the
interval is then the enclosure (union the value) and `epsilon_total` its radius. Every other value (sampled, swept, dynamic, or a kernel
value outside its own enclosure) is written `lo = hi = value`, `epsilon_total = 0` with the new method `UNENCLOSED_KERNEL_VALUE`, the
report prints "unenclosed (no certified bound)" instead of a zero-width interval, and the lead line no longer says "certified
enclosures" when any value is unenclosed. The method set only gained a member, so previously sealed certificates still parse and verify
(tested). For the exact M = 8 stochastic-resonance model `P_hi` now carries a tight enclosure containing the exact 0.7658227646550253.

**Correction 2: a TRUE fixed-value claim never executes.** When the claim is grounded, the obligation classifier aborts planning with
`TAUTOLOGICAL_TARGET` (entailed by the model), before any value is computed or reported. A2 therefore also attaches the advisory
to that failure (diagnostics `claim_check` and the message suffix "advisory claim check, not a verdict: ..."), so the user learns the
claim holds and the enclosure; the failure and its code are unchanged. A false claim runs (classified `INFEASIBLE`) and gets the report
section. Also: `!=` is rejected at lowering ("Inequality '!=' is not supported"), so it never reaches the check.
