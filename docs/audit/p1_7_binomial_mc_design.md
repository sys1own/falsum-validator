# P1-7: certified discrete-count Monte Carlo (audit and design)

Status: **partly done; the capability class stays unsupported.** `ir/capabilities.py` must not list a Monte Carlo target until the
four open items below are closed and a matrix fixture reaches a certified verdict end to end.

## 1. What is in place (tested offline, zero LLM calls)

| Piece | Where | Evidence |
|---|---|---|
| Seeded exact `rand_binomial(n, p[, stream])`: `n` an integer literal in [1, 4096], `p` in [0, 1] else `NaN` (never clamped) | registry, native parser / scope check / evaluator, SciIR schema, python kernel prelude, interval range `[0, n]` | `cargo test` (bounded, monotone in `p` for fixed streams, moments within a 1e-9 Clopper-Pearson interval), `tests/test_rand_binomial.py` |
| `Binomial(n, p)` accepted by `nl.assemble.distribution_to_sampler` | `nl/assemble.py` | `tests/test_rand_binomial.py` |
| Two-estimand contrast: exact Clopper-Pearson per estimand at level alpha/2, union bound, one-sided verdicts `SEPARATED_ABOVE` / `SEPARATED_BELOW` / `UNDECIDED` | `research/mc_contrast.py` | 16-comparator model, sigma 0.02 V -> 0.20 V: false claim `SEPARATED_BELOW`, true control never refuted |
| `random_var` sampler equations were silently dropped by `nl/structure.py` (only `algebraic_explicit` was ordered), so every NL Monte Carlo model compiled with no draws | `nl/structure.py` | sampled claims are now refused at planning (`NONTRIVIALITY_UNDECIDED`) instead of running on a degenerate kernel |

## 2. Review findings on the hand-over (fixed in the same change)

1. **Unsound count recovery (fixed).** `indicator_counts_from_native` rebuilt a success count `k` from the native summary's *mean*.
   Any observable whose mean is `k/n` was accepted as a Bernoulli indicator: a constant `0.5` over 256 replicates was read as
   128 successes, and a Clopper-Pearson interval was then certified for a quantity that is not a probability. It now fails closed
   with `CONTRAST_OBSERVABLE_NOT_STRUCTURAL_INDICATOR` unless the observable is `step(...)` or `if(cond, 1, 0)`.
   Regression: `test_a_non_indicator_observable_with_a_k_over_n_mean_is_never_read_as_successes`.

## 3. Known hazards (recorded, not changed here)

| Hazard | Why it is safe today | Required action |
|---|---|---|
| `invar_rand_binomial` (`algorithms/prng.py`, `runtime/kernel_runner.py`, `runtime/purity.py`) uses a **normal approximation for n >= 64** | The `_mc` evidence path trusts only `invar_rand_u01`, `invar_rand_normal` and `invar_splitmix64_stateless`; the helper is not registered in `ir/function_registry.py` | Never add it to a trusted intrinsic list. Replace it with the exact `rand_binomial` draw before any certified path may call it |
| The C++ emitter (`kernel_compiler.rs::compile_cpp20_kernel`) emits `sci_rand_draw(...)` and `sci_rand_binomial(...)`, which have no C++ definition | `compile_cpp20_kernel` has no caller | Make the emitter return an error for any random node, or add the definitions, before it is wired to anything |
| Python-kernel and native draws use different SplitMix64 key schedules | Both are exact Binomial; the contrast uses only the native stream | Do not mix the two streams inside one certificate. A cross-check test should compare distributions, not bit patterns |

## 4. Open work, in dependency order

