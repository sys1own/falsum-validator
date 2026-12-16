# Edge-case sweep 8: six live prompts, forensic diagnosis, fix blueprint

Date: 2026-12-16. Code under test: `HEAD` = `6b99d36`. No production code or test was changed.

Claim labels:

- **[Live]** Observed in a live run (one run per prompt, `deepseek-v4-pro`).
- **[Replay]** Observed offline: a hand-written Stage 2 core or boundary form fed through the real front end and pipeline, or a direct call into the code. No LLM calls, offline literature.
- **[Code]** Verified in code (`file:line`, paths relative to `hypo_verify/`).
- **[Proposed]** A design, not implemented in this repository.

Method notes:

- The installed `_native` module could not be proven equal to `HEAD` (no Rust source is newer than it, but its hash differs from a fresh build of the same size). All runs therefore used a wheel built from `git archive HEAD` in a temporary directory outside the git tree.
- Runs went through `hypo_verify.cli.main(["run", ...])` via a launcher that loaded the LLM key in-process from `.env`. Literature search was online.
- No prompt was re-run. The extra Stage 2 calls are the engine's own Best-of-N sampling.
- Raw model draws were **not** recoverable: they are not archived, and `HYPO_LLM_RESPONSE_CAPTURE_DIR` wrote nothing on the CLI path (**[Code]** `llm/response_capture.py:21-22` needs an active run id). Replays are representative payloads, not the live draws.
- "Prototype" below means a small patch applied to a second throwaway copy to look for follow-on blockers. All temporary copies were deleted.

## 1. Executive summary

| # | Target | Expected | Actual **[Live]** | Proof mode | Gates | Engine | `vault verify` | Tokens in / out | Time | Severity |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | `PARAM_SWEEP_UNIVERSAL` (Child-Langmuir) | `VERIFIED_DISCOVERY` | `INCONCLUSIVE_UNVERIFIED` (dimensional inconsistency) | none | not evaluated | `isolated_python` | manifest ok, not admissible | 10,408 / 2,965 | 88.0 s | **P1-ENGINE** |
| 2 | `PARAM_SWEEP_UNIVERSAL` (inverter) | `VERIFIED_DISCOVERY` | `VERIFIED_DISCOVERY` | `DUAL_MODE2B_UNIVERSAL_INTERVAL` | 8/8 | `native_rust`, `isolated_python` | ok, `EVIDENCE` | 8,648 / 1,502 | 28.7 s | **PASS** |
| 3 | `FIXED_POINT_STABILITY` (4D cascade) | `VERIFIED_DISCOVERY` | `VERIFIED_DISCOVERY` | `FIXED_POINT_KRAWCZYK_HURWITZ` | 8/8 | `native_rust`, `isolated_python` | ok, `EVIDENCE` | 13,740 / 5,570 | 57.6 s | PASS, **P2-UX/REPORT** |
| 4 | `ODE_PARAM_THRESHOLD` (2 parameters) | `VERIFIED_FALSIFICATION` | `INCONCLUSIVE_UNVERIFIED` (`TEMPORAL_UNIVERSAL_DOMAIN_UNVERIFIED`) | none | not evaluated | `isolated_python` | manifest ok, not admissible | 21,780 / 4,060 | 48.3 s | **P1-ENGINE** |
| 5 | `PARAM_SWEEP_EXISTENCE` (island) | `VERIFIED_DISCOVERY` | `VERIFIED_DISCOVERY` | `DUAL_MODE2A_EXISTENCE_WITNESS` | 8/8 | `native_rust`, `isolated_python` | ok, `EVIDENCE` | 8,924 / 1,859 | 37.6 s | PASS (P1 sibling, E5) |
| 6 | `FIXED_POINT_BOUNDARY` (two crossings) | `INCONCLUSIVE_UNVERIFIED` | `NEEDS_CLARIFICATION` | none | not evaluated | none | **`VAULT_MANIFEST_MISSING`** (nothing archived) | 10,845 / 4,785 | 64.1 s | **P1-COMPILER** |

