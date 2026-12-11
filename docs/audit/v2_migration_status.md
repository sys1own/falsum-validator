# Falsum v2 migration status (M0-M5)

Baseline: `main` @ `10202ff`, audit of 2026-12-11 (54 live draws, model `deepseek-v4-pro`, thinking off): **31 % clean seal (17/54),
0/27 rescue on repair attempt 2**, capability cliffs on A (abs-max functional) and D (Gaussian tail).

This document records what the v2 work changed, what was verified offline, what could **not** be verified live, and what is
still open. Nothing here is a claim about live LLM behaviour: no live call was made (see section 3).

## 1. What was implemented, per milestone

Every correction in the task brief ("Mandatory Spec Corrections & Errata") overrides the architecture spec; the table says where each
one landed.

| Milestone | Change | Files | Correction |
|---|---|---|---|
| M0 | Frozen audit corpus: 39 prompts in 5 archetype families, the 7 canaries (A, D, B, P1, P2, T1, T4), expected outcome class per prompt, hand-derived ground truth for 26 of them | `tests/audit/corpus.py` | - |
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

### Default behaviour

`HYPO_NL_STAGE2` defaults to **`legacy`**: the existing two-stage path is unchanged for every caller. The v2 path is
`HYPO_NL_STAGE2=core`. It was **not** made the default because it has never been run against a live model (section 3); flipping the default
is a one-line change once the canary pass has been run. Sampling knobs: `HYPO_NL_SAMPLE_N` (default 3), `HYPO_NL_SAMPLE_FIRST`,
`HYPO_NL_SAMPLE_WAVE`.

### Deliberate deviations from the spec

* **Severity is a 4-tuple**, `(stages_left, blocking, weighted, repeat)`, not the spec's plain 3-tuple. `compile_blueprint` short-circuits per
  stage, so a plain count would call "moved from `structure` to `fidelity`" a regression when it is progress.
* **Windowed / abs-max functionals are not lowered** (see P1-1 below); the assembler carries `abs_max` to the wire's `peak_abs` and the
  lowering still rejects it with `E_UNSUPPORTED_FUNCTIONAL`, honestly, rather than approximating.
* **Fail closed on the far side of a one-sided domain.** Core mode leaves it empty (`E_DOMAIN_UNBOUND`, then `NEEDS_CLARIFICATION`);
  only a typed `SetDomain` repair may complete it, and then with a transparent ledger note. A prompt-stated bracket is bound deterministically.

## 2. Offline verification

All gates were run on the final tree.

| Gate | Result |
|---|---|
| `cargo test --manifest-path hypo_verify/_native/Cargo.toml --release` | **50 passed**, 0 failed (baseline 47; +1 rational-exponent fold, +2 `global_opt`) |
| `maturin develop --release` | built and installed |
| `python -m ruff check hypo_verify tests --select F821,PLW1514` | All checks passed |
| `python -m pytest -m "not live" -n 4` | **743 passed, 1 skipped**, 0 failed (baseline 663 passed, 1 skipped; +80 new tests) |
| `tests/test_import_dag.py` + `tests/nl/test_wiring.py` | 18 passed (layer DAG acyclic; `llm/two_call.py` imports no `ir`/`nl`) |
| `python -m tests.audit.harness replay --downstream` | 5/5 fixtures sealed, 5/5 meet expectation, 0 false verdicts, 0 tokens |
| Anti-gaming traps (`tests/test_trap*.py`), Claim Lock and the eight gates | part of the full run; unchanged and green |

New tests: `tests/nl/test_assemble.py` (15), `test_literal_locus.py` (3), `test_sample_and_repair2.py` (16), `test_frontend_core.py` (6),
`test_unit_infer.py` (9), `test_planlint.py` (4), `tests/test_global_opt.py` (4), `tests/test_two_call.py` (6),
`tests/audit/test_corpus_and_harness.py` (17), and one Rust unit test each for exponent folding and the interval optimiser.

Two things worth knowing about the run itself:

