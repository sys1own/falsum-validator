# Edge-case sweep 7: six live prompts, forensic diagnosis, fix blueprint

Date: 2026-12-16. Code under test: `HEAD` = `7dfeebd`. No production code or test was changed.

Claim labels used below:

- **[Live]** Observed in a live run (one draw per prompt, `deepseek-v4-pro`).
- **[Replay]** Observed in an offline replay: a hand-written Stage 2 core fed through the real compiler and pipeline, no LLM calls, offline literature.
- **[Code]** Verified in code (`file:line`, paths relative to `hypo_verify/`).
- **[Proposed]** A proposed fix, not implemented.

Method notes:

- The installed native module predated the last Rust change, so it was built from `HEAD` in a temporary copy outside the git tree. All runs used that copy.
- Runs went through the real CLI entry point via a small launcher that loaded the LLM key in-process and recorded events. Literature search was online (the application default).
- The extra calls in tests 5 and 6 are the engine's own Best-of-N sampling. No prompt was re-run.
- The two fixes for test 1 were also prototyped in a second throwaway copy to find hidden follow-on blockers. The prototype was deleted.

## 1. Executive summary

| # | Target | Expected | Actual **[Live]** | Proof mode | Gates | Engine | `vault verify` | Tokens in / out | Time | Severity |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | `PARAM_SWEEP_UNIVERSAL` (cube root) | `VERIFIED_DISCOVERY` | `INCONCLUSIVE_UNVERIFIED` (`SI_OR_SEMANTIC_MISMATCH`) | `DUAL_MODE2B_UNIVERSAL_INTERVAL`, not closed | 5/8 | `isolated_python` | manifest ok, not admissible | 5,134 / 1,811 | 76.7 s | **P1-ENGINE** |
| 2 | `FIXED_POINT_STABILITY` | `VERIFIED_DISCOVERY` | `VERIFIED_DISCOVERY` | `FIXED_POINT_KRAWCZYK_HURWITZ` | 8/8 | `native_rust` (+ `isolated_python`, crashed) | ok, `EVIDENCE` | 5,739 / 2,105 | 88.4 s | PASS, **P2-UX/REPORT** |
| 3 | `FIXED_POINT_BOUNDARY` trap | `INCONCLUSIVE_UNVERIFIED` | `INCONCLUSIVE_UNVERIFIED` (`TAUTOLOGICAL_TARGET`) | none (stopped at planning) | n/a | none | **`VAULT_MANIFEST_MISSING`** | 5,360 / 3,202 | 48.2 s | PASS, **P2-UX/REPORT** (latent P1) |
| 4 | `ODE_PARAM_THRESHOLD` (windowed) | `VERIFIED_FALSIFICATION` | `VERIFIED_FALSIFICATION` | `MODE2A_COUNTEREXAMPLE` | 8/8 | `native_rust`, `isolated_python` | ok, `NEGATIVE_CONSTRAINT_ONLY` | 9,720 / 2,875 | 39.5 s | PASS, **P2-UX/REPORT** |
| 5 | `PARAM_SWEEP_GLOBAL_EXTREMUM` (2D) | `VERIFIED_DISCOVERY` | `VERIFIED_DISCOVERY` | `DUAL_MODE2A_EXISTENCE_WITNESS` | 8/8 | `native_rust`, `isolated_python` | ok, `EVIDENCE` | 25,559 / 8,424 | 65.6 s | PASS, **P2-UX/REPORT** |
| 6 | zero-margin `e` probe | `INCONCLUSIVE_UNVERIFIED` | `INCONCLUSIVE_UNVERIFIED` (`LoweringError`) | none (stopped at planning) | n/a | none | **`VAULT_MANIFEST_MISSING`** | 20,885 / 2,853 | 27.0 s | Right verdict, wrong reason: **P1-COMPILER** |

Total: 72,397 input and 21,270 output tokens.

**Most important finding, not from the six prompts: P0-SOUNDNESS.** A follow-up replay on built-in constants produced both a false `VERIFIED_DISCOVERY` and a false `VERIFIED_FALSIFICATION` with `pi` (finding S1). None of the six live verdicts is affected.

No live run emitted a false verdict or a false boundary discovery.

## 2. Per-test evidence