Total: 74,345 input and 20,741 output tokens over 21 calls.

**Most important finding: P0-SOUNDNESS (replay only, finding B1).** With three crossings in the box, the boundary certifier returns `VERIFIED_BOUNDARY_DISCOVERY` 8/8 for one of them and does not mention the other two. The live prompt has two crossings and is not affected. No live run emitted a false verdict.

## 2. Per-test evidence

### Test 1: Child-Langmuir current ceiling

- **[Live]** `OPTIMAL_DIRECT`, target `PARAM_SWEEP_UNIVERSAL`, 3 draws, 0 repairs.
- **[Live]** SciIR: `PARAM_SWEEP`, `FORALL`. Constants `eps0`, `e_q`, `m_e`; swept `V`, `d_q`; `J = (4/9)*eps0*sqrt(2*e_q/m_e)*V^(3/2)/d_q^2` in A/m². The user's `e` was correctly kept as a charge (not Euler's number).
- **[Live]** Failure: `FORMAL_EVIDENCE_UNVERIFIED: Dimensional Inconsistency at J:0: a fractional or out-of-range SI exponent has no exact representation`.
- **Ground truth:** `J_max = 4667.9039 A/m²`, so the claim is true.
- **[Replay]** Three separate blockers sit behind each other (E1, E2, C1). With all three patched: `J <= 5000` and `J <= 4668` verify; `J <= 4667` and `J <= 4000` are falsified. With any one unpatched the true claim stays inconclusive.
- **[Live]** The sealed blueprint's assumption ledger says `d_q` in `[0.002, 0.01]` is "Assumed range: the prompt does not state it". The prompt does state it.

### Test 2: third-harmonic inverter ceiling

- **[Live]** `PARAM_SWEEP`, `FORALL`; `phi` swept, `V1`, `V3` constants, `v`, `v_mag` derived. 1 draw, 0 repairs.
- **[Live]** 8/8, `epsilon_total = 4.44e-44`, `rho_conv = 0`. Certified margin lower bound 2.762210693 over 39 boxes (20 certified).
- **Ground truth:** `max |v| = 86.60400 V`; the true margin is 5.396 V, so the bound is valid and conservative.
- **[Replay]** Controls are all correct: `<= 86.7` verifies, `<= 86.5` and `<= 80` are falsified.
- **[Live]** Minor report flaws: see R8, R10.

### Test 3: 4D cyclic negative-feedback cascade

- **[Live]** `FIXED_POINT`, `EXISTS`, 13 symbols, 4 balances, 8 box obligations. 3 draws, 0 repairs.
- **[Live]** 8/8, `epsilon_total = 2.84e-06`. All four coordinates in `[1.3787967001295, 1.3787967001296]` mol/m³, Krawczyk contraction 2.280348159e-07, `INTERVAL_ROUTH_HURWITZ` certified margin 4.
- **Ground truth:** `x^3 + x - 4 = 0` gives 1.37880. The printed margin 4 equals the first Hurwitz determinant; `Δ3 ≈ 43.03` is not printed. The IFT sensitivities were checked by hand and are correct.
- **[Replay]** A box excluding the root (`[1.5, 2.0]`) and an unstable variant (exponent 8) both give `VERIFIED_FALSIFICATION` (`FIXED_POINT_EXHAUSTIVE_ENCLOSURE`).
- **[Live]** Report flaws are substantial (R1, R2, R3, R5): the metric table shows **`x_1 = -0.0486486 mol/m³`**, a negative concentration that is really the balance residual at the nominal point.

### Test 4: autocatalytic batch reactor peak