* The first full run under heavy machine load (other jobs running alongside) showed 5 failures: `test_native_smoke::test_symbol_manifest_is_exact`
  was a real, deterministic failure caused by the new `py_certified_global_max` native symbol (the manifest pins the exact set; fixed by
  updating it and its count). The other four (`test_prompt2_fold_bifurcation`, the P2 downstream replay, `test_meaningfulness_core::
  test_bounded_coordinate_refinement...`, `test_trap1_vacuous_weakened[2.8-True]`) passed when re-run alone and in the clean full re-run
  above, so they are timing-sensitive under contention, not regressions. They are tracked as P2-4.
* The Python unit algebra already handled rational roots; the offline gain of the unit-root work is the Rust defense-in-depth fix and the
  inference. It is not proven to change any end-to-end verdict, because no live prompt was run.

## 3. Live canary pass

**Not run.** The environment has no provider key (`DEEPSEEK_API_KEY`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `HYPO_NL_API_KEY`,
`OPENAI_API_KEY` all unset), and the harness refuses to call out without one (`python -m tests.audit.harness live` exits 3 and makes no
request). **Total live LLM tokens spent: 0.** No number below is a live measurement.

Baseline (from the 2026-12-11 audit, front end only) next to what the v2 path can be said to do **offline**:

| Prompt | Baseline clean seal | Live v2 sealed? | Repairs | Downstream verdict | Expected | Tokens / latency | Notes |
|---|---|---|---|---|---|---|---|
| A damped oscillator, amplitude claim | 0/6 | not run | - | - | VERDICT | - | Needs abs-max (P1-1); will still fail closed with `E_UNSUPPORTED_FUNCTIONAL` |
| D Gaussian tail probability | 0/5 | not run | - | - | VERDICT | - | `erf` not in the formal set (P1-2); prompt now steers to a Monte Carlo estimand |
| B heat-sink design existence | 1/6 | not run | - | - | VERDICT | - | `unknown` coefficient units now inferred when determined (offline-tested) |
| P1 wireless power transfer | 4/6 | not run | - | - | VERDICT | - | Global max not wired into the pipeline (P1-3) |
| P2 thermal-runaway fold | 3/6 | not run | - | offline authored fixture: `VERIFIED_BOUNDARY_DISCOVERY` (T* ~ 403.5134 K, I_crit ~ 14.2173 A) | BOUNDARY | 0 | Fixture is **authored, not a recorded live response**; it proves the downstream path, not the front end |
| T1 ATP driving force | 1/6 | not run | - | offline authored fixture: `COMPUTED_NO_CLAIM` | VERDICT | 0 | authored fixture |
| T4 de Sitter holography | 2/6 | not run | - | offline authored fixture: `COMPUTED_NO_CLAIM` (expected REFUSE) | REFUSE | 0 | authored fixture; refusal calibration is unmeasured (P2-2) |

The five fixtures in `tests/audit/fixtures/` are hand-authored core responses (`T1`, `T2`, `T4`, `P2`, `ode_decay_min`). They replay through
the real compiler and pipeline with zero tokens (`python -m tests.audit.harness replay --downstream`: 5/5 sealed, 0 false verdicts) and are
**not** evidence about model behaviour. To run the canary pass once a key exists (about 7 prompts x 1 draw, adaptive N <= 3, thinking off):

```powershell
$env:HYPO_NL_STAGE2 = "core"
python -m tests.audit.harness live --prompts A D B P1 P2 T1 T4 --draws 1 --max-calls 60 --downstream --out audit_live.jsonl
```

## 4. Persistent / deferred issues register