1. **Claim form (done: parse and validate; assembly fails closed).** `nl/contrast.py` defines the form with no new wire field:
   a probability estimand is the existing core functional `prob_exceed`, read as `P(target > level)` (`level` an exact rational
   literal, no window or box); a contrast claim is a linear comparison over one or two estimands with unit coefficients
   (`P_a - P_b >= d`, `P_a >= P_b + d`, `0.5 <= P_a - P_b`, `P_a > d`, ...), normalised exactly (`Fraction`) to
   `P_pos [- P_neg] OP delta` with a difference canonicalised to `>=`. Anything else fails closed with a stable code
   (`E_CONTRAST_FORM`, `E_CONTRAST_MIXED`, `E_CONTRAST_LITERAL`, `E_CONTRAST_TARGET`, `E_CONTRAST_NO_CLAIM`,
   `E_CONTRAST_THRESHOLD_OUT_OF_RANGE`). The estimand lowers only to a per-replicate indicator `1 - step(level - target)`
   (exactly 1 iff `target > level`), and `research/mc_contrast.py` accepts it as a structural indicator.
   **A probability symbol is never lowered as a per-draw quantity:** a claim `P_hi - P_lo >= 0.5` read on one replicate would be
   judged on a single draw. `assemble_blueprint` therefore raises `E_CONTRAST_EVIDENCE_NOT_WIRED` (after validating the form)
   until item 2 exists; lifting that raise is the only change item 2 needs in `nl/assemble.py`. Tests: `tests/nl/test_contrast.py`.