- **[Live]** Target `ODE_PARAM_THRESHOLD`; `ODE_PDE`, `FORALL`; states `C_A`, `C_B`; swept `k1`, `k2`; `C_B_max` = `TRAJECTORY_MAX` of `C_B`; `dt = 0.05`, 400 steps. 3 draws, 0 repairs. The sealed model is correct.
- **[Live]** `INCONCLUSIVE_UNVERIFIED: TEMPORAL_UNIVERSAL_DOMAIN_UNVERIFIED`.
- **Ground truth (independent SciPy integration):** midpoint 0.1791; `k1` slice max 0.3176; `k2` slice max 0.4162; corner `(1.2, 0.2)` 0.5433 > 0.45. The claim is false.
- **[Replay]** Reproduced. With joint corners added (prototype) it gives `VERIFIED_FALSIFICATION` (`MODE2A_COUNTEREXAMPLE`), with no second blocker. A true universal claim (`<= 0.56`) stays inconclusive, which is correct.
- **[Live]** Report: `C_A in [0.00150056, 1.18675]` and `C_B in [...]` appear under "Parameters used in the sealed model" although the user set only initial values (R6).

### Test 5: narrow-island optical filter

- **[Live]** `PARAM_SWEEP`, `EXISTS`; `tau`, `delta` swept; `A_env = e_euler*tau*exp(-tau)`, `T_det`, `eta`. 1 draw, 0 repairs.
- **[Live]** 8/8, `epsilon_total = 8.72e-15`, `rho_conv = 0`. Witness `tau = 1.000000002`, `delta = 0.7999999982`, margin `[0.079999999999997, 0.080000000000004]`.
- **Ground truth:** `max eta = 1.0`; the feasible set is about 1.2% of the box; the midpoint gives 0.196.
- **[Replay]** `e_euler` razor edge: `>= 0.999999` verifies; `>= 1.0` stays inconclusive (correct: `e` is enclosed, not exact).
- **[Replay]** The **false** claims `>= 1.000001`, `>= 1.001` and `>= 1.2` are all `INCONCLUSIVE` (`MODEL_ENVIRONMENT_NOT_CERTIFIED_FEASIBLE`), with or without `e` (E5).

### Test 6: projectile range boundary

- **[Live]** Stage 2 input size and **[Replay]** `classify_target` agree that the boundary form was used (`FIXED_POINT_BOUNDARY`). 3 draws (one of 3,102 output tokens), then `nl_repair_1` (94 output tokens), then `NEEDS_CLARIFICATION`. Nothing was sealed or solved.
- **[Live]** The message says "no functional or threshold over the angle domain is specified". The prompt states `R >= 30.0 m`, so this is wrong. The heading `Violated Boundary:` is empty.
- **[Live]** `vault list` does not contain the run; `vault verify` on the printed run id reports `VAULT_MANIFEST_MISSING`. Why the draws failed cannot be recovered.
- **[Replay]** A natural boundary form compiles cleanly. So the live failure was in the draws' shape, not in the problem itself.
- **[Replay]** The same clarification outcome is reproduced by a draw that fails with `E_GAMED_CLAIM_DEMOTION` followed by a repair that returns no edits and a clarification sentence (N1).
- **Ground truth:** `R(0.10) = 8.101`, `R(0.785) = 40.775`, `R(1.45) = 9.755`; crossings at 0.413387 and 1.157410.
- **[Replay]** `[0.10, 1.45]` gives `INCONCLUSIVE` (`OPPOSING_CERTIFIED_WITNESSES_REQUIRED`), with no false "no transition" message. The single-crossing controls `[0.10, 0.78]` and `[0.78, 1.45]` give `VERIFIED_BOUNDARY_DISCOVERY` at the correct angles.
- **[Replay]** `[0.10, 3.80]` (three crossings) gives `VERIFIED_BOUNDARY_DISCOVERY` at 3.55498 (B1).

## 3. Forensic root-cause findings

### `research/` boundary certifier

**B1 (P0-SOUNDNESS): a boundary is certified without proving it is the only one.**

- **[Code]** `research/falsification.py:594-606` evaluates the two ends, requires opposite certified signs, then bisects. Nothing examines the rest of the box. Opposite end signs prove an **odd** number of crossings, not one.
- **[Replay]** `R >= 30` on `theta ∈ [0.10, 3.80]`: certified 3.55498, unreported 0.41339 and 1.15741. Gate table 8 true, 0 false.
- **[Replay]** `G = (x-1.0)(x-1.7)(x-3.0) >= 0` on `[0.5, 3.5]`: certified 3.0, unreported 1.0 and 1.7. 8/8.
- **[Replay]** The report says "**Critical boundary located**" and gives no hint of other crossings.
- **Sibling class:** every non-monotone requirement with an odd number of sign changes (trigonometric, polynomial, resonance, fold families).

