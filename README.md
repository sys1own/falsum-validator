# Falsum Validator: Literature-Grounded Falsification of Scientific Hypotheses

A physics and technology hypothesis falsifier and verifier. You state a hypothesis in natural language; the
pipeline decides whether it is a well-posed computational question, retrieves literature, compiles the claim into a
sealed typed model, executes it in an isolated process, and reports a verdict that is derived only from its own
evidence. Nothing is labelled "verified" unless the cryptographic certificate says so.

Falsum (Falsum Validator) is a lean extraction of the research engine of a larger code-generation agent. It keeps the
natural-language compiler, the Rust verification core, the eight-gate epistemic engine, the Research Vault and a small
web console, and drops everything related to building, healing or transpiling software.

## Pipeline

```
 natural-language hypothesis
            |
            v
 +---------------------------+   REFUSED_IMPOSSIBLE / REFUSED_UNSUITABLE / NEEDS_CLARIFICATION
 | 1. FEASIBILITY            |-----------------------------------------------------------> terminal
 |    heuristic + LLM triage |
 +---------------------------+
            | feasible
            v
 +---------------------------+   arXiv, OpenAlex, Crossref, Semantic Scholar, Wikipedia, Wikidata, OEIS, PubChem
 | 2. LITERATURE             |   routed by topic, bounded deadline, query relaxation, offline cache fallback
 +---------------------------+
            |
            v
 +---------------------------+   Stage 1 (research) -> Stage 2 (projection) -> deterministic lowering
 | 3. COMPILE AND SEAL       |   SciIR v2, SI unit algebra, Claim Lock, JCS + BLAKE3 sealing
 +---------------------------+
            |
            v
 +---------------------------+   child process, AST allow-list, OS resource limits, no in-process exec
 | 4. VERIFIED EXECUTION     |   Z3 single-actor SMT, native interval / e-graph / solver checks
 +---------------------------+
            |
            v
 +---------------------------+   eight epistemic gates -> verdict -> report + certificate
 | 5. VERDICT AND REPORT     |   Vault Manifest v2 (tamper-evident), SSE v2.0 event stream
 +---------------------------+
```

A run ends in exactly one terminal state. The pipeline is wrapped in a total finite-state adapter, so every path,
including provider failures and aborts, produces a typed receipt with an absorbing verdict state.

### Verdicts

| Verdict | Meaning |
|---|---|
| `VERIFIED_FALSIFICATION` | The claim was refuted with a checkable proof or a certified counterexample. |
| `VERIFIED_BOUNDARY_DISCOVERY` | A boundary was located and bracketed with a certificate. |
| `VERIFIED_DISCOVERY` | A nontrivial result was established and passed every gate. |
| `COMPUTED_NO_CLAIM` | The model ran, but no claim was tested; this is not evidence. |
| `INCONCLUSIVE_UNVERIFIED` | A gate failed or the run could not complete; the reason code is recorded. |
| `REFUSED_IMPOSSIBLE`, `REFUSED_UNSUITABLE` | The request violates a conservation law, or is not a computational question. |
| `NEEDS_CLARIFICATION` | The request is under-specified; the clarifying questions are returned. |

### The eight gates

| Gate | Checks |
|---|---|
| `lock` | The sealed claim entails the user's stated claim (no silent weakening). |
| `nonvac` | The claim is constraining, with no redundant conjuncts. |
| `pure` | Observables are read-only; preserved versus enforced invariants are accounted separately. |
| `fid` | Dimensional consistency, interval soundness and numerical reliability. |
| `active` | The tested mechanism is coupled to the dynamics (no frozen no-ops). |
| `epistemic` | A formal or numerical argument supports the verdict. |
| `novel` | The result is not a renamed or rescaled duplicate of an earlier run. |
| `nontrivial` | The result is not trivially true of any model of this shape. |

## Supported targets and capability contract