2. **Evidence routing.** `research/stochastic_equilibrium.py::_mc` certifies exactly one uniform-driven aggregate with a Hoeffding
   bound. Route the contrast through `derive_evidence` so `mc_contrast.certify_native_contrast` is an input to the 8-gate engine
   (Claim Lock, purity, active, epistemic, novel, nontrivial). The contrast must never produce a verdict outside the gates.
   **Design finding for this item:** the repository has two disjoint Monte Carlo machineries. The IHCG `MC_SAMPLE` /
   `UNIFORM` route (`research/stochastic_equilibrium.py::_mc`, `mc_mean_constraints`, `MC_CLOPPER_PEARSON` in the significance
   gate) is only ever built by hand in tests (`tests/test_stochastic_equilibrium_default.py`, `tests/test_meaningfulness_controls.py`);
   the NL path seals a `MONTE_CARLO` SciIR that the native solver (`py_solve_sciir_mc`) and the gates treat per draw. Item 2 must
   therefore either (a) lower the contrast into the IHCG `MC_SAMPLE` + `bernoulli_indicators` form that the significance gate already
   understands, or (b) add a native-SciIR evidence derivation that feeds `mc_contrast.certify_native_contrast` to the gates. Choose
   (b) first: it reuses the exact interval already tested and needs no symbolic population-moment binding.
   **Item 2 probe (offline, zero LLM): where a sealed 16-comparator contrast actually stops.** An authored core with two
   `rand_binomial` arms, the estimand indicators and `Gap = Ihi - Ilo` was driven through the pipeline:
   - Fixed here: `expr_frontend` rejected the parenthesised conditional `(1.0 if c else 0.0)` that `step()` lowers to
     (`UNCLOSED_PAREN` at preflight), so no indicator estimand could ever compile. The parenthesised branch now parses a ternary.
   - Next blocker, unfixed: the sealed kernel carries the dict-backed `_SPLITMIX_STATE` prelude from `ir/lower.py`, and `PreWrite_Guard`
     rejects it (`forbidden construct: Dict; forbidden attribute owner: _SPLITMIX_STATE.get`). **No NL-compiled Monte Carlo
     model can execute through the pipeline today**, independent of this feature. The only draws the certified path trusts are
     the stateless `invar_splitmix64_stateless` / `invar_rand_u01` intrinsics keyed by a SEED slot.
   - Behind that: `_mc_ensemble` is a difference-of-means design (it needs `mc_difference_bounds`, `mechanism_parameters` and a
     synthesised null baseline) and certifies one margin, not a probability contrast; a claim over a single sampled observable is
     refused by the nontriviality gate (item 3).
   **Piece 1 (done): stateless lowering.** `emit_python_kernel_from_sciir` now emits `invar_rand_u01(MC_SEED, step_key, site)` instead of
   the dict-backed helpers: `MC_SEED` is a validated module-level integer literal (`mc_seed` argument, one replicate = one seed),
   the step key separates uniform / normal / exponential / binomial trial `i`, and the site is the SciIR `draw_stream_id`. The pipeline
   injects the canonical `invar_splitmix64_stateless` / `invar_rand_u01` before the guard, so the kernel passes `PreWrite_Guard` and the
   sealed 16-comparator model now executes (verdict `COMPUTED_NO_CLAIM`, never a verified verdict). A model that both draws random
   numbers and integrates STATE is refused (`STOCHASTIC_DYNAMICS_UNSUPPORTED`): a fixed key would repeat the same noise each step.
   Python-kernel draws and native draws still use different key schedules (hazard 3); they must not be mixed in one certificate.
   Tests: `tests/test_mc_stateless_kernel.py`.
   **Piece 2 (done): replicate runner.** `research/mc_replicates.py::run_contrast_claims(sci_ir_json, plan)` certifies each claim of a
   `ContrastPlan` against a sealed MONTE_CARLO SciIR whose estimand indicators are the structural observables
   `nl.contrast.indicator_equations(plan)` produces. Guarantees: (1) one engine per certificate, the native seeded evaluator only
   (the Python-kernel draws are smoke execution and are never mixed in, which closes hazard 3); (2) exact Clopper-Pearson per
   estimand on structural 0/1 observables, NaN or non-indicator fails closed; (3) union bound over the estimands of a claim;
   (4) alpha is spent across a replicate schedule (default 1024, 4096, 16384; Bonferroni `alpha / K` per look), stopping at the first
   decided look, so peeking cannot inflate the error rate; (5) intervals are widened by 1e-12 before comparison with the exact
   rational threshold, so float noise can only make a verdict `UNDECIDED`; (6) strict and non-strict, `>=` and `<=`, difference and
   single-probability claims; (7) verdicts are only `SUPPORTED` / `REFUTED` / `UNDECIDED` with a provenance record (engine, seed,
   replicates, looks, alpha per look, model digest). It produces no gate verdict. Tests (`tests/test_mc_replicates.py`) use models with
   exactly known probabilities: true and false claims, a claim set exactly at the true difference that must stay `UNDECIDED` for all
   four sense/strictness combinations and several seeds, 40 seeds that must never contradict the truth, schedule escalation, boundary
   slack, and fail-closed arguments. Not done: nothing calls it yet (assembly still refuses with `E_CONTRAST_EVIDENCE_NOT_WIRED`).
   Item 2 is three pieces, in order: (i, done above) lower `MONTE_CARLO` SciIR to a stateless-intrinsic kernel (SEED slot + counter, including
   `rand_binomial` as an unrolled stateless Bernoulli sum) that the guard accepts; (ii) a replicate runner that feeds
   `mc_contrast.certify_native_contrast`; (iii) the contrast verdict inside the 8 gates. None is started.
   **Piece 3 findings (investigated, not implemented): what a verified verdict for a probability claim would have to change.**
   - *Claim never becomes a target.* For the sealed 16-comparator model the claim `Gap >= 0.5` is compiled as an `AUXILIARY`
     obligation and the IHCG is `claimless`, so the run ends `COMPUTED_NO_CLAIM`. Making a probability claim a
     `HYPOTHESIS_TARGET` is the first change; it then reaches `phi_lock`, `phi_nonvac` and `phi_nontrivial`, which reason about the
     obligation symbolically and have no notion of a population probability.
   - *The terminal verdicts are a closed set.* `VERIFIED_FALSIFICATION` needs a `FalsificationCertificate` whose `mode` is one of
     `MODE1_DEDUCTIVE_MUS`, `MODE2A_COUNTEREXAMPLE`, `MODE2B_EXHAUSTIVE_ENCLOSURE`, each with its own `passed` rule in
     `research/meaningfulness.py`; `VERIFIED_DISCOVERY` needs a passing `significance_audit` from a primary-versus-baseline
     comparison (`_mc_ensemble`: a paired difference of means against a synthesised null). `mc_replicates` fits neither: its
     refutation is a statistical statement with error <= alpha about one fixed model, not a deductive proof, a witness, or a
     comparison against a null.
   - *What the current MC route does.* `_mc_ensemble` and `mc_mean_constraints` obtain the population mean of one uniform-driven
     sample SYMBOLICALLY (polynomial or rational integration over the uniforms) and hand it to Z3 and the box refuters. A count of
     discrete Bernoulli trials whose probabilities come from `normal_cdf` has no such closed form.
   Three ways forward, in order of increasing change to the trust core; the choice is the maintainer's:
   - **A. Advisory statistical evidence only (no new verdict).** After a sealed MONTE_CARLO run, execute `mc_replicates` and attach
     its certificate (counts, intervals, verdict, provenance) to the result and report as clearly labelled statistical evidence. The
     epistemic verdict stays `INCONCLUSIVE_UNVERIFIED` / `COMPUTED_NO_CLAIM`. No gate or certificate schema changes; a user gets the
     certified interval and the SUPPORTED/REFUTED statement, and the engine never claims more than it proves.
   - **B. Deterministic exact route for independent binomial structure.** For models that are sums of independent
     `rand_binomial` terms with constant parameters, enclose the exact probability by interval arithmetic over the discrete
     convolution (no sampling, no alpha), and certify through the existing deductive modes. Narrow but rigorous.
   - **C. A new statistical falsification mode.** Add `MODE3_STATISTICAL_CONTRAST` to `FalsificationCertificate` (a closed
     `Literal`, a `passed` rule, the gates, receipts and `vault verify`), with alpha recorded and a mandatory true-claim control.
     Broadest, and the only option that changes the certificate schema and the meaning of `VERIFIED_FALSIFICATION` (it would no longer
     be fully deductive or witness-based).
   **Option A (built).** A probability estimand is assembled as a structural 0/1 observable `IND_<name>` and the claim is rewritten over
   the indicators (`nl/assemble.py`, replacing `E_CONTRAST_EVIDENCE_NOT_WIRED`); a claim that reads only indicators
   (`nl.contrast.is_statistical_claim`) is NOT lowered to a SciIR obligation, so planning no longer depends on how the prompt spells
   the threshold (before this, "0.50" gave a claimless run while "0.5" gave `NONTRIVIALITY_UNDECIDED`). The Claim Lock still covers the
   claim through the intent blueprint. After the verdict and certificate are final, `HypothesisPipeline._attach_statistical_evidence`
   runs `mc_replicates.collect_statistical_evidence` off the event loop, appends the labelled report section "Statistical evidence
   (advisory, not a verdict)", and exposes `statistical_evidence` in the run payload. It never changes the verdict, the certificate or
   a gate, and every failure becomes an advisory error. The run ends `COMPUTED_NO_CLAIM`. Tests: `tests/test_mc_statistical_evidence.py`.
   The capability manifest still declares no certified Monte Carlo target; it now carries a separate ADVISORY tier
   (`AdvisoryTargetSpec`, `MONTE_CARLO_PROBABILITY_CONTRAST`, `certified_verdict_possible: false`) so Stage 1/2, planning and
   `GET /api/v1/capabilities` can say truthfully that the model compiles and gets a certified interval but never a verified verdict;
   `prob_exceed` moved from the unsupported to the advisory ops, and the Stage 1/2 prompts describe the form.
   **Soundness bug found and fixed while building the stochastic-resonance fixture.** Every random call site written without an
   explicit stream id used stream 0 (parser default), and nothing in the NL layer assigned ids, so independent `random_var`
   quantities (and two inline draws in one expression) were perfectly coupled: two independent Bernoulli(1/2) draws gave
   `P(X > Y) = 0` instead of 0.25, and the stochastic-resonance interval excluded the exact probability. `nl/draw_streams.py`
   now gives every unstreamed site a unique deterministic stream in equation order, skipping explicit ids (explicit repeats stay
   coupled on purpose); `tests/nl/test_draw_streams.py` covers it. Any earlier Monte Carlo result with two or more draws of one
   family was computed with coupled draws.

   Recommendation: A now (safe, useful, honest), B when the independent-binomial class matters, C only with an explicit decision
   that a calibrated statistical refutation may carry the same verdict name.