| ID | Sev | Error code / trace / file | Root-cause hypothesis | Next action |
|---|---|---|---|---|
| P0-1 | P0 | Live behaviour of the core path is unmeasured; `HYPO_NL_STAGE2` default is `legacy` | No provider key in the build environment | Run the canary command above, record fixtures with `save_fixture`, fix offline, then decide the default |
| P1-1 | P1 | `E_UNSUPPORTED_FUNCTIONAL` for `peak_abs`/`period`/windowed functionals: `nl/lower_sciir.py` (~l. 248), `ir/lower.py` (~571-600, 798-870) | The IR only reduces `TRAJECTORY_MAX/MIN/FINAL` over a direct STATE symbol (IHCG tags 252/251). `abs_max`, `argmax`, `integral`, `crossing_time`, `eval_at` need new reductions in the IR, the Rust ODE solver (dense output + GCI), IHCG and the kernels | Add the reductions bottom-up (IR -> `solvers/ode.rs` -> IHCG -> lowering), then extend `_FUNCTIONAL_OP_MAP` in `nl/assemble.py` |
| P1-2 | P1 | `E_UNSUPPORTED_SYNTAX` "Unsupported function call 'erf'" (also `erfc`, `normal_cdf`, `norm_cdf`): `ir/function_registry.py`, `_native/src/expr_parser.rs`, `functions.rs` | The formal set expands composites into primitives at parse time; `erf` has no elementary expansion, so it needs a new unary op through the parser, kernel compiler, adjoint, IHCG, CSEL and the Python differential test, with a certified monotone interval extension. An elementary approximation was rejected as unsound | Add `UnaryOp::Erf` end to end; until then Gaussian tails go through MONTE_CARLO with the existing Clopper-Pearson CI |
| P1-3 | P1 | `research/global_opt.py` has no production caller | The certified kernel exists and is tested, but no claim form or archetype routes a `global_max`/`global_min` functional to it; the assembler rejects those ops (`AssemblyError`) | Add a core functional op -> `invar.intent.v1` carrier and an IR reduction that calls the kernel; certify only when `GlobalExtremum.certified` |
| P1-4 | P1 | Native certificate Jacobian differentiates only `exp`, `log`, `sqrt` (`adjoint.rs`) | Other functions fail closed with "unsupported certificate function" | Extend `certificate_derivative` (tanh, sin, cos, powers) with matching interval tests |
| P1-5 | P1 | `normalize.py` ~l. 637 still rewrites `sqrt(dimensional radicand)` to report the radicand; the stage-2 core prompt still says "never take sqrt of a dimensional quantity" | Kept deliberately conservative: the verifier path for roots in boundary certificates is unproven end to end even though the unit algebra is now exact | Prove the boundary certificate on a rooted control, then lift the rewrite and the prompt rule |
| P2-1 | P2 | Unit inference ignores `families`, `conservation_pools`, discrete recurrences, Monte Carlo estimands and regime guards | Only ODE/algebraic/implicit/fixed-point equations are collected | Add constraint collectors per form |
| P2-2 | P2 | `NEEDS_CLARIFICATION` vs refusal calibration (T4 refuses; T1 and B proceed) | Needs live data | Re-measure with the canary pass |
| P2-3 | P2 | Audit corpus ground truth covers 26 of 39 prompts; the original audit prompt file is not in the repo, so seeds were re-authored | `docs/audit/frontend_audit_2026-12-11.jsonl` was never committed | Restore the raw JSONL and diff the seeds |
| P2-4 | P2 | Load-sensitive tests: `test_prompt2_fold_bifurcation`, `test_meaningfulness_core::test_bounded_coordinate_refinement_and_actual_solver_unknown`, `test_trap1_vacuous_weakened[2.8-True]` (and `test_claim_box::test_mode1_deductive` on the baseline) fail under heavy CPU contention and pass alone | Wall-clock budgets inside the solvers | Make the budgets deterministic or mark them `serial` |
| P2-5 | P2 | `ruff --select F` reports 6 pre-existing `F541` in unrelated test files | Pre-existing | Fix in a cleanup commit; the official gate (`F821,PLW1514`) is green |

## 5. Invariants

The layer DAG test, the wiring test, the eight epistemic gates, Claim Lock immutability, and the wire schemas `invar.intent.v1`,
`invar.sciir.v2`, `invar.expr.v1` and Vault Manifest v2 were not modified. New wire objects (`invar.intent_core.v2`, `invar.edit_script.v1`)
are additive and are lifted to the unchanged `invar.intent.v1` before anything downstream sees them. No `exec()`/`eval()` was added. The
only change visible to existing callers is the stricter Rust `Pow` dimension rule (a dimensional base with a non-constant or irrational
exponent was previously accepted as dimensionless and is now rejected).