`hypo_verify/ir/capabilities.py` is the single source of truth for what Falsum can lower, execute and certify end to end. The
feasibility gate, Plan Mode, the Stage 1 and Stage 2 prompts, `GET /api/v1/capabilities` and the console's "Supported targets" panel
all render from it, and `tests/test_capability_contract.py` drives one fixture per target through compile, seal, execute and the
eight gates (a false claim must reach its certified verdict; a true claim must never be falsified). A class that lowers but does not
reach a certified verdict is listed as unsupported rather than advertised.

| Target id | Archetype | Quantifier | Functional ops | Certified outcome |
|---|---|---|---|---|
| `PARAM_SWEEP_EXISTENCE` | PARAM_SWEEP | EXISTS | none | VERIFIED_DISCOVERY, VERIFIED_FALSIFICATION |
| `PARAM_SWEEP_UNIVERSAL` | PARAM_SWEEP | FORALL | none | VERIFIED_DISCOVERY, VERIFIED_FALSIFICATION |
| `PARAM_SWEEP_GLOBAL_EXTREMUM` | PARAM_SWEEP | EXISTS | global_max, global_min | VERIFIED_DISCOVERY, VERIFIED_FALSIFICATION |
| `ODE_TRAJECTORY_CLAIM` | ODE_PDE | FORALL | max, min, final, abs_max | VERIFIED_FALSIFICATION |
| `ODE_PARAM_THRESHOLD` | ODE_PDE | FORALL | max, min, final, abs_max | VERIFIED_FALSIFICATION |
| `FIXED_POINT_STABILITY` | FIXED_POINT | EXISTS | none | VERIFIED_DISCOVERY, VERIFIED_FALSIFICATION |
| `FIXED_POINT_BOUNDARY` | PARAM_SWEEP | BOUNDARY | none | VERIFIED_BOUNDARY_DISCOVERY |
| `COMPUTE_ONLY` | ALGEBRAIC_CLOSURE | COMPUTE_ONLY | none | COMPUTED_NO_CLAIM |

Allowed functions (live from the registry): `abs`, `clamp`, `cos`, `cosh`, `erf`, `erfc`, `exp`, `hill_eq`, `kl_term`, `ln`, `log10`, `logistic_sigmoid`, `max`, `michaelis_menten`, `min`, `norm_cdf`, `normal_cdf`, `pow`, `sin`, `sinh`, `sqrt`, `step`, `tan`, `tanh`. Constants: `pi`, `e_euler`.
Every claim target also needs one claim with an explicit comparator, threshold and unit, and units for every quantity.

**What a positive verdict rests on.** `VERIFIED_DISCOVERY` needs a closed proof object and all eight gates:

| Proof mode | Claim | What is certified |
|---|---|---|
| `DUAL_MODE1_UNIVERSAL_UNSAT` | polynomial, for every point | the model and box are satisfiable, and the negated claim is not (Z3 QF_NRA, minimal core, proof digest) |
| `DUAL_MODE2B_UNIVERSAL_INTERVAL` | for every point | outward-rounded branch-and-bound gives a strictly positive margin over the whole box |
| `DUAL_MODE2A_EXISTENCE_WITNESS` | some point | a witness whose outward-rounded margin is strictly positive |
| `FIXED_POINT_KRAWCZYK_HURWITZ` | a stable equilibrium exists | a Krawczyk box holds exactly one root, which satisfies the claim and is stable |

A claim the domain implies without the model, a model that is inconsistent or does not depend on its inputs, a margin that
straddles zero, or a solver `UNKNOWN` ends `INCONCLUSIVE_UNVERIFIED`. So does a true claim of either ODE target: a sampled
trajectory is not a whole-domain proof.

**Advisory target.** `MONTE_CARLO_PROBABILITY_CONTRAST` (MONTE_CARLO; `prob_exceed`, available with the core compiler) compiles and runs a probability over independent seeded draws (a count of identical trials is one `Binomial(n, p)` draw), or the difference of two such probabilities, compared with a threshold. By default it reports exact Clopper-Pearson intervals as labelled advisory statistical evidence and ends `COMPUTED_NO_CLAIM`: without the opt-in below it never produces a `VERIFIED_*` verdict, so it is not in the supported-target table above.