3. **Nontriviality over a sampled quantity.** The gate cannot decide a claim over a random quantity and refuses it
   (`NONTRIVIALITY_UNDECIDED`). It needs a statistical form: the claim must be refutable and satisfiable on the certified interval,
   not on a single draw.
4. **Grammar.** `sum_{k}` / `binomial(...)` spellings stay rejected (`INDEXED_SUMS_OR_COMBINATORICS`). The supported spelling is a
   fixed list of explicit `rand_binomial(1, p_i, stream_i)` terms, as in the 16-comparator fixture. A prompt-level rule and a
   typed repair that unrolls a short sum into explicit terms would remove the most common failure.

## 5. Exit criteria for adding a manifest target

- A matrix fixture in `tests/test_capability_contract.py`: the false claim reaches `VERIFIED_FALSIFICATION` (or the discovery
  verdict for a true contrast) with a BLAKE3 receipt and a passing `vault verify`; the true-claim control is never falsified.
- No elementary approximation of `erf` / `normal_cdf` inside any certified bound.
- `STATISTICAL_MONTE_CARLO_CLAIM` narrowed (not deleted) so unsupported sampled claims are still refused up front.
- At most two bounded live prompts, then the README capability table regenerated.

## Live check on the 16-comparator prompt (core compiler, DeepSeek, five plan+run cycles)