### `research/` and `_native/` engine

**E1 (P1-ENGINE): one dimension checker is built without the exponent scale.**

- **[Code]** `research/default_verification.py:696-699` builds `PyHolographicHin` with unscaled SI vectors and no `dim_scale`. The other callers (`default_verification.py:959-969`, `meaningfulness.py:2669-2680`, `stochastic_equilibrium.py:137`, `:1134`) use `hin_quantities` scaling, added in the sweep-7 E1 fix.
- **[Code]** `_native/src/holographic_hin.rs:829-835` then rejects the half-integer exponent of `sqrt(e/m)`.
- **[Replay]** Passing the scaled quantities and `dim_scale` removes this error and exposes E2.
- **Sibling class:** any expression with an intermediate fractional SI exponent, even when the final unit is integral, such as `sqrt(e/m)`. `sqrt(k*T/m)` is unaffected because its exponents halve evenly.

**E2 (P1-ENGINE): the divisor guard uses an absolute magnitude of 1e-12.**

- **[Code]** `research/meaningfulness.py:2580-2582` refuses any divisor enclosure lying within ±1e-12, including an exact non-zero constant.
- **[Replay]** Refused: `x/m_e` (9.1e-31), `x/k_B` (1.4e-23), `x/e` (1.6e-19), `sqrt(2e/m_e)`. Accepted: `x/eps0` (8.9e-12), `x/2e-12`, `x/(m_e*1e30)`.
- **[Replay]** A model with nothing but `v = sqrt(2U/m)` and `m = 9.1e-31` fails the same way (`NATIVE_HEALING_DOMAIN_MISMATCH`).
- **[Code]** The native kernel divides plainly (`_native/src/kernel_compiler.rs:159`). Which clamp the 1e-12 mirrors was not established; `_native/src/csel_egraph.rs:37` mentions a separate legacy healer with clamped inverses. Audit that before widening.
- **Sibling class:** most SI-constant denominators (`h`, `k_B`, `e`, `m_e`, `m_p`, `u`).

**C1 (P1-COMPILER): a quantity renamed away from a reserved name loses its prompt range.**

- **[Code]** `nl/core_schema.py:60-68` reserves `d, d2, ddx, ddy, ddz, lap` as operators and renames a user's `d` to `d_q`; `:183-186` renames `e` to `e_q`.
- **[Code]** `ir/lower.py:854-857` matches prompt intervals by spelling (`research/claim_ledger.py:144-155`), so `d` never matches `d_q`. `ir/lower.py:850` likewise does not lock `e_q` to the prompt's `e`.
- **[Replay]** Identical model, only the name changes:

| Model | Named `d` | Named otherwise |
|---|---|---|
| `E = V/gap`, claim true | `INCONCLUSIVE` (`NATIVE_HEALING_DOMAIN_MISMATCH`) | `g_p`: `VERIFIED_DISCOVERY` |
| `E = V/gap`, claim false | same | `g_p`: `VERIFIED_FALSIFICATION` |
| `A = L*width`, claim false | `INCONCLUSIVE` (`CLAIM_DOMAIN_NOT_COVERED`) | `w`: `VERIFIED_FALSIFICATION` |

- A mistranscribed constant is still caught: a core declaring `e = 1.0e-19` is refused with `E_NUMERIC_LITERAL_LOST` **[Replay]**. So the missing lock was not shown to be a soundness hole.
- **Sibling class:** `d` is a very common name (gap, diameter, depth, distance).

**E4 (P1-ENGINE): trajectory counterexample search never moves two parameters at once.**