**Statistical certification (opt-in).** With `HYPO_MC_STATISTICAL_CERTIFICATION=1` (default: off; also
`"mc_statistical_certification": true` in the config file) a `MONTE_CARLO_PROBABILITY_CONTRAST` run can end
`VERIFIED_DISCOVERY` or `VERIFIED_FALSIFICATION` with proof mode `MC_CLOPPER_PEARSON`, when the exact Clopper-Pearson interval
(99% confidence, or the confidence the prompt states) lies strictly on one side of the threshold and all eight gates pass. This
is **not a deterministic proof**: it is wrong with probability up to alpha, and every report, certificate and badge says
"Statistical Certification (Finite-Sample Clopper-Pearson)". It is off by default so that a `VERIFIED_*` verdict means a
deterministic proof unless an operator asks otherwise; the claim lock also cannot check that the model assigned the two
estimands the way the prompt meant them.

**Advisory target.** `FIXED_VALUE_CLAIM_CHECK` (ALGEBRAIC_CLOSURE) is a claim about a value fixed by its numeric inputs and explicit formulas, such as a closed-form Gaussian tail probability, a ratio or a sum, with no random draw and no sweep. The fixed inputs of the sealed model are enclosed with outward-rounded interval arithmetic and the claim is reported as `HOLDS`, `REFUTED` or `UNDECIDED` with the enclosure. The verdict stays `INCONCLUSIVE_UNVERIFIED`: a claim the model entails is refused as tautological (the enclosure is in the message), and a false one is never verified or falsified by the gates. A pure computation with no claim remains `COMPUTE_ONLY`.

Stage 2 uses the core compiler by default. `HYPO_NL_STAGE2=legacy` selects the previous compiler; `PARAM_SWEEP_GLOBAL_EXTREMUM` is not available under it (it is withheld from prompts and `/api/v1/capabilities` marks it unavailable).

A request outside these targets is refused up front, naming the class and the nearest supported target:

| Class id | Typical of | Nearest supported target |
|---|---|---|
| `SPATIAL_PDE_FEM` | Navier-Stokes, finite element or finite volume, 2D/3D fields, airfoils, meshes, coupled pressure-velocity systems, grid PDEs (lap/ddx) | `ODE_TRAJECTORY_CLAIM` |
| `DISCRETE_RECURRENCE_MAP` | y[n+1] = f(y[n]), logistic map, difference equations, cellular automata, iterated maps | `ODE_TRAJECTORY_CLAIM` |
| `EXTERNAL_DATASET_REQUIRED` | fit or test against measured data, a CSV or a database, web lookups | none |
| `UNSPECIFIED_EMPIRICAL_MODEL` | 'model the effect of X on Y' with no formulas, black-box or machine-learned relations | none |
| `UNSUPPORTED_SPECIAL_FUNCTIONS` | Bessel, gamma, elliptic, hypergeometric, Lambert W, or any function not in the allowed list | none |
| `UNSUPPORTED_FUNCTIONALS` | period, frequency, settling or rise time, overshoot, FWHM, bandwidth, argmax, integral over time, crossing time, value at a time before the horizon end | `ODE_TRAJECTORY_CLAIM` |
| `STATISTICAL_MONTE_CARLO_CLAIM` | expectation, mean, variance or percentile over random inputs, stochastic simulation of dynamics, a threshold on the value of one random draw | `COMPUTE_ONLY` |
| `INDEXED_SUMS_OR_COMBINATORICS` | product over an index, factorials, a sum with a non-literal bound or over 64 terms, vectors or matrices of unknown length (a sum with integer-literal bounds is unrolled into explicit terms; `comb` and `binom_pmf` with integer arguments are exact; an exact two-array pmf convolution is practical only up to about 11 trials per array, so for more declare `Binomial(n, p)` draws and ask for `P(expression > level)`) | `COMPUTE_ONLY` |
| `EQUILIBRIUM_VALUE_CLAIM` | steady-state value, root of an implicit equation, fixed point of a map compared to a threshold | `FIXED_POINT_BOUNDARY` |
| `NON_QUANTITATIVE_OR_UNFALSIFIABLE` | opinion, literary, historical or ethical questions; claims no number can refute | none |