### Test 1: AUV cube-root speed ceiling

- **[Live]** `OPTIMAL_DIRECT`, target `PARAM_SWEEP_UNIVERSAL`, 0 repairs, 1 draw.
- **[Live]** SciIR: `PARAM_SWEEP`, `FORALL`, symbols `A, C_d, rho, P_cap, P_shaft, P_eff, v`; `P_eff = min(P_shaft, P_cap)`, `v = ((2*P_eff)/((rho*C_d)*A))^(1/3)`; claim `v <= 3.00`. The model is correct.
- **[Live]** Failed gates: `phi_fid`, `phi_active`, `phi_epistemic`. The last two follow from the first. Nothing was solved (`solver_calls=0`, `boxes_evaluated=0`, `epsilon_total=0`). Receipt `INCONCLUSIVE_ILL_POSED`, `reason_code=NONE`.
- **[Live]** Ground truth check: `v_max = 2.8608546 m/s`.
- **[Replay]** `v <= 3.00` and the false `v <= 2.50` both fail with `SI_OR_SEMANTIC_MISMATCH`.
- **[Replay, prototype]** Fixing only the dimension inference (E1) exposes a second blocker, `NATIVE_HEALING_DOMAIN_MISMATCH` (E2). With both fixed, `v <= 3.00` gives `VERIFIED_DISCOVERY` 8/8 and `v <= 2.50` gives `VERIFIED_FALSIFICATION` 8/8.
- **[Live]** Rendering: the message names no equation, although the model is dimensionally correct. A static model has a `stage1/rk4_ode/...` purity row. "No feasibility assessment recorded."

### Test 2: electro-thermal equilibrium

- **[Live]** `OPTIMAL_DIRECT`, `FIXED_POINT_STABILITY`, 0 repairs. SciIR: `FIXED_POINT`, `EXISTS`, states `v [V]`, `T_d [K]`, constants `V_s, tau_v, g_0, alpha, beta, tau_T`; four box obligations.
- **[Live]** 8/8. `epsilon_total = 2.91e-05`. `v` in [1.102920939165092, 1.102920939165679], `T_d` in [9.731476784384533, 9.731476784406764]. Krawczyk contraction 1.14e-05, `INTERVAL_ROUTH_HURWITZ` margin 2.3134, 79 boxes, 39 excluded.
- **[Live]** Ground truth check: `(1.1029209, 9.7314768)`, `tr J = -2.3134`, `det J = 1.3024`. Matches.
- **[Code]** Uniqueness is enforced: a unique-equilibrium question is refused unless enumeration is complete and exactly one root is in the box (`research/equilibria.py:446`).
- **[Live]** Report flaws:
  - The certified run shows contract status `ERROR`, "0 VERIFIED" and "Final telemetry: error=1". The kernel raised `OverflowError: math range error` (finding K1).
  - The headline "hypothesis" is only the box bounds. It says neither "unique" nor "stable".
  - `-0.5` renders as `-((1.0 / 2.0))`.
  - Both equilibrium intervals print with identical endpoints, hiding their width.

### Test 3: no-transition bandpass trap

- **[Live]** Stopped at planning: `TAUTOLOGICAL_TARGET`, `claim_1: DOMAIN_ENTAILED`. No boundary verdict.
- **Why this is sound:** `G` ranges over [0.4856, 1.0], so `G >= 0.40` really is entailed by the domain (**[Code]** `research/claims.py:623`, `research/sealed_plan.py:115`).
- **[Replay]** `G >= 0.40`, `G > 0.40`, `G >= 0.48` and `G >= 0.4856` are all rejected as tautological. The flipped `G < 0.40` is rejected by the claim-fidelity checks. None emits a boundary.
- **[Replay]** Positive control: `G >= 0.60` on [1000, 1250] has one real crossing but ends `FORMAL_EVIDENCE_UNVERIFIED: formal division requires a domain-proven nonzero denominator`. Writing the same formula as `(Q*(...))^2` instead of `Q^2*(...)^2` gives `VERIFIED_BOUNDARY_DISCOVERY` 8/8 (finding E3). So the live prompt's family cannot currently certify a real boundary as usually written.
- **[Live]** UX: "definitional or domain-entailed" does not tell the user that no transition exists. The CLI prints no report body. The archive has no manifest (finding V1).

