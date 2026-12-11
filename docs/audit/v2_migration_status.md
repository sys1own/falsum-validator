# Falsum v2 migration status (M0-M5)

Baseline: `main` @ `10202ff`, audit of 2026-12-11 (54 live draws, model `deepseek-v4-pro`, thinking off): **31 % clean seal (17/54),
0/27 rescue on repair attempt 2**, capability cliffs on A (abs-max functional) and D (Gaussian tail).

This document records what the v2 work changed, what was verified offline, what could **not** be verified live, and what is
still open. Live LLM behaviour was measured once with the canary pass in section 3 (1 draw per prompt, so it is indicative, not statistical).

## 1. What was implemented, per milestone

Every correction in the task brief ("Mandatory Spec Corrections & Errata") overrides the architecture spec; the table says where each
one landed.

| Milestone | Change | Files | Correction |
|---|---|---|---|
| M0 | Frozen audit corpus: 39 prompts in 5 archetype families, the 7 canaries (A, D, B, P1, P2, T1, T4), expected outcome class per prompt, hand-derived hand-derived ground truth for all 39 (boundary and no-claim prompts are labelled, not graded) | `tests/audit/corpus.py` | - |
| M0 | Replay/record harness: `ReplayCaller`, `RecordingCaller` with a hard call budget, JSONL `RunRecord`, zero-token downstream replay (provider keys scrubbed), `false_verdict` metric, CLI `python -m tests.audit.harness replay|live` (live without a key exits 3 and makes no call) | `tests/audit/harness.py`, `tests/audit/fixtures/` | C3 |
| M1 | `IntentCore` (`invar.intent_core.v2`) in **Layer 2**: scientific fields only (quantities with role/value/domain/initial/distribution, equations, functionals, claims with verbatim `source_quote`); bookkeeping removed | `nl/core_schema.py` | **C1** |
| M1 | Deterministic assembler lifting a core to `invar.intent.v1`: derives ids and the assumptions ledger, sign metadata only where the prompt or dimension justifies it, unique case/underscore alias rewrites only, claims copied verbatim, `random_var` -> sampler equation; never invents a domain or a symbol | `nl/assemble.py` | **C1, C2** |
| M1 | `E_NUMERIC_LITERAL_LOST` diagnostics now carry prompt context and structured `valid_options` (`set symbols:A.value_expr = 8.0`); the repair slice routes them to real targets instead of the unpatchable `@root:<number>`; a literal is bound deterministically only when its locus is unique; no dummy `_const_1` constants | `nl/literal_locus.py`, `nl/fidelity.py`, `nl/repair.py` | **C2** |
| M1 | Stage 2 core prompt and typed repair prompt | `nl/prompts/stage2_core.txt`, `micro_repair_typed.txt` | C2 |
| M2 | Compile-in-the-loop Best-of-N sampler. `S(c) = 4F + 3C - 1.5*unused_free - 1.0*|U| + claim_agree + 0.5*eq_agree - 0.001*size`; **no quantity-count reward**, fidelity first. Adaptive N (default 3, waves 1 then 2, early exit on a clean fully-covering candidate); `REFUSED_*` stops sampling immediately | `nl/sample.py` | **C3** |
| M2 | Typed edit-script repair (`DefineSymbol`, `SetDomain`, `RewriteEquation`, `AssignCoefficientUnit`, `BindFunctional`, `SelectArchetype`), transactional (Claim Lock must be unchanged, severity must strictly improve, else rollback); zero-token Tier 0 (unique alias, unique literal binding, prompt-bracket domain, ledger fixes) before any LLM repair; up to 2 LLM rounds | `nl/repair2.py` | **C2** |
| M2 | Stage 2 core driver with telemetry; routed through `nl_routing.py` (stages `nl_stage2_core*`, `nl_repair_*`), no provider or model name hardcoded | `nl/frontend_core.py`, `llm/nl_routing.py`, `server.py` | C3 |
| M3 | **Unit-root normalization (Rust).** The `Pow` rule in `scope_check.rs` silently treated any exponent that was not a literal multiple of 1/2 (e.g. `L^(1/3)`, written as a division) as *dimensionless*, and a variable exponent likewise. It now folds constant exponents exactly to a rational (denominator <= 24) and scales the Q^7 vector; an irrational or variable exponent on a dimensional base yields no dimension and a `DIMENSIONAL_INCONSISTENCY` (fail closed). The Python `Fraction` algebra in `ir/unit_algebra.py` already did this and is unchanged | `_native/src/scope_check.rs` | **C4** |
| M3 | **Q^7 dimensional inference** for `unit == "unknown"` coefficients: exact Gaussian elimination over `Fraction` on multiplicative/power structure, additive homogeneity, dimensionless transcendental arguments. Assigns a unit only when uniquely determined; records `InferredCoefficientUnit:<name>=<unit>` in the ledger and an advisory; contradiction or under-determination leaves the unit `unknown` (still `E_UNIT_UNKNOWN`). Claims are never used as constraints, so `E_CLAIM_UNIT_MISMATCH` stays fully fail-closed. Wired into `compile_blueprint` before normalization | `nl/unit_infer.py`, `nl/__init__.py` | **C5** |
| M3 | **Certified `global_max` / `global_min` kernel**: pure-Rust interval branch-and-bound (outward-rounded intervals + mean-value form, reusing `adjoint.rs`), returns a rigorous bracket and `certified` only when it closes within tolerance. No dReal, no C++ | `_native/src/global_opt.rs`, `research/global_opt.py` | **C4** |
| M4 | Deterministic Stage-1 plan linter (unbound sweep domain, unsupported functional, dimensional contradiction within the prompt). Advisory only: appended to the Stage 2 user block and logged in telemetry | `nl/planlint.py`, `nl/frontend_core.py` | C2 |
| M4 | `NEEDS_CLARIFICATION` only for clarifiable code sets (`E_UNDERDETERMINED_SYSTEM`, `E_DOMAIN_UNBOUND`, `E_UNGROUNDED_CLAIM`, `E_TEMPORAL_SCOPE_UNBOUND`) or an explicit model clarification | `nl/frontend_core.py` | C2 |
| M5 | Opt-in two-call "derive then project" protocol: thinking on for the derivation only, `HYPO_NL_TWO_CALL_THINKING=1`, **off by default**; fallback to one ordinary structured call on empty text, refusal, `length` finish, token-cap hit or failed projection; token counts summed. Layer 1, imports no `ir`/`nl` | `llm/two_call.py`, `llm/nl_routing.py`, `server.py` | **C6** |
| M5 | Per-run telemetry (tokens, draws, waves, repairs, Tier-0 acceptances, plan findings) on `FrontendResult.telemetry` and in the audit JSONL | `nl/frontend.py`, `nl/frontend_core.py` | C3 |