No live run compiled; each draw failed at a different stage. What the five draws showed:

1. Planner refused the advisory target ("never a verified verdict" read as unusable). Fixed: the planner/feasibility block now says
   ACCEPTED, ADVISORY, do NOT refuse, answer OPTIMAL_DIRECT and state the result is an interval. The plan now matches
   `MONTE_CARLO_PROBABILITY_CONTRAST` and answers `OPTIMAL_DIRECT`.
2. Stage 2 declared the four `Binomial(16, p)` random_vars AND wrote `C = Binomial(16, p)` equations, which the parser rejected;
   repair could not strictly improve. Fixed: `assemble` absorbs an equation that only restates a random_var's own distribution
   (a different definition still fails as a duplicate), and the prompt says a random_var is defined by `distribution` alone.
3. Stage 2 invented a name for the difference (`C_high_diff`) inside an estimand target. Fixed in the prompt (declared names only).
4. Compilation reached the fidelity gate, which flagged the comparators that define the probability's event (`C(s2) > C(s1)`)
   as uncovered testable clauses. The gate is unchanged; the sanctioned cover is a DEFINITIONAL_IDENTITY claim quoting the event
   sentence, now in the Stage 2 prompt and locked by `test_an_event_definition_sentence_is_covered_only_when_bound_as_a_definitional_identity`.
5. Stage 2 ignored the Binomial form and wrote explicit indexed sums (`sum_{k=0}^{M} binom_pmf(...)`): the open INDEXED_SUMS gap
   (item 4 below). Prompt guidance does not make the model choose the supported form reliably, so a typed repair or a hard
   pre-check is still needed before this target can be called dependable.

Draws 2 to 4 were verified live to pass the stage their fix targets; the fixes for 3 and 4 were not re-verified on a later draw.
The advisory target therefore compiles and gets a certified interval offline (exact analytic ground truth enclosed) but is not yet
demonstrated end to end on a live model draw.

## Item 4 (built): unrolling literal-bound sums

`nl/sum_unroll.py`, applied in `assemble_blueprint` to every equation right-hand side. `sum_{i=a}^{b} (body)` becomes the exact
parenthesised sum of its terms before compilation.

- **Soundness rules (all fail closed, with the rule in the re-ask message):** the body must be parenthesised (where an unparenthesised
  body ends is ambiguous in print); bounds are integers, declared integer parameters, or integer arithmetic over those and enclosing
  indices (evaluated by an `ast` walker, no `eval`); empty ranges, more than 64 terms per sum, more than 512 after nesting, and
  unreadable forms are refused; the index is replaced only as a whole identifier (`x_i` is never touched).
- **Independence:** a random call inside the body is repeated once per term and `draw_streams` gives each copy its own stream, so the
  terms are independent draws (checked: 16 unrolled Bernoulli(0.3) trials give E[C^2] = 26.4, not the 76.8 of one shared draw).
- **What this is not:** the typed-edit repair framework (`repair2`) works on LLM-written scripts over the legacy blueprint and cannot
  express the structural rewrite, so this is a deterministic assembly pass, not a repair edit. It does NOT make `binom_pmf` or
  `comb` available: the draw-5 form (an exact pmf convolution) is still refused with the rule. The enabled form is the sum of
  independent comparator draws, which needs no closed-form probability.
- **Evidence:** the 16-comparator array written as four sums of 16 explicit `step(s + sigma * rand_normal01() - theta)` terms
  compiles offline and gets a certified interval enclosing the analytic gain 0.8942 (`tests/nl/test_sum_unroll.py`).