### Test 4: windowed supercapacitor floor

- **[Live]** `ODE_PARAM_THRESHOLD`, 0 repairs. SciIR: `ODE_PDE`, `FORALL`, two states, `V1_min_window = V_1` with reduction `TRAJECTORY_MIN` over window [4, 10].
- **[Live]** 8/8, `epsilon_total = 7.28e-10`, `rho_conv = 0.799`, apparent order 5.13. Witness `I_load = 0.85`, `t = 10`, `V1_min_window = 2.688112`, margin -0.511888.
- **[Live]** Independent check: at 0.85 A the windowed minimum is 2.688112, matching the witness. At 0.2 A it is 3.827. At 1.5 A it is **1.497**, not the 1.1 quoted in the test brief. The expected verdict is unchanged.
- **[Live]** Report flaws:
  - `energy_drift=1.000000e+300` and `max_abs_change=1.000000e+300` appear in telemetry (finding R3).
  - The headline reads `V1_min_window >= 3.2`, dropping the window and the `min`.
  - The obligation name `min_voltage_universal` is listed as a metric with no unit.

### Test 5: 2D cryogenic insulation trade-off

- **[Live]** `PARAM_SWEEP_GLOBAL_EXTREMUM`, 3 draws (1 clean), 0 repairs, advisories `global_min:P_tot_min:upper`, `existence_claims_rejoined:claim_1+claim_2`.
- **[Live]** 8/8, `epsilon_total = 7.32e-13`. `P_tot_min` in [353.412139, 353.4121744]. Witness `(0.035073, 0.036824) m`, `P_tot = 371.069662`, `d_tot = 0.071897`, margin in [0.013084, 0.013103].
- **[Live]** Ground truth check: minimum 353.41217 W at (0.044489, 0.052615). The brief's witness gives 359.208 < 371.083. Matches.
- **[Live]** Report flaws:
  - A `VERIFIED_DISCOVERY` report shows contract stage `FALSIFIED`, because the nominal midpoint violates an existence claim.
  - `(21.0 / 20.0)` is shown for `1.05`.
  - The boolean `claim_1_2 = 0.14` appears as a metric.
  - `d1` and `d_2` are named inconsistently in the sealed model (the user wrote `d_1`, `d_2`).

### Test 6: zero-margin `e` probe

- **[Live]** 4 calls. The front end logged `nl_sealed`, then research-side lowering failed: `TRAJECTORY_REDUCTION_REQUIRES_DIFFERENTIATED_STATE ... 'r_max' uses TRAJECTORY_MAX`. No repair was attempted. Raw draws are not archived, so the live draw's exact shape cannot be recovered.
- **[Replay]** The identical error is reproduced when `tau` is the `independent_var` and the `max` functional carries a window equal to the horizon (finding C2).
- **[Replay]** Both spellings of Euler's number fail to compile: `e_euler` gives `E_UNDEFINED_SYMBOL`, `e` gives `E_CONTRACT_VIOLATION: Symbol "e" is not declared`. `pi` verifies 8/8 (finding C1).
- **[Replay]** Soundness, written as `tau*exp(1-tau)` or with literal digits:

| Claim | Truth | Result |
|---|---|---|
| `r <= 1.0` (zero margin) | true | `INCONCLUSIVE`, 7/8, `BUDGET_EXHAUSTED` |
| `r < 1.0` | false only at `tau = 1` | `INCONCLUSIVE`, `BUDGET_EXHAUSTED` |
| `r <= 1.000000001`, `r <= 1.001`, `r >= 0` | true | `VERIFIED_DISCOVERY` 8/8 |
| `r <= 0.999999999`, `r <= 0.999` | false | `VERIFIED_FALSIFICATION` 8/8 |

The `e`-based zero-margin path fails closed. That is correct and should stay. The `pi` probes in S1 show the same guarantee does not hold for exact-arithmetic proofs over rounded constants.

## 3. Forensic root-cause findings

### Constants and `ir/`

**S1 (P0-SOUNDNESS): built-in constants are rounded to a double, then treated as exact.**