- **[Code]** `research/default_verification.py:1106-1117` builds candidates as `{p: value}`, one parameter at a time. `seek_violation` (`:1118`, `research/positive.py:190-193`) applies only to static sweeps. The run then ends at `:1233`.
- **Sibling class:** any multi-parameter ODE claim whose violation needs a joint move.

**E5 (P1-ENGINE): false existence claims with transcendental definitions cannot be refuted.**

- **[Code]** `research/falsification.py:523` asks `_model_feasibility` over the **whole box**. The interval shortcut needs a single point (`:315-336`), so it falls to Z3, which does not decide `exp`.
- **[Replay]** A polynomial control (`tau*(2-tau)`, `>= 1.2`) is falsified normally. With a midpoint probe (prototype), `>= 1.000001`, `>= 1.001` and `>= 1.2` give `VERIFIED_FALSIFICATION` (`MODE2B_EXHAUSTIVE_ENCLOSURE`) and `>= 1.0` stays inconclusive (`BUDGET_EXHAUSTED`).

### `nl/` front end and planning archive

**N1 (P1-COMPILER): a repair model can turn an answerable prompt into a clarification.**

- **[Code]** `nl/frontend_core.py:236-237`: `if rep.clarification or (... codes <= _CLARIFIABLE)`. The allow-list guards only the draft's own `clarification_needed`. A repair-supplied sentence bypasses it (`nl/repair2.py:731-734`), although the comment at `frontend_core.py:43` states the opposite intent.
- **[Replay]** Codes `E_GAMED_CLAIM_DEMOTION`, `E_UNGROUNDED_CLAIM` plus an empty repair script give `NEEDS_CLARIFICATION` (`REPAIR_DECLINED`).

**N2 (P2-UX/REPORT): clarifications and refusals are not archived.**

- **[Code]** `research/pipeline.py:715-742` returns without `write_planning_record`; only the exception path (`:761`) writes one. The sweep-7 V1 fix covered only that path.
- **[Replay]** No vault file is written; the compile attempts exist only in memory.
- **[Code]** `research/pipeline.py:729` prints `**Violated Boundary:**` even when empty.

### Report and UI

| ID | Flaw | Evidence and cause |
|---|---|---|
| R1 | Fixed-point metrics show residuals as state values (`x_1 = -0.0486` mol/m³) | **[Live]** **[Code]** `ir/lower.py:640-649` writes each balance back into its state; the report prints it with the state's unit |
| R2 | Obligation slots `claim_1_1..claim_1_8`, `claim_1` listed as metrics (sweep-7 R6 not fully closed) | **[Live]** **[Code]** `research/reporter.py:505-511` filters only `state_N`; `obligation_slot_keys` is applied only to telemetry (`:584`, `:671`) |
| R3 | "Governing equations & verified constraints" lists no equation, in all five archived reports | **[Live]** **[Code]** `research/reporter.py:612-621` prints contract invariants only |
| R4 | Internal aliases `d_q`, `e_q` shown to the user, and a stated range sealed as assumed | **[Live]** consequence of C1 |
| R5 | Headline is only the box bounds; "unique" and "stable" appear only in the quoted claim (sweep-7 R5, partly closed) | **[Live]** |
| R6 | State ranges and `t = 0` presented as parameters / metrics | **[Live]** test 4 |
| R7 | `energy_drift`, `max_abs_change` shown for static and fixed-point models | **[Live]** **[Code]** `research/pipeline.py:258-280` |
| R8 | Static models get a `stage1/rk4_ode/...` purity row | **[Live]** **[Code]** `research/pipeline.py:320`, `:1144` |
| R9 | Titles and rationale contain raw `^` and `_` (`C_B(t) <= 0.45 mol/m^3`) | **[Live]** **[Code]** `research/reporter.py:529`, `:604` |
| R10 | "Domain coverage: 1 of `V1` in ..." reads as "one of" | **[Live]** **[Code]** `research/report.py:278` |
| R11 | Activity line says "0 VERIFIED" on verified runs 3 and 5, "1 VERIFIED" on inconclusive runs 1 and 4 | **[Live]** **[Code]** `research/pipeline.py:1049-1052` counts nominal-point status |
| R12 | `matched_target_id` is `null` in every archived compile report although the log names a target | **[Live]** |
| R13 | Test 6 on `[0.10, 1.45]` would report `SIGNIFICANCE_UNCERTIFIED`, which hides that both ends are on the same side | **[Replay]** |