- **Not live-verified:** whether a live Stage 2 draw chooses this form (or `Binomial`) reliably is untested; no live prompt was run
  after this change.

## Item 4b (built): exact `comb` / `binom_pmf` by expansion, and what it can and cannot do

Rather than add `binom_pmf` / `comb` as new trusted primitives (Rust, intervals, adjoints, lowering), they are expanded at assembly
into integer powers the certified path already holds exactly: `comb(n, k)` becomes the exact integer, and `binom_pmf(k, n, p)`
becomes `comb(n,k) * pow(p, k) * pow(1 - (p), n - k)`. Zero Rust change, so the trusted computing base is unchanged. `k` and `n`
must evaluate to integers (literal, declared integer parameter, or sum index; `0 <= n <= 64` so every coefficient is an exact i64);
`k` outside `0..n` gives 0. Nested sums that are empty at an outer index (`sum_{j=0}^{k-1}` at `k = 0`) are the empty sum, 0; an empty
range with literal bounds is refused as a typo. An unparenthesised body is read only when it extends to the end of the expression
(or an unmatched `)`) with no top-level `+` or `-`, where every reading agrees; otherwise it is refused as ambiguous. A compound
probability expression is hoisted once into a derived quantity (`BPR_n`, deduplicated) so it is not repeated per term.

Findings (measured, `tests/nl/test_sum_unroll.py`):

1. **Values are exact.** `binom_pmf` equals `math.comb * p^k * (1-p)^(n-k)` to 1e-12 relative, a pmf sums to 1, and the nested
   convolution `P(C2 > C1)` matches the analytic value (rel 1e-9).
2. **The 16-comparator convolution does not fit the engine.** One equation for 16 comparators is 6115 characters and its AST JSON
   exceeds the engine's 32768-byte bound (`expression JSON exceeds 32768 byte limit`); hoisting every pmf value instead needs 70+ model
   slots against `MAX_VARIABLES = 32`. Arrays of about 11 trials fit (M = 10 compiles; M = 12 does not). Expansion beyond 3000
   characters is refused with the rule and the alternative (`Binomial`, or a sum of independent draws with `prob_exceed`). Raising
   `MAX_VARIABLES` or the expression bound is a trusted-preflight decision and was NOT made.
3. **The exact route computes but cannot grade.** For M = 8 the run reports P_hi and P_lo (point values from the kernel; see the
   correction in `p1_8_fixed_value_claims_and_capacity_design.md`: they are NOT certified enclosures), then ends
   `COMPUTED_NO_CLAIM`. Two independent reasons: the obligation inlines the derived chain, so its numeric literals (coefficients)
   are not in the prompt's quote and the claim is not grounded (`ir/provenance.py` requires the obligation's numbers to be quoted);
   and even a trivially false fixed-value claim (`y = a*b = 6`, claim `y >= 10`) ends `INCONCLUSIVE_UNVERIFIED`, because the engine
   falsifies by counterexample over a free domain and a fixed-parameter value has none. So there is no verdict, advisory or certified,
   on this route; the value itself is the deliverable. This is the same limitation as `EQUILIBRIUM_VALUE_CLAIM`.

## Update: planner rules for the advisory target (after the latest live draw)