- **[Code]** `pi` and `e_euler` become `Const { value: f64, exact: None }` (`_native/src/scope_check.rs:696-712`). The renderer emits `repr(float(value))` (`ir/lower.py:58-62`), so the proof sees the exact decimal `3.141592653589793`, which is less than π.
- **[Replay]** `r = pi*tau`, `tau` in [0.5, 1.0]:

| Claim | Truth | Result |
|---|---|---|
| for all: `r <= 3.141592653589793` | **false** | **`VERIFIED_DISCOVERY` 8/8**, `DUAL_MODE1_UNIVERSAL_UNSAT` |
| exists: `r > 3.141592653589793` | **true** | **`VERIFIED_FALSIFICATION`**, `MODE1_DEDUCTIVE_MUS` |
| for all: `r > 3.0` (control) | false | `VERIFIED_FALSIFICATION`, `MODE2A_COUNTEREXAMPLE` |

- The claim is wrong by about 2.4e-16, so it needs a threshold written to double precision. It is still a certificate for a false statement.
- **Sibling class:** any built-in constant. `e` inherits it as soon as C1 is fixed.
- **[Code]** `ir/expr_ast.py:309` also lowers constants to `float`, so long user literals may be affected. This was not probed.

**C1 (P1-COMPILER): the layers disagree about Euler's number.**

| Layer | Accepts |
|---|---|
| NL expression validator (`nl/expressions.py:53`) | `pi`, `e` |
| Native scope check (`_native/src/scope_check.rs:696-712`) | `pi`, `e_euler` |
| Capability contract shown to the model (`ir/capabilities.py:314`) | `pi`, `e_euler` |
| Unit algebra (`ir/unit_algebra.py:291`) | `pi`, `e`, `e_euler` |

**[Code]** Other allow-lists (`research/uniqueness.py:211`, `runtime/kernel_runner.py:92`, `research/blueprint_compiler.py:38`) know `e` but not `e_euler`. The model is told to write a name the front end rejects.

### NL front end

**C2 (P1-COMPILER): normalisation order leaves a trajectory reduction on a static model.**

- **[Code]** `nl/normalize.py:396-420` removes un-windowed `max`/`min` functionals from algebraic models. The step that strips a window equal to the horizon runs afterwards (`nl/normalize.py:421`).
- The pointwise rewrite (`nl/assemble.py:507`) only covers `sweep_param`, not `independent_var`.
- The front end seals the model. The research-side check rejects it later (`ir/lower.py:818`), where no repair loop exists.
- **[Replay]** A `parameter`-role `tau` with a window fails closed with `E_INVALID_FUNCTIONAL_SPEC`, which is acceptable.

### Rust `_native`

**E1 (P1-ENGINE): dimension inference drops units for most exponents.**

- **[Code]** `_native/src/holographic_hin.rs:1051-1063`: dimensions propagate only when the exponent is a literal integer. Anything else returns dimensionless with no warning.
- **[Replay]** With `x` in m³/s³: `x^2` is correct. `x^(1/3)`, `x^0.5`, `x^-1`, `x^-2`, `x^(2/1)`, `pow(x,3)` and `cbrt(x)` all return dimensionless.
- **Sibling class:** every rational or negative power of a dimensioned base, at both call sites (`research/meaningfulness.py:2636`, `research/default_verification.py:951-975`).
- **[Code]** Related: `sqrt` halves each `i8` exponent with integer division (`holographic_hin.rs:1098-1111`), so odd exponents truncate silently.
- **Latent risk:** returning "dimensionless" could let a wrong equation pass where the target is dimensionless. The NL path is currently guarded by the Python unit algebra, which rejected wrong-unit `^0.5` and `sqrt` equations **[Replay]**.

**E3 (P1-ENGINE): formal evidence loses non-negativity through a product.**

- **[Code]** An even power gets bounds `(0, inf)` (`_native/src/buckingham_pi.rs:602`). `iv_mul` returns `None` for any non-finite product (`:442-450`). A product is `positive` only if both factors are (`:574`), so `Q^2 * x^2` with `x` possibly zero is no longer known non-negative. Then `1 + Q^2*x^2` is not positive, and division by its square root is refused (`:620-621`, `known_nonzero` at `:477`).
- **[Replay]** Confirmed by the grouping change in test 3.
- **Sibling class:** any resonance or Lorentzian form `1/sqrt(1 + k^2 (...)^2)` or `1/(1 + a*x^2)`.