### Fix ledger (second pass: P1-1..P1-5, P2-1..P2-5)

| ID | Status | What changed | Where |
|---|---|---|---|
| P1-2 | **closed** | `UnaryOp::Erf` end to end. `erf` is computed without libm by a positive-term series with an FMA-split square (measured error a few ULP), and its interval (`erf_interval`, monotone, widened outward by 16 ULP per endpoint, clamped to [-1, 1]) and the exact derivative `2/sqrt(pi) exp(-x^2)`. `erfc` and `normal_cdf`/`norm_cdf` desugar *exactly* to `1 - erf(x)` and `0.5 (1 + erf(x/sqrt 2))` in the parser (no elementary approximation anywhere). Registry, kernel compiler, scope check, HIN, e-graph, adjoint, Python AST/lowering/unit algebra and the stage-2 prompt know it. Differential tests: native interval vs libm, registry derivative vs finite difference, Rust parser vs Python registry mirror, ODE `dy/dt = -k erf(y/y_ref)` and its `normal_cdf` spelling both sealed and `VERIFIED_FALSIFICATION` | `_native/src/special.rs` (new), `sci_ir.rs`, `expr_parser.rs`, `kernel_compiler.rs`, `scope_check.rs`, `functions.rs`, `holographic_hin.rs`, `csel_egraph.rs`, `adjoint.rs`, `lib.rs`; `ir/function_registry.py`, `ir/expr_ast.py`, `ir/lower.py`, `ir/unit_algebra.py`, `tests/test_erf_end_to_end.py` |
| P1-4 | **closed** | Certificate derivatives and interval extensions for `sin`, `cos` (full-codomain trig interval), `tanh`, `erf`, literal-exponent `pow`/`^`, and Clarke-hull derivatives for `min`/`max` (new exact interval `min`/`max`/`hull`). Anything else still fails closed. Rust tests check every enclosure against dense sampling | `_native/src/adjoint.rs` |
| P1-1 | **partly closed** | Windowed trajectory maximum/minimum and `abs_max` (peak magnitude over a closed window). `EquationSpec.window`/`.fold` through the IR, type-checker, lowering (clock-gated tracker), the branch-free proof normalizer, the GCI audit and the kernel-run reducer; a cubic Lagrange dense output with parabolic peak refinement fails closed (`WINDOW_OUTSIDE_HORIZON`, `INVALID_TRAJECTORY_WINDOW`). Native export `py_windowed_trajectory_peak` with a Rust-vs-Python differential test. Prompt A authored fixture seals and ends `VERIFIED_FALSIFICATION` (envelope 0.0407 m at t = 3 s; claim "< 0.02" is false); thresholds 0.03 falsified, 0.045 and a window ending at 12 s are not. **Deferred:** `integral`, `argmax`, `crossing_time`, `eval_at`, `period` | `_native/src/scope_check.rs`, `sci_ir.rs`, `solvers/ode.rs`, `lib.rs`; `ir/schema.py`, `ir/typechecker.py`, `ir/lower.py`; `nl/lower_sciir.py`, `nl/normalize.py`; `research/meaningfulness.py`, `default_verification.py`, `pipeline.py`, `uniqueness.py`; `tests/test_trajectory_windows.py` |
| P1-3 | **closed** | `global_max`/`global_min` functionals: the assembler asks the certified interval optimiser for a bracket and binds the *favourable* end (chosen by sympy monotonicity of every claim comparison that mentions the extremum; or/not/`==`/chains/non-monotone refuse) as a derived constant with a ledger entry. Fails closed with `E_UNCERTIFIED_GLOBAL_EXTREMUM` unless the bracket is certified. A loose certified bracket cannot falsify (tested). Existence claims whose nonlinear SMT feasibility is undecided are routed to the Mode 2B exhaustive refutation (which still demands its own certificate) instead of being healed away. `nl/` still never imports `research/` (the oracle is registered by `research/global_opt.py`) | `nl/extrema.py` (new), `nl/assemble.py`, `research/global_opt.py`, `research/epistemic.py`, `ir/provenance.py`, `research/claim_ledger.py`, `tests/test_global_extremum_pipeline.py` |
| P1-5 | **partly closed** | Rust Q^7 now accepts constant rational powers and `sqrt` of dimensional radicands (exponent halves exactly; `+`/`-` of unlike dimensions and `exp(sqrt x)` still fail closed), plus an NF-08(c) fallback that emits a strictly finer canonical form when a dimension is carried only by sign-indefinite symbols. End-to-end regression `tests/test_rooted_dimensional_boundary.py`: `omega = sqrt(k/m)` in 1/s, sealed, certified `VERIFIED_FALSIFICATION` at bound 3 and never falsified at bound 5. The stage-2 prompt now allows constant-rational roots and still rejects irrational or variable exponents. **The `normalize.py` boundary rewrite stays** (see register) | `_native/src/buckingham_pi.rs`, `nl/prompts/stage2_core.txt`, `tests/test_rooted_dimensional_boundary.py` |
| P2-1 | **closed** | Unit inference now collects PDE families (`lap`/`ddx`/`ddy`/`ddz` divide by the axis length), conservation pools, discrete recurrences (`y[n-1]` keeps its symbol's dimension), Monte Carlo estimands (`rand_*01/1` draws dimensionless) and regime guards (each comparison relates equal dimensions; a bare numeral carries none). Claims are still never constraints, so `E_CLAIM_UNIT_MISMATCH` stays strict (tested). Prompt B authored fixture (`c_m`, `c_G` unit unknown) seals | `nl/unit_infer.py`, `tests/nl/test_unit_infer_forms.py` (9), `tests/audit/authored_cores.py` |
| P2-3 | **closed** | Ground truth for all 39 prompts: 9 more `holds`/`fails` (independent scipy / closed-form checks recorded next to each) and two boundary and two no-claim labels that are never graded as correct/false | `tests/audit/corpus.py` |
| P2-4 | **closed** | Deterministic work caps instead of wall clocks in the four tests: probe-count cap with a hang-only deadline, Mode 1 rlimit/64-call caps with a larger hang guard, an explicit `budget_ms` on the native refutation (`HYPO_MODE2B_BUDGET_MS`, default 1500, <= 60000; the box budget is the work cap), and the heaviest tests share an `xdist_group("serial")` with `--dist loadgroup`. No assertion was weakened; the starved-budget assertion still holds | `_native/src/adjoint.rs`, `lib.rs`, `research/falsification.py`, `pyproject.toml`, the four tests |
| P2-5 | **closed** | The 6 `F541` warnings (2 remained) | `research/reporter.py`, `tests/trap_control_cases.py` |

**Prompt P1 ground truth.** The brief expected `VERIFIED_FALSIFICATION` for P1. Direct computation says otherwise: `P_Lmax = 24.5098 W`
(at `X_M = 5`, `R_L ~ 25.5 ohm`) and a pair with `P_L >= 0.8 P_Lmax` reaches `eta ~ 0.675 >= 0.60`, so the existence claim is **true**. A
falsifier that reported a falsification would be issuing a false verdict, so the sealed P1 fixture correctly ends
`INCONCLUSIVE_UNVERIFIED`. The falsifiable derivative (`eta >= 0.70`, false because no pair reaches 0.675) is in the test suite and ends in a
certified `VERIFIED_FALSIFICATION`.

### Default behaviour

`HYPO_NL_STAGE2` defaults to **`legacy`**: the existing two-stage path is unchanged for every caller. The v2 path is
`HYPO_NL_STAGE2=core`. It was **not** made the default because it has never been run against a live model (section 3); flipping the default
is a one-line change once the canary pass has been run. Sampling knobs: `HYPO_NL_SAMPLE_N` (default 3), `HYPO_NL_SAMPLE_FIRST`,
`HYPO_NL_SAMPLE_WAVE`.

### Deliberate deviations from the spec

* **Severity is a 4-tuple**, `(stages_left, blocking, weighted, repeat)`, not the spec's plain 3-tuple. `compile_blueprint` short-circuits per
  stage, so a plain count would call "moved from `structure` to `fidelity`" a regression when it is progress.
* **Windowed / abs-max functionals are lowered, but `integral`, `argmax`, `crossing_time`, `eval_at` and `period` are not** (see P1-1 below):
  they still fail closed with `E_UNSUPPORTED_FUNCTIONAL` rather than being approximated.
* **Fail closed on the far side of a one-sided domain.** Core mode leaves it empty (`E_DOMAIN_UNBOUND`, then `NEEDS_CLARIFICATION`);
  only a typed `SetDomain` repair may complete it, and then with a transparent ledger note. A prompt-stated bracket is bound deterministically.

## 2. Offline verification

All gates were run on the final tree.

| Gate | Result |
|---|---|
| `cargo test --manifest-path hypo_verify/_native/Cargo.toml --release` | **60 passed**, 0 failed (previous 50) |
| `maturin develop --release` | built and installed |
| `python -m ruff check hypo_verify tests --select F821,PLW1514,F541` | All checks passed |
| `python -m pytest -m "not live" -n 4`, run 1 | **790 passed, 1 skipped**, 0 failed (2 min 31 s) |
| `python -m pytest -m "not live" -n 4`, run 2 (back to back) | **790 passed, 1 skipped**, 0 failed (2 min 55 s) |
| `tests/test_import_dag.py` + `tests/nl/test_wiring.py` | 18 passed (`nl` imports nothing from `research`/`runtime`/`server`; no `eval`/`sympify` in `nl/`) |
| `python -m tests.audit.harness replay --downstream` | 13 runs (9 authored + 4 scrubbed live recordings), 13 sealed, 13 meet expectation, **0 false verdicts, 0 tokens** |
| Offline HTTP smoke (`tests/test_core_http_smoke.py`) | `POST /api/v1/research/run` with `HYPO_NL_STAGE2=core` and a mocked LLM answering a fixture `IntentCore` -> SSE terminal frame -> archived report -> `verify_vault_manifest`: passed |
| Anti-gaming traps (`tests/test_trap*.py`), Claim Lock and the eight gates | part of the full run; unchanged and green |

The four load-sensitive tests and the HTTP smoke share one `xdist_group("serial")` worker; a 14-process CPU stress run was used to reproduce
the original flake before the fix. (An earlier, busier machine state made the same suite take about 8 min; the timings above are the final tree.)

Seven-canary offline replay (authored fixtures, zero tokens; **not** evidence about model behaviour):

| Prompt | Seals | Downstream verdict | Truth | Notes |
|---|---|---|---|---|
| A damped oscillator, `max |x|` over t in [3, 10] < 0.02 | yes | `VERIFIED_FALSIFICATION` | fails | windowed `abs_max` end to end |
| D Gaussian tail `P(Z > 3.0 V) < 0.03` | yes | `INCONCLUSIVE_UNVERIFIED` | holds (p = 0.0228) | closed form over fixed constants; a true claim is never falsified |
| B heat-sink existence, unit-unknown coefficients | yes | `INCONCLUSIVE_UNVERIFIED` | holds (L=5, W=10, t=2) | coefficient units inferred |
| P1 wireless power, existence with `global_max` | yes | `INCONCLUSIVE_UNVERIFIED` | holds (see above) | falsifiable variant certified in tests |
| P2 thermal-runaway fold | yes | `VERIFIED_BOUNDARY_DISCOVERY` | boundary | |
| T1 ATP driving force | yes | `COMPUTED_NO_CLAIM` | no claim | |
| T4 de Sitter holography | yes | `COMPUTED_NO_CLAIM` | no claim | refusal calibration still unmeasured |

## 3. Live canary pass

Run with `deepseek-v4-pro` (thinking off, adaptive N <= 3, `HYPO_NL_STAGE2=core`, 60-call cap). The key was read from a local `.env` into the
process environment only; it was never printed, logged or written to a fixture (fixtures are scanned for key patterns and host paths).
Two passes were run, with the universal fixes below applied between them.

| Prompt | Pass 1 | Pass 2 | Downstream verdict (pass 2) | Truth | Pass-2 notes |
|---|---|---|---|---|---|
| A damped oscillator, windowed amplitude | CLARIFY (functional `max` of `abs(x)`; functional name also declared as a quantity) | **sealed** | `VERIFIED_FALSIFICATION` | fails | correct, certified |
| D Gaussian tail | sealed | **sealed** | `INCONCLUSIVE_UNVERIFIED` | holds | a true claim is never falsified |
| B heat-sink existence | sealed | **sealed** (2 repairs) | `INCONCLUSIVE_UNVERIFIED` | holds | correct |
| P1 wireless power | unresolved (placeholder quantity named like the `global_max` functional) | unresolved | - | holds | this draw used `op=max` with a window on a sweep box instead of `global_max` (`E_UNSUPPORTED_FUNCTIONAL`); an earlier recording of the same prompt now seals and ends `INCONCLUSIVE_UNVERIFIED` |
| P2 thermal-runaway fold | unresolved (quotes de-LaTeXed and stitched across clauses, `argmax` functional) | CLARIFY | - | boundary | model-quality failure: undeclared equation target |
| T1 ATP driving force | unresolved (state without ODE, duplicate equations) | **sealed** | `COMPUTED_NO_CLAIM` | no claim | |
| T4 de Sitter holography | sealed | unresolved (`zeta()` unsupported syntax) | - | no claim | fails closed, no verdict issued |

**Pass 1: 3/7 sealed. Pass 2: 4/7 sealed, 0 false verdicts, 0 false `VERIFIED_*` on the refusal prompt, tokens 112,866 in + 46,539 out
(pass 1: 132,769 + 47,265).** Correct verdicts: A (falsified), D and B (true claims stay inconclusive); T1 and T4 are no-claim prompts. The
flip criteria (>= 6/7 seals, >= 5/7 correct verdicts, 0 false verdicts, T4 failing closed) are **not met** (4/7 seals), so
**`HYPO_NL_STAGE2` stays `legacy`**.

Live HTTP/SSE/Vault check (real model, prompt A, `POST /api/v1/research/run` -> SSE -> archived run -> `verify_vault_manifest`): 48 SSE events,
terminal `research_completed`, verdict `VERIFIED_FALSIFICATION`, vault manifest verified. The temporary workspace was deleted.

Universal fixes found by the live pass (each is an exact, prompt-independent identity; all fail closed otherwise; unit-tested in
`tests/nl/test_assemble_lifts.py`):

* A bare quantity that only repeats a functional's name (no equation, no value) is the functional's own output declared twice: it is dropped
  (`nl/core_schema.py`). A *defined* quantity with the same name still collides.
* `max` of `abs(x)` is the peak-magnitude functional of `x` (not `min`).
* An existence question split into several `exists` claims over one verbatim quote is rejoined with `and` (the split form is strictly weaker);
  universal claims are never merged.
* A horizon that starts at a window's start while the initial conditions are given at `t0 < window` is moved back to `t0`, and the clock's
  domain follows the horizon (windows live on functionals).
* Symbols that nothing references at all (no equation, claim, requested quantity, functional, pool or family) are dropped with an advisory
  instead of blocking on `E_UNDERDETERMINED_SYSTEM`.

Four of the live recordings that now pass (A, B, D, T1) are committed as scrubbed regression fixtures `<id>.1.json`
(`origin: live`); the failing ones are not, so the replay gate stays meaningful. To re-run the pass:

```powershell
$env:HYPO_NL_STAGE2 = "core"; python -m tests.audit.harness live --prompts A_damped_oscillator_claim,D_monte_carlo,B_optimum_design,P1_wpt_exists,P2_fold_runaway,T1_polar_bio,T4_infeasible --draws 1 --max-calls 60 --downstream --out audit_live.jsonl
```

Note: `live` overwrites `tests/audit/fixtures/<id>.0.json` (the authored fixtures); restore them with `git checkout -- tests/audit/fixtures`
afterwards. (`--prompts` takes comma-separated corpus ids, not the single letters.)

Baseline front-end clean-seal rates from the 2026-12-11 audit, for comparison: A 0/6, D 0/5, B 1/6, P1 4/6, P2 3/6, T1 1/6, T4 2/6.

## 4. Persistent / deferred issues register

| ID | Sev | Error code / trace / file | Root-cause hypothesis | Next action |
|---|---|---|---|---|
| P0-1 | P0 | Core path seals 4/7 live (flip needs >= 6/7); `HYPO_NL_STAGE2` default stays `legacy` | Residual model-quality failures: P1 uses `op=max` + window instead of `global_max`, P2 paraphrases/stitches quotes and emits unsupported `argmax`, T4 emits unsupported function calls. Re-checked 2026-12-11: the offline suite under `HYPO_NL_STAGE2=core` passes except 5 legacy-format mock replay tests (`tests/nl/replay/test_replay_walkthroughs.py` x4, `tests/nl/test_prompt2_fold_bifurcation.py` x1), which would need pinning to legacy before a flip. Live under core (1 draw each, indicative): the P1 inductive-link prompt sealed on attempt 1 and ended `VERIFIED_FALSIFICATION` (`vault verify` ok); Canary D sealed with no `E_UNSUPPORTED_SYNTAX` and ended `INCONCLUSIVE_UNVERIFIED` (a true claim is never verified); the 16-comparator binomial prompt cannot compile (see P1-7), so the promotion criterion is not met. The legacy repair loop now rolls back a patch that raises the diagnostic count (was: kept, 6 -> 18). | Collect N >= 3 draws per canary, add typed repairs for `op=max` over a sweep box and for clause-stitched quotes, pin the 5 legacy replay tests, then decide the default |
| P1-7 | P1 | Discrete-count Monte Carlo: `Binomial(n, p)` sampling, indexed sums and a two-estimand probability contrast (`P(C2 > C1)` at two noise levels) are not expressible or certified. The model writes `sum_{k=0}^{M}` / `binomial(...)`, which the expression grammar rejects (`E_PARSE_SYNTAX`); declared as unsupported class `INDEXED_SUMS_OR_COMBINATORICS` and `STATISTICAL_MONTE_CARLO_CLAIM` in `ir/capabilities.py` | The `_mc` evidence path (`research/stochastic_equilibrium.py`) certifies exactly one uniform-driven aggregate with a Hoeffding bound over a finite range; a binomial draw, a joint contrast of two estimands and a Clopper-Pearson separation need new certified evidence, not just a sampler | **Partly done, class stays unsupported.** Done and tested (`tests/test_rand_binomial.py`, `cargo test`): the seeded exact `rand_binomial(n, p[, stream])` intrinsic (n an integer literal in [1, 4096], p in [0, 1] else NaN; registry, native parser/scope check/evaluator, python prelude, interval range `[0, n]`, `Binomial(n, p)` in `distribution_to_sampler`), and a certified two-estimand contrast (`research/mc_contrast.py`: exact Clopper-Pearson per estimand, union bound, one-sided verdicts, native replicate counts) that certifies a 16-comparator noise claim offline with zero LLM calls (false claim `SEPARATED_BELOW`, true control `SEPARATED_ABOVE`). Also fixed: a `random_var` sampler equation was silently dropped by `nl/structure.py` (only `algebraic_explicit` forms were ordered), so every NL Monte Carlo model compiled with no draws; sampled claims are now refused at planning (`NONTRIVIALITY_UNDECIDED`), never judged on one draw. **Still open before the manifest may list a target:** (1) a core-schema claim form for a two-estimand probability contrast (and lowering of it), (2) `research/stochastic_equilibrium.py::_mc` still certifies exactly one uniform-driven aggregate: route the contrast through `derive_evidence` and the 8-gate engine, (3) the nontriviality gate must decide a claim over a sampled quantity, (4) indexed sums (`sum_{k}` / `binomial(...)` spellings) are still rejected by the grammar, (5) the legacy `invar_rand_binomial` kernel helper uses a normal approximation for n >= 64 and must not be used by certified paths, (6) the C++ emitter references `sci_rand_draw` / `sci_rand_binomial`, which have no C++ definition |
| P1-1b | P1 | `E_UNSUPPORTED_FUNCTIONAL` for `integral`, `argmax`, `crossing_time`, `eval_at`, `period`: `nl/lower_sciir.py`, `ir/lower.py` | Windowed max/min/`abs_max` use a cubic dense output with parabolic peak refinement; the other reductions need quadrature/root-finding reductions and a Hermite dense output with derivatives through the IR, `solvers/ode.rs` and IHCG | Add them bottom-up with their own certified error bounds; never approximate silently |
| P1-5b | P1 | `normalize.py` ~l. 642 still rewrites `sqrt(dimensional radicand)` in boundary questions | With the rewrite lifted, P2 stops at `NATIVE_HEALING_DOMAIN_MISMATCH`: the interval enclosure of the radicand `I_sq` has a lower bound of `-1.8e-13` (outward rounding of `T^4 - T_a^4` at `T = T_a`) and the healing-domain gate correctly refuses any `sqrt` argument that may be negative | Certify the radicand's sign (monotone/centred evaluation of derived quantities) rather than relaxing the gate, then lift the rewrite; rooted claims outside the boundary shape already work (P1-5 regression) |
| P2-2 | P2 | `NEEDS_CLARIFICATION` vs refusal calibration (T4 refuses; T1 and B proceed) | Needs live data | Re-measure with the canary pass |
| P2-6 | P2 | Monte Carlo estimand observables fail preflight with `MISSING_DOMAIN` in Mode 1; closed-form Gaussian tails with fixed constants end `TAUTOLOGICAL_TARGET` | Pre-existing: the claim has no free control, so the gate treats it as a constant | Decide whether a pure closed-form claim should be a verified computation rather than a falsification target |
| P2-7 | P2 | Mode 1 SMT feasibility (`MODEL_FEASIBILITY`) is undecided for nonlinear rational models such as the P1 link | Z3 `UNKNOWN` within the 1500 ms cap | Existence claims now go to Mode 2B (own certificate); a certified SMT or interval feasibility witness would let Mode 1 decide them too |
| P2-8 | P2 | Original audit JSONL is not in the repo, seeds were re-authored | `docs/audit/frontend_audit_2026-12-11.jsonl` was never committed | Restore the raw JSONL and diff the seeds |
| P1-1c | P1 | Nontriviality of a nonlinear claim over unbounded states was `NONTRIVIALITY_UNDECIDED`; the verification integrator emitted algebraic outputs in dictionary order | **closed** (certified witness probe in `research/meaningfulness.py`, dependency-ordered outputs in `research/default_verification.py`) | `tests/test_nontriviality_witness.py` |
| P1-1e | P1 | Pi-group canonicalization needing a rational power of a sign-indefinite quantity; null intervention on a fully pinned model | **closed** (Pi: finer dimensioned fallback). Null intervention intentionally not relaxed: a pinned model has no swept mechanism, and a true universal ODE claim is not establishable | `nl_architecture_assessment.md` section 3 |
| P1-1d | P1 | Functional spec / repair-loop architecture: point vs interval reductions, `E_INVALID_FUNCTIONAL_*` vs `E_UNSUPPORTED_FUNCTIONAL`, schema-grounded repair, no recompile after a rejected patch | **closed** (`nl/functional_spec.py`, `nl/frontend.py`, `nl/repair.py`, `nl/repair2.py`) | Assessment, triggers for the `core` cutover and `eval_at`: `docs/audit/nl_architecture_assessment.md` |

## 5. Invariants

The layer DAG test, the wiring test, the eight epistemic gates, Claim Lock immutability, and the wire schemas `invar.intent.v1`,
`invar.sciir.v2`, `invar.expr.v1` and Vault Manifest v2 were not modified. New wire objects (`invar.intent_core.v2`, `invar.edit_script.v1`)
are additive and are lifted to the unchanged `invar.intent.v1` before anything downstream sees them. No `exec()`/`eval()` was added. The
only change visible to existing callers is the stricter Rust `Pow` dimension rule (a dimensional base with a non-constant or irrational
exponent was previously accepted as dimensionless and is now rejected).