No `1e+300`, NaN, or broken LaTeX was found in the metric tables or claim lines.

### Intentional fail-closed behaviour (not bugs)

- Test 4 family: a **true** universal ODE claim ends `TEMPORAL_UNIVERSAL_DOMAIN_UNVERIFIED`. Sampling cannot prove it.
- Test 5: `>= 1.0` with built-in `e` stays inconclusive.
- Test 6: two crossings on `[0.10, 1.45]` stay inconclusive.
- Test 6 family: a boundary question modelled as `forall` is refused (`E_GAMED_CLAIM_DEMOTION`).
- Test 1 family: a wrong transcribed constant is refused (`E_NUMERIC_LITERAL_LOST`).

## 4. Proposed universal fixes (design blueprint, not implemented)

### B1: prove every crossing lies inside the bracket **[Proposed]** (risk: Medium)

- **File:** `research/falsification.py`, `certify_phase_boundary`.
- **Design:** after bisection, prove by interval branch-and-bound (`_native_refute`) that the margin keeps the left end's sign on `[domain_lo, bracket_lo]` and the right end's sign on `[bracket_hi, domain_hi]`, each beyond `epsilon_total`, with other coordinates pinned. If either proof does not close, fail closed with a new reason such as `BOUNDARY_UNIQUENESS_UNPROVEN`.
- **[Replay]** A stand-alone probe on the margin expression closed both sides with 1 box each for both single-crossing controls, and failed to close (2,048 boxes) for the three-crossing case. It is not wired into the certifier.
- **Invariants:** unsupported interval operations must not fall back to the current behaviour. A tangent root outside the bracket must block certification.
- **Do not change:** the opposite-sign requirement, or the fail-closed result for even crossing counts.
- **Offline tests:** `[0.10, 3.80]` and the cubic must not be `VERIFIED_BOUNDARY_DISCOVERY`; `[0.10, 0.78]`, `[0.78, 1.45]` and the existing fold fixtures must still verify; a double-root case must stay inconclusive.

### E1: scale the kernel-binding dimension check **[Proposed]** (risk: Low)

- **File:** `research/default_verification.py:696-699`.
- **Design:** build the arena from `hin_quantities` with its `dim_scale`, refusing when it returns `None`. Better: one constructor helper used by all five sites.
- **Invariant:** wrong-unit equations are still rejected.
- **Tests:** `sqrt(e/m)` passes; a wrong exponent (`sqrt(e)/m`) is rejected.

### E2: judge constant divisors by sign, not size **[Proposed]** (risk: Medium)

- **File:** `research/meaningfulness.py:2582`.
- **Design:** accept a divisor that is an exact non-zero point built only from sealed constants. Keep the current rule for swept divisors until the healer's clamp is audited.
- **Keep fail-closed:** any enclosure containing zero; swept denominators near zero; the 1e300 magnitude guard.
- **Tests:** `x/m_e`, `x/k_B`, `x/h` accepted; `x/(V-V)` and `1/d` with `d ∈ [0, 1]` refused.

### C1: carry the alias map to the binder **[Proposed]** (risk: Low to Medium)

- **Files:** `nl/core_schema.py`, `nl/assemble.py`, `ir/lower.py:850-857`, `research/reporter.py`.
- **Design:** record `alias -> original` when renaming, and resolve prompt intervals, locked constants and display names through it. No hard-coded name pairs.
- **Invariants:** bind only when the original name is not itself a declared quantity; a range still comes only from the prompt; a range the prompt does not state stays "assumed".
- **Tests:** the three rows in the C1 table; a real derivative `d(x)/dt` next to a quantity named `d`.

### Test 1 release condition

E1, E2 and C1 must ship together. **[Replay]** prototype with all three: the true claim verifies and both false controls are falsified.