### `research/`

**E2 (P1-ENGINE): non-dyadic constant exponents are rejected as "healing".**

- **[Code]** `research/meaningfulness.py:2570` requires `y.lo == y.hi`. For 1/3 the outward-rounded enclosure is necessarily two-sided. The comment just above says such a constant is one exact point.
- **[Replay]** 1/2 and -7/2 pass. 1/3, 2/3, 1/5, 2/5 and -1/3 fail.

**V1 (P2): planning failures are not verifiable.**

- **[Code]** `research/pipeline.py:726-742` writes `report.md`, `metadata.json` and the certificate, but no `manifest.json`.
- **[Live]** `vault verify` reports `INTEGRITY ERROR [VAULT_MANIFEST_MISSING]` for both planning failures, which reads like tampering.

**D1 (P2): receipts carry no reason code.**

- **[Code]** `research/pipeline.py:798` hard-codes `InconclusiveReasonCode.NONE`, although `ir/total_fsm.py:104` already maps `SI_OR_SEMANTIC_MISMATCH` to `DIMENSIONAL_INCONSISTENCY`.

### Report and UI

**K1 (P2-UX): the fixed-point kernel runs ODE right-hand sides as an iteration map.**

- **[Code]** `ir/lower.py:603-649` assigns each balance back into its state (`_next_v = RHS; v = _next_v`). For `dx/dt = f(x)` this is not a meaningful iteration.
- **[Live]** In test 2 it overflowed `exp`. The certificate did not depend on it.

**R1-R6 (P2-UX/REPORT):**

| ID | Flaw | Cause |
|---|---|---|
| R1 | "No feasibility assessment recorded" in all four compiled reports **[Live]** | **[Code]** `research/sealed_plan.py:236-241` returns `feasibility` beside the blueprint but never sets it on it; `research/reporter.py:573` reads the blueprint |
| R2 | Contract status `ERROR` or `FALSIFIED` inside verified reports | **[Code]** table at `research/reporter.py:629` shows the nominal kernel status with no qualifier |
| R3 | `1e+300` drift values | **[Code]** the windowed-min seed is `1e300` (`ir/lower.py:1033`); drift is `abs(state - initial)` (`research/pipeline.py:251-254`) |
| R4 | `-((1.0 / 2.0))`, `(21.0 / 20.0)` | **[Live]** rationals are not folded back to the user's decimals |
| R5 | Headline omits window, `min`, "unique", "stable" | **[Live]** headline is built from the lowered predicate only |
| R6 | Zero-width intervals; obligation names listed as metrics | **[Live]** display formatting |

No raw `^`, broken underscore or leaked placeholder was seen in the three certified reports.

## 4. Proposed universal fixes (design blueprint, not implemented)

### S1: enclose built-in constants **[Proposed]** (risk: High)

- **Files:** `_native/src/scope_check.rs`, `ir/lower.py`, `ir/expr_ast.py`, the Z3 lowering in `research/meaningfulness.py`, `_native/src/adjoint.rs`.
- **Design:** keep a symbolic identity for `pi` and `e_euler` down to each prover, and give each an outward enclosure `[prev(double), next(double)]` that contains the true value.
- **Invariants:**
  - A universal proof must hold for every value in the enclosure.
  - A counterexample or witness must also hold for every value in the enclosure. The constant must never become a searched variable.
  - A claim tighter than the enclosure ends `INCONCLUSIVE_UNVERIFIED`.
- **Interim fail-closed option (Medium):** if a claim-reaching expression contains a built-in constant, do not close it through the exact point-constant Z3 path. The interval path must use the enclosure too: today it treats literals as points (`adjoint.rs:175`).
- **Tests:** the three `pi` rows in S1 (the first two must be `INCONCLUSIVE`, the control unchanged), plus the same three for `e_euler`.

### E1: rational exponents in dimension inference **[Proposed]** (risk: Medium)