## Layout

```
hypo_verify/
  _native/        Rust crate (PyO3 0.22): expression parser, SI scope checker, interval and e-graph checks,
                  JCS + BLAKE3 sealing, ODE / Monte Carlo / fixed-point / sweep solvers
  config.py, redact.py, latex_normalizer.py, algorithms/, schemas/
  ir/             SciIR v2 schema, unit algebra, typechecker, lowering, capability manifest (leaf layer)
  llm/            provider clients, retry and error taxonomy, structured calls  (independent leaf)
  nl/             natural-language compiler: stages, normalization, fidelity, repair
  runtime/        isolated kernel runner, Z3 actor, killable workers, OS limits
  verification/   SMT solver bridge
  compiler/       hole verifier
  research/       literature, gates, falsification, uniqueness, vault, pipeline, broadcaster
  server.py       FastAPI app (20 routes plus one alias) and SSE stream
  cli.py          hypo-verify serve | run | vault
  static/         offline single-page console (vendored KaTeX and marked, no CDN, no terminal emulator)
tests/            offline, property, fuzz and trap tests; live tests are opt-in
```

The layers form an acyclic dependency graph that `tests/test_import_dag.py` enforces: `ir` leaves never import
`research`, `nl`, `runtime` or `server`; `llm` never imports `ir`, `nl`, `research` or `server`; `nl` never imports
`research`, `runtime` or `server`; `runtime` never imports `research` or `server`.

## Build