### E4: add joint candidates for trajectory claims **[Proposed]** (risk: Low)

- **File:** `research/default_verification.py:1106-1119`.
- **Design:** add corners of the swept box (bounded, for example 2–4 parameters) and a small bounded interior search. Candidates only propose; fidelity, environment and margin checks stay as they are.
- **Do not change:** `TEMPORAL_UNIVERSAL_DOMAIN_UNVERIFIED` for claims with no certified counterexample.
- **Tests:** `<= 0.45` falsified; `<= 0.56` inconclusive; midpoint control `<= 0.15` still falsified.

### E5: certify feasibility at one point before asking Z3 **[Proposed]** (risk: Low)

- **File:** `research/falsification.py:523`.
- **Design:** build `_algebraic_witness_box` at a few points and accept `_pointwise_model_certified`; otherwise fall back to the current query.
- **Invariant:** environmental assumptions are still checked by interval truth at that point; non-algebraic models are unaffected.
- **Tests:** the four razor-edge thresholds above, and a model whose assumptions exclude the midpoint.

### N1, N2: clarification hygiene **[Proposed]** (risk: Low)

- **Files:** `nl/frontend_core.py:236-237` (and check the legacy path, `nl/frontend.py:550-570`), `research/pipeline.py:715-742`, `llm/response_capture.py` or the CLI scope.
- **Design:** apply the `_CLARIFIABLE` condition to repair-supplied clarifications too; otherwise end `INCONCLUSIVE` with the compile diagnostics. Write a planning record (with redacted draws) for every refusal and clarification. Omit an empty boundary line.
- **Keep:** clarification for genuinely missing user input.
- **Tests:** the replay in N1 ends `INCONCLUSIVE`; an underdetermined prompt still asks; `vault verify` says "manifest ok; not admissible".

### Report fixes **[Proposed]** (risk: Low)

| ID | Change | Test |
|---|---|---|
| R1 | For residual-balance models, label the values as residuals or omit the nominal table; do not change kernel digests | no negative "concentration" in test 3 |
| R2 | Apply `obligation_slot_keys` to the variable-map metrics | no `claim_*` row |
| R3 | Print the sealed equations in section 2 | each equation appears once |
| R5, R13 | Name the question property in the headline; surface the boundary reason without saying "no transition" | snapshot tests |
| R6-R11 | List only real parameters; drop drift and RK4 labels for static models; escape titles; "coverage 100%"; reword the VERIFIED count | snapshot tests |

## 5. Recommended next-patch scope

1. **B1** (P0): false boundary certificates.
2. **C1** (P1): pure naming bug, broad reach, blocks falsification too.
3. **E1 + E2** (P1): with C1 they unlock test 1 and most SI-constant physics. E2 needs the healer audit first.
4. **E5** and **E4** (P1): small changes that restore falsification.
5. **N1 + N2** (P1/P2): correct status and an auditable record.
6. **R1, R2, R3** (P2): visible report defects.
7. **R4-R13**: polish.

Run every regression offline before any further live verification. The prompts, thresholds and intervals above are enough to rebuild the replay cases; the temporary harness was not kept.

## 6. Resolution addendum (2026-12-16)

The sections above describe `6b99d36` and are unchanged. All listed items are closed in commit `2920a7c`, with offline regressions in `tests/test_sweep8_fixes.py`.

| ID | Resolution |
|---|---|
| B1 | A boundary is certified only if interval branch-and-bound proves each side keeps its sign outside the bracket, separated beyond `epsilon_total`. Otherwise `BOUNDARY_UNIQUENESS_UNPROVEN`. |
| E1 | All HIN arena sites build through one helper that applies the dimension scale and refuses when there is none. |
| E2 | A non-zero divisor made only of sealed constants is accepted at any magnitude. Zero-containing, swept and state divisors, and the 1e300 guard, are unchanged. |
| C1 | Reserved-name renames are recorded as `alias -> original`; stated ranges, locked values and report names resolve through it. |
| E4 | Trajectory counterexample search also proposes joint corners and interior points of the swept box. |
| E5 | Model feasibility tries deterministic concrete points before the solver. |
| N1 | Every clarification path uses the same allow-list of diagnostics. |
| N2 | Refusals and clarifications write a planning manifest (not admissible as evidence); no empty boundary line. |
| R1-R13 | Report and telemetry fixes as listed; kernel code and digests unchanged. R7 and R13 change what is shown or named first, not the verdicts. |