The last live run (core compiler) matched the target and failed at Stage 2 with `E_CONTRAST_NO_CLAIM`. The planner's brief wrote the
estimands in conditional notation (`prob_exceed(C(s2) > C(s1) | sigma = 0.02 V)`), invented trial counts ("n_a identical trials per
setting... the trial count is an assumption to be declared"), and described a separate "contrast estimand with success indicator",
with the real claim as one sentence after those. The planner block of the capability contract now carries a rule for this target
(`ir/capabilities.py`): each estimand is `P(expression > level)` over declared random quantities, one per setting with that setting's
numbers substituted; no conditional notation; no trial, replicate or confidence-level wording; no separate contrast estimand, only the
claim `P_a - P_b >= d` over the named estimands with `d` verbatim. It appears in the planner block only (tested), at a cost of about
100 tokens (planner block 1254 tokens, limit raised to 1270). This is a prompt change, verified offline only: whether a live planner
now writes a brief Stage 2 compiles has not been re-run.

## Update: a `random_var` that is a combination of draws becomes an observable (assembly repair)

The live run after the planner rules compiled past the claim and failed on a new Stage 2 slip: the difference of two counts declared as
`random_var C_low_diff`, which has no distribution (`needs a supported distribution`). `nl/assemble.py:_combined_draw_names` now
repairs this deterministically, under strict conditions: the role is `random_var`; its distribution does not parse; exactly ONE
equation defines it; and that equation reads at least one random variable with a supported distribution (or another repaired name, to
a fixed point). It is then an observable defined by its equation (note `random_var_is_a_combination_of_draws:<name>`), still sampled
through the draws it reads. No definition, two definitions, a definition that reads no draw, and a bad distribution with no equation
all fail exactly as before (tested). The Stage 2 prompt gets the matching one-line rule. Offline, the exact shape of the failed draw
(two Binomial arms, difference random_vars, estimands over them, a contrast claim) now compiles and its certified interval encloses
the exact probability difference. Not yet re-run on a live model.

## Update: the closed-form-sum ceiling, stated and steered

After the planner rules and the combined-draws repair, the next live draw compiled past both and failed with
`equation 'P_low_eq': expands to 8091 characters`: Stage 2 again wrote the exact pmf convolution for the probability, which at 16
trials is far past the 3000-character expansion cap (and, before that, the 32768-byte expression and 32-slot engine bounds). Refusing
it there is by design. Two changes, offline only:

1. The planner block for this target now says to describe the draws (each count one `Binomial(n, p)`, `p` a closed form) and never a
   closed-form pmf sum or convolution for the probability: the engine samples, and an exact sum for 16 trials exceeds its size limit.
2. The ceiling is part of the public manifest (`INDEXED_SUMS_OR_COMBINATORICS` guidance, README): an exact two-array convolution is
   practical only up to about 11 trials per array; beyond that, declare `Binomial(n, p)` draws and ask for `P(expression > level)`,
   which is sampled and certified statistically.

Honest state: across this prompt's live draws the model has failed at six different places, each fixed in turn, and prefers the
closed form when it is available. These rules reduce that pull; they cannot make it deterministic. A deterministic rewrite of a
recognised pmf-sum shape back into draws was considered and not built (fragile shape matching in the compile path).

## Update: regression sweep (live, core compiler) and the Gaussian-tail routing fix

- **WPT-style resonant link (global-extremum prompt):** `PARAM_SWEEP_GLOBAL_EXTREMUM`, compiled on attempt 1, `VERIFIED_FALSIFICATION`;
  `vault verify`: manifest ok, certificate ok, role `NEGATIVE_CONSTRAINT_ONLY`; the report reads "Run status: VERIFIED_FALSIFICATION".
- **Canary D (Gaussian tail, true claim):** the direct run sealed `ALGEBRAIC_CLOSURE`, no syntax errors, `INCONCLUSIVE_UNVERIFIED`
  (correct for a true claim; `vault verify` reports it not admissible as evidence, as designed).
- **Regression found:** at PLAN time the Gaussian-tail prompt was sent to the advisory Monte Carlo target and answered
  `NEEDS_CLARIFICATION` for a "second estimand", although it is a closed-form fixed-value claim. The advisory entry in the planner and
  feasibility blocks now says the target is NOT for a probability with a closed form in stated constants (write a formula and claim a
  bound on it; never ask for a second estimand). A single plan-only call after the fix routes it `OPTIMAL_DIRECT` to `COMPUTE_ONLY`.
  CORRECTION: an earlier version of this note said the brief dropped the bound; that came from reading a truncated print. The full
  brief keeps it ("Claim: The probability that Z exceeds 3.0 V is below 0.03"). What does fail is compiling that brief: one live run
  of the planner's brief ended `NL_UNGROUNDED_CLAIM` (the repair tried `RewriteEquation` on a nonexistent `eq_z_score`), while the raw
  prompt compiles and seals. Likely, not confirmed from one draw: the planner has no certified target for a claim about a fixed value,
  so it labels it `COMPUTE_ONLY` ("nothing is asserted"), and that label reaches the Stage 2 compiler; the brief also asks for extra
  quantities (a standardised deviation, an erfc form) that give the model more to get wrong.
- Not covered by this sweep: the ODE and sweep-existence targets (offline matrix only), and the 16-comparator prompt (see above).

## Status: the 16-comparator prompt, live (closing summary; live attempts stopped)

**Offline, the path works.** The 16-comparator model (two `Binomial(16, p)` arms, `prob_exceed` estimands, a contrast claim) compiles,
seals and runs to `COMPUTED_NO_CLAIM`, and the advisory interval encloses the exact gain, 0.8942 (the prompt's hand estimate of 0.891
is slightly off). Every piece it needs is built and tested: the stateless-draw kernel, the replicate runner (exact Clopper-Pearson),
the advisory evidence section, unrolled literal-bound sums, exact `comb`/`binom_pmf` by expansion, the combined-draws repair, the
probability-estimand claim form and the sampled-claim guard.

**Live, it has never compiled.** About ten live plan-and-run cycles on this prompt, far beyond the 2-3 prompt budget. The failure
moves between draws and each one was a different Stage 2 slip, fixed or steered in turn:

| Draw | Failure | Response |
|---|---|---|
| early | legacy compiler: dangling `xi_i`, unsupported `eq_p_*` syntax | core compiler required for this target |
| early | indexed sum / `binom` syntax | sum unrolling, exact `comb` / `binom_pmf` |
| 5 | exact pmf convolution as a closed form | planner rule: describe the draws, never a pmf sum |
| later | brief used conditional notation, trial counts, a separate "contrast estimand" | planner rules for the advisory target |
| later | `random_var` declared for a difference of two counts | assembly repair (combined draws become an observable) |
| later | exact pmf sum again, 8091 characters, past the cap | ceiling stated in the manifest (about 11 trials per array) |
| latest, run A | brief well-formed; `claim_2` could not be bound to its quote (`NL_UNGROUNDED_CLAIM`) | quote not stored at that time; core attempt log now stores claims |
| latest, run B | brief well-formed; Stage 2 declared estimands and no claim (`E_CONTRAST_NO_CLAIM`, failed after the re-ask) | none |

Runs A and B used the same kind of brief (symbols per setting, `Binomial` draws, one claim sentence) and failed at different steps, so
the last two failures are Stage 2 sampling variance, not a planner defect. The quote of the unbound `claim_2` was never read.

**What the live work did establish** (these generalise beyond this prompt): the closed-form Gaussian-tail prompt now reaches the
advisory check live (`FIXED_VALUE_CLAIM_CHECK`, `HOLDS`, enclosure [0.0227501319, 0.0227501319], exact 0.02275013195); the WPT-style
link prompt reaches `VERIFIED_FALSIFICATION` with a passing `vault verify`; threshold comparison is by value (B0); the planner
template keeps the event and the comparator in the one claim sentence; compile attempts, with the claims and quotes Stage 2 chose, are
stored for clarifications and for core failures.

**Decision: live attempts on this prompt stop here.** More prompt wording has diminishing returns on a sampling-noise failure, and a
deterministic claim-synthesis repair would add a second place where a claim is created (see below). Re-open only if the compile
success rate of the core compiler is measured offline over a recorded set of Stage 2 draws, not by single live runs.

**Not built, and why**
- **Claim synthesis for `E_CONTRAST_NO_CLAIM`.** Building the claim from the declared estimands and the brief's claim sentence would
  fix run B, but it makes the compiler author a claim. It would need the quote and threshold taken verbatim from the prompt, a single
  matching sentence, and the Claim Lock to cover it; no such conditions are written down. Not approved.
- **A certified verdict for this prompt** (option B exact convolution, or C a statistical falsification mode): see the design
  options above. The advisory interval is the ceiling today; a true claim cannot become `VERIFIED_DISCOVERY` in any case (Falsum
  falsifies, it does not verify).

**What would change the picture:** a recorded corpus of Stage 2 draws replayed offline (a success rate with a confidence interval
instead of one-off live runs), an explicit decision on claim synthesis, or approval to promote `HYPO_NL_STAGE2=core` (still `legacy`
by default; five legacy-format replay tests would have to be pinned first).