- **Files:** `_native/src/holographic_hin.rs` (`^`/`**`, `pow`, `sqrt`, `cbrt`), and one shared scaling helper for both Python call sites.
- **Design:** fold a constant exponent (literal, unary minus, `+ - * /`) into an exact integer rational `p/q`. Scale each dimension by it. Extend the existing `dim_scale` (`meaningfulness.py:2618-2630`) with the exponent denominators.
- **Fail closed:** a non-constant exponent on a dimensioned base, a non-representable result or `i8` overflow must push a dimensional warning, never silently return dimensionless.
- **Do not** relax `all_valid` or the expected-dimension comparison.
- **Tests:** the eight forms listed under E1; wrong-unit controls (`x^-1` declared dimensionless, `sqrt` of an odd dimension) must be rejected.

### E2: accept exact rational exponents **[Proposed]** (risk: Low)

- **File:** `research/meaningfulness.py:2570`.
- **Design:** apply the `y.lo != y.hi` rejection only when `_fraction(exponent)` is `None`.
- **Keep:** the `x.lo >= 1e-30` positive-base guard, the near-integer guard and the magnitude guard.
- **Tests:** with E1, `v <= 3.00` verifies and `v <= 2.50` is falsified (both seen in the prototype). Add 2/3 and -1/3, and a base that reaches zero or goes negative, which must still be refused.

### E3: track non-negativity separately from finite bounds **[Proposed]** (risk: Medium)

- **File:** `_native/src/buckingham_pi.rs`.
- **Design:** add a `nonnegative` fact independent of `bounds`: set by even powers, `abs`, `sqrt`, `exp`; preserved by products and sums of non-negative terms. Keep `positive + nonnegative => positive`.
- **Invariant:** non-negative never implies nonzero. A denominator must still be proven strictly positive or bounded away from zero.
- **Tests:** both groupings of the one-crossing control give `VERIFIED_BOUNDARY_DISCOVERY`. No-transition cases (`0.40`, `0.48`, `0.4856`) and the two-crossing `0.60` on [800, 1250] must never give a single-boundary verdict. `1/(a*x^2)` over a box containing 0 must stay refused.

### C1: one constant table **[Proposed]** (risk: Low, after S1)

- **Files:** `nl/expressions.py`, `ir/function_registry.py` (`BUILTIN_CONSTANTS` as the single source), the allow-lists under C1.
- **Design:** accept `e_euler` everywhere. Rewrite bare `e` to `e_euler` only when no declared quantity is named `e`, so a user's charge, eccentricity or strain always wins.
- **Order:** ship with or after S1, or it widens the P0 to `e`.
- **Tests:** `e_euler*tau*exp(-tau) <= 1.001` verifies, `<= 0.999` is falsified, `<= 1.0` stays `INCONCLUSIVE`; a declared `e = 1.6e-19 C` is not overwritten.

### C2: fix normalisation order **[Proposed]** (risk: Low)

- **Files:** `nl/normalize.py`, `nl/assemble.py`.
- **Design:** strip horizon-equal windows before removing algebraic functionals. A narrower window on a static model must become a sweep over that window, or fail closed with a repairable front-end diagnostic. Never drop it.
- **Also:** run `trajectory_reduction_diagnostics` inside the front-end compile, so the repair loop can see it.
- **Tests:** `independent_var` with a horizon-equal window at thresholds 0.999, 1.0, 1.001; a narrower window must not be widened.

### Reporting and archive **[Proposed]** (risk: Low unless noted)

| ID | Change | Test |
|---|---|---|
| T3 message | In `research/sealed_plan.py:115`, when the question asks for a boundary and the claim is domain-entailed, say "no transition in the stated domain". Verdict stays `INCONCLUSIVE`. Print no uncertified numbers. | four no-transition replays |
| V1 | Write a manifest for planning failures; they stay not admissible as evidence | `vault verify` says "manifest ok; not admissible" |
| D1 | Derive `reason_code` through the `total_fsm` mapping | dimension failure gives `DIMENSIONAL_INCONSISTENCY` |
| R1 | Pass feasibility to the report without changing what `_feasibility_gate` decides | report prints the verdict; refusal tests unchanged |
| R2 | Label the table "nominal-point kernel status" | existence-claim report |
| R3 | Exclude reduction slots from drift, or omit sentinel values | no `1e+300` in any report |
| K1 (Medium: changes kernel digests) | For residual semantics, evaluate the residual without assigning it to the state. Leave true `FIXED_POINT_MAP` models alone. | test 2 contract has no `ERROR` |
| R4-R6 | Fold rationals to decimals for display only; show window and operator in the headline; print outward-rounded interval ends | snapshot tests |
| Telemetry | Archive redacted raw draws for planning failures | would have settled test 6 |