Requirements: Python 3.10 or newer, a stable Rust toolchain, and [maturin](https://www.maturin.rs/). No C++ compiler
is required.

```
python -m venv .venv
.venv/Scripts/activate          # Windows;  source .venv/bin/activate  on Linux and macOS
pip install maturin
maturin develop --release --extras dev
```

Run the Rust unit tests on their own with `cargo test --manifest-path hypo_verify/_native/Cargo.toml --release`.

## Run

```
hypo-verify --workspace ./workspace serve --port 8765        # web console at http://127.0.0.1:8765
hypo-verify --workspace ./workspace run "Does a damped pendulum lose 90% of its energy within 60 s?"
hypo-verify --workspace ./workspace vault list
hypo-verify --workspace ./workspace vault verify <run_id>
```

The pipeline needs an LLM provider for stages 1 and 3. Set `HYPO_API_KEY` together with `HYPO_LLM_PROVIDER`, or a
provider-specific key such as `DEEPSEEK_API_KEY`, or enter a key in the console settings. Without a key the tool
never invents a result: obviously impossible requests are refused by an offline heuristic, and every other request
fails with `no LLM provider is configured` (exit code 3 from the CLI).

`hypo-verify run` exits 0 for a verified verdict, 4 for any other verdict, and 3 when no provider is configured.

### Configuration

| Variable | Purpose |
|---|---|
| `HYPO_API_KEY`, `HYPO_LLM_PROVIDER` | Generic key and provider selection. |
| `HYPO_LLM_TIER_FAST`, `HYPO_LLM_TIER_REASONING` | Model override per tier. |
| `HYPO_NL_MAX_TOKENS_<STAGE>`, `HYPO_NL_STAGE1_THINKING` | Natural-language compiler token budgets and reasoning mode. |
| `HYPO_API_TOKEN` | When set, every mutating route requires `Authorization: Bearer <token>`. |
| `HYPO_ENABLE_BIOMED_CONNECTORS` | Enables Europe PMC, PubMed, bioRxiv and medRxiv (off by default). |
| `HYPO_WORKSPACE_DIR`, `HYPO_OFFLINE` | Workspace directory; disable network literature search. |

Each `HYPO_*` variable also accepts its legacy `INVAR_*` spelling. State lives under `<workspace>/.hypo/`; the Vault
is `<workspace>/.hypo/research_vault/<run_id>/`. Configuration is stored in `~/.hypo-verify/`.

### HTTP interface

| Method | Route |
|---|---|
| GET | `/`, `/static/{path}`, `/api/status`, `/api/v1/capabilities`, `/api/research/literature/health` |
| POST | `/api/config`, `/api/llm/test` |
| POST | `/api/v1/research/plan`, `/plan-prompt`, `/run`, `/action` |
| GET | `/api/v1/research/status`, `/stream` (Server-Sent Events v2.0, resumable with `Last-Event-ID`) |
| GET | `/api/v1/research/vault`, `/vault/search`, `/vault/export-all-zip`, `/vault/{run_id}`, `/vault/{run_id}/export-zip` |
| DELETE | `/api/v1/research/vault/{run_id}` |
| POST | `/api/v1/research/vault/import` (alias `/vault/upload`) |

## Security model

* Candidate kernels are never executed in the server process. They run in a spawned child with a validated AST
  allow-list, a scrubbed environment, and OS limits (a Job Object on Windows, `rlimit` on POSIX).
  `tests/test_import_dag.py` fails if `exec` or `eval` appears anywhere outside the two isolated worker modules.
* Expressions supplied by a model are evaluated with a whitelisted AST evaluator, never `eval` or `sympify` on raw text.
* Z3 runs on a single dedicated thread; all callers submit work to it, which removes lock inversion and cross-thread
  releases.
* Vault runs carry a manifest with per-file BLAKE3 digests; tampering is rejected on load, export and API read.
  Exported zip bundles are scanned for host paths and secrets.
* Wire schema strings (`invar.intent.v1`, `invar.sciir.v2`, `invar.expr.v1`, `invar.ihcg.v1`, `invar.cert.v1`) and the
  BLAKE3 domain tags are kept unchanged from the source project so that existing sealed artifacts stay verifiable.

## Testing

```
python -m pytest -m "not live"                 # offline suite; run with PYTHONUTF8 unset
python -m pytest tests/test_import_dag.py      # layer boundaries
python -m pytest tests/test_z3_ladder_benchmark.py -s
python -m ruff check hypo_verify tests --select F821,PLW1514
```

Live tests call a real provider and are skipped unless a key is present:

```
DEEPSEEK_API_KEY=... python -m pytest -m live tests/test_live_meaningfulness_deepseek.py tests/test_live_research_deepseek.py
```

### Verification summary

Measured on Windows 11, Python 3.12, Rust 1.99, with no provider key configured.

| Check | Result |
|---|---|
| `cargo test` (release) | 47 passed, 0 failed |
| `pytest -m "not live"`, `PYTHONUTF8` unset | 642 passed, 1 skipped (live-network case), 5 deselected (live) in 8 min 37 s |
| `tests/test_import_dag.py` | 14 passed |
| Z3 decidability ladder, 60 problems, 4 archetypes | 0 wrong answers; 5 problems left `UNKNOWN` rather than guessed |
| Live provider tests | skipped (5 tests, no API key set); no live results are claimed |
| `ruff check --select F821,F401,F811,PLW1514` | clean |

Z3 ladder tier breakdown: tier 1 solved 9 of 60, tier 2 solved 8, tier 3 solved 38, tier 4 solved 5.

The suite covers the eight gates with positive and negative controls, five anti-gaming trap tests (vacuous or weakened
claims, frozen no-ops, deductive and numerical falsification, duplicate detection), the NL compiler and fault replay,
SSE exactly-once terminality, vault tamper rejection, process isolation, property-based and fuzz tests of the
compiler and the native proof rules, and a parity test between the child-process math prelude and the reference
implementations.

### Footprint

| Component | Size |
|---|---|
| Python package | 102 files, 46,287 lines |
| Python tests | 67 files, 10,632 lines |
| Rust crate (`hypo_verify/_native`) | 1 crate, 20 files, 12,876 lines |
| Web console | one HTML file (577 lines) plus vendored KaTeX and marked |

## License

MIT. See `LICENSE`.