**E2 healer audit.** `_native/src/csel_egraph.rs:37` is a comment, and `verification_rules()` holds no clamped-inverse rule. The 1e-12 clamp lives in `_native/src/holographic_hin.rs` (`safe_div`), reached by legacy healer rule checks and by the Jacobian spectrum used to pick a pilot step size. The interval branch-and-bound, the kernel compiler and the emitted kernels divide without clamping.

**Found during live verification.** A boundary draft that names its threshold as a constant (`R >= R_threshold`, `R_threshold = 30`) was refused as `CLAIM_UNCOVERED`, because the coverage check looked only for the literal number. This also reproduces on `6b99d36`. The check now substitutes the constants the claim itself names.

**Closed after the commit above.** A boundary draft written as a margin (`S = R - 30`, require `S >= 0`) was refused by the compile gates as ungrounded. It is now restated as `R >= 30` before the gates run, only when the claim's quote states 30 and compares nothing with 0. The same applies to a single-condition sweep claim (`M = E - 6000`, `M <= 0`). Offline replays only; no live run.

**Closed afterwards (wrong verdict, predates this sweep).** The comparator direction check read only the first comparator of a claim joined by `and`, so a draft `E <= 6000 and E >= 6000` for the question `E <= 6000` ended `VERIFIED_FALSIFICATION` (also on `6b99d36`). Every condition is now checked, each against the comparator the quote puts beside its own threshold. A condition that only repeats a declared range is exempt. Two limits remain: one number used by two quantities in opposite directions allows either, and a quote with no comparator or direction wording is not checked.

**Still open (fails closed).** Raw model drafts are still not archived, which made the threshold item above harder to diagnose.

### Live verification (`deepseek-v4-pro`, one draw per prompt, then one fix cycle)

| # | Prompt | Verdict | Proof mode | Gates | `vault verify` | Tokens |
|---|---|---|---|---|---|---|
| 1 | Child-Langmuir, `J <= 5000` | `VERIFIED_DISCOVERY`, no assumed range | `DUAL_MODE2B_UNIVERSAL_INTERVAL` | 8/8 | ok, `EVIDENCE` | 12,034 |
| 2 | Autocatalytic reactor, `max C_B <= 0.45` | `VERIFIED_FALSIFICATION` | `MODE2A_COUNTEREXAMPLE` | 8/8 | ok, `NEGATIVE_CONSTRAINT_ONLY` | 30,486 |
| 3 | Projectile boundary on `[0.10, 3.80]` | `INCONCLUSIVE_UNVERIFIED` (`BOUNDARY_UNIQUENESS_UNPROVEN`) | none | 7/8 | manifest ok, not admissible | 6,590 (first try 6,008) |
| 4 | Projectile boundary on `[0.10, 0.78]` | `VERIFIED_BOUNDARY_DISCOVERY`, θ = 0.41339 | boundary bracket | 8/8 | ok, `EVIDENCE` | 6,541 (first try 14,119) |

The first tries of prompts 3 and 4 ended `INCONCLUSIVE_UNVERIFIED` on the `CLAIM_UNCOVERED` item above (manifests ok, not admissible). Prompts 1 and 2 ran before that fix, which only adds accepted numbers to one coverage check. Total: 75,778 tokens.

### Offline gates

Run on the code of the commit above:

- `cargo test --release`: 75 passed (no Rust source changed); `maturin develop --release` rebuilt the module.
- `ruff check hypo_verify tests --select F821,PLW1514`: clean.
- `pytest -m "not live" -n 4`: 1804 passed, 1 skipped.
- Import DAG, wiring and capability contract tests are part of that run.