### Should **not** change

- The `TAUTOLOGICAL_TARGET` rejection of a claim that holds everywhere (test 3).
- `BUDGET_EXHAUSTED` on a zero-margin interval proof (test 6). Do not add tolerance or budget to close it.
- The completeness requirement for unique equilibria (`equilibria.py:446`).
- Any gate, to make test 1 pass. Fix the inference instead.

## 5. Recommended next-patch scope

1. **S1** (P0): at least the interim fail-closed guard, with the three `pi` regressions.
2. **E2 + E1**: together they unlock fractional-power physics (test 1).
3. **C2**: small, deterministic, removes the test 6 planning failure.
4. **C1**: after S1.
5. **E3**: unlocks boundary discovery for resonance-type expressions.
6. **V1, D1, R3, R1**: cheap trust and clarity fixes.
7. **K1, R2, R4-R6, T3 message**: polish.

Intentional fail-closed behaviour, to keep as is: the test 3 rejection, the zero-margin outcome in test 6, the `INCONCLUSIVE` on strict `r < 1.0`, and refusal of non-positive bases under fractional powers.

Run every regression offline (replay) before any further live verification.

## 6. Resolution addendum

The sections above describe the code at `7dfeebd` and are left as written. S1 was fixed in `f893dcc`, the degree and nat unit conversions in `6c1383a`, and the rest in `bc1f9da`.

| ID | Status | What changed |
|---|---|---|
| E1, E2 | Closed | Constant exponents are folded into exact rationals; anything else on a dimensioned base fails closed. |
| C1, C2 | Closed | One constant table; a declared `e` wins (it appears as `e_q` in artifacts). Windows are normalized before extrema are read pointwise; a narrower window on a static model fails closed. |
| E3 | Closed | Non-negativity survives products and sums and never proves a value nonzero. |
| V1, D1, R1, R3, T3 | Closed | As proposed. |
| R2, R4, R6 | Closed | Display only. |
| R5 | Partly closed | The headline is unchanged; the report now also quotes the claim as asked. |
| K1 | Closed differently | The kernel still writes the balance value, because the fidelity audit samples it (not writing it broke 36 tests). A residual-balance model now runs one step, so nothing is iterated. |
| New | Closed | A claim unit that contradicts a dimensionless quantity and the quote's own "dimensionless" wording is cleared. Found in the live re-run of test 3. |

Offline gates on `bc1f9da`: `cargo test --release` 75 passed; `ruff --select F821,PLW1514` clean; `pytest -m "not live" -n 4` 1757 passed, 1 skipped.

Live re-verification (one draw per prompt, `deepseek-v4-pro`, workspace outside the git tree, deleted afterwards):

| Prompt | Verdict | Proof mode | Gates | `vault verify` | Tokens in / out |
|---|---|---|---|---|---|
| 1, cube-root speed | `VERIFIED_DISCOVERY` | `DUAL_MODE2B_UNIVERSAL_INTERVAL` | 8/8 | ok, `EVIDENCE` | 4,556 / 1,413 |
| 3, one crossing | `VERIFIED_BOUNDARY_DISCOVERY` | boundary | 8/8 | ok, `EVIDENCE` | 9,306 / 2,562 |
| 3, trap, first draw | `INCONCLUSIVE_UNVERIFIED` (`E_CLAIM_UNIT_MISMATCH`) | none (planning) | n/a | manifest ok, not admissible | 14,362 / 9,320 |
| 3, trap, after the fix | `INCONCLUSIVE_UNVERIFIED` ("no transition in the stated domain") | none (planning) | n/a | manifest ok, not admissible | 11,812 / 3,255 |
| 6, zero margin | `INCONCLUSIVE_UNVERIFIED` (`BUDGET_EXHAUSTED`) | `DUAL_MODE2B_UNIVERSAL_INTERVAL`, not closed | 7/8 | manifest ok, not admissible | 4,491 / 970 |

The second trap draw is not evidence that the new unit rule fired live; the rule is covered by offline replay.
