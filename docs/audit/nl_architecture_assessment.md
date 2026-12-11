# NL compiler architecture assessment: the `window=[8.0,8.0]` functional failure

Trigger: a live run of a 2-DOF cubic nonlinear energy sink failed with
`E_UNSUPPORTED_FUNCTIONAL@functionals:E_max_ratio (op=max, window=[8.0,8.0])`, then `(repair patch rejected: Unknown field 'window')`,
then `MAX_REPAIRS_REACHED`, filed under `NL_UNSUPPORTED_ARCHETYPE`. It was treated as a probe into the functional IR and the repair
architecture, not as a one-line bug. Line numbers below are at the pre-fix commit `b5e5832`.

## 1. Root causes

| # | Defect | Where (pre-fix) | Class |
|---|---|---|---|
| a | `[8.0,8.0]` is a single-time query, which the model wrote as a degenerate interval. `normalize.py` only cleared a window equal to the *whole* horizon `[h_lo, h_hi]`, so `[8,8]` survived (the default horizon is `[0, 10]` when `horizon_high` is blank). `lower_sciir._functional_window` then demanded `lo < hi` for **every** op, including `final`, which has no interval | `nl/normalize.py:420-439`, `nl/lower_sciir.py:78-93, 274-291` | **systemic**: point and interval reductions were conflated in one `if op == ...` ladder |
| b | The diagnostic printed `window=[8.0,8.0]`, but the wire fields are `window_low` / `window_high` (`nl/contracts.py:131-132`). The repair model obediently patched `window`, and `apply_blueprint_patch` rejected it | diagnostic text `nl/lower_sciir.py:288`; rejection `nl/repair.py:318-319` | **systemic**: diagnostics were free prose, not derived from the schema |
| c | The core-path typed repair could not do the repair at all: `BindFunctional.op` defaulted to `"max"` and was ignored for an existing functional, a window could only be *filled when empty* (never replaced or cleared), and the Tier-0 note named a non-existent field `.window` | `nl/repair2.py:116, 286-299, 384` | **systemic** (both paths failed on this case) |
| d | After a rejected patch the loop `continue`d to the top and **recompiled the unchanged blueprint** (attempt 3), reproducing the same diagnostics and spending the final repair budget on a no-op. The rejection text never listed the valid wire fields | `nl/frontend.py:393-396, 456-458, 519-522` | **systemic** control-flow flaw |
| e | `E_UNSUPPORTED_FUNCTIONAL` (a capability boundary) was used for malformed specs (repairable), and `_classify_unresolved_reason` mapped it to `NL_UNSUPPORTED_ARCHETYPE`, so a typo-class error was reported as "this archetype is unsupported" | `nl/lower_sciir.py:285`, `nl/frontend.py:191-192` | **systemic**: error taxonomy conflation |
| f | The terminal error was clipped at 300 characters (`str(exc)[:300]`), cutting the concrete failure mid-sentence (`attempt 3: ...`); per-diagnostic messages were capped at 240 | `research/pipeline.py:1290, 1298`, `nl/frontend.py:145` | localized |
| g | `period` and any failure of the capability kind still burned two LLM repair calls: the slice opened `functionals:<id>` for every functional diagnostic | `nl/repair.py:146-153` | localized, same root as (e) |

Not a defect: the derived-observable part. `E_max_ratio` reduces the algebraic observable `E_ratio = E / E0`, and lowering already
emits it as a trajectory-reduction observable over a named symbol (P1-1 is closed for windowed `max`/`min`/`abs_max`). It lowers and
seals once (a)-(e) are fixed (`tests/test_multidof_energy_functional.py`).

Which path is active: `HYPO_NL_STAGE2` defaults to **`legacy`** (asserted by `tests/nl/test_frontend_core.py`). `core` + `repair2`
failed on this case too, for reason (c).

## 2. What changed (structural, not a band-aid)

* **`nl/functional_spec.py` is now the single authority on functional specs**: an *observable* (`target`) crossed with a *temporal
  reduction* that is either a **point** (`final`) or an **interval** (`max`/`min`/`peak_abs` over the horizon or `[lo, hi]`, `lo < hi`).
  Normalization and lowering both call it; the op ladder in lowering is gone.
  * `final` over a window ending at the horizon end: the window is redundant and dropped (ledger note and advisory).
  * `max`/`min` over `[t, t]` with `t` = horizon end: that *is* the final value, so the op is rewritten to `final`.
  * A point query at `t0` before the horizon end (`max`/`min`/`final` over `[t0, t0]`) integrates **exactly to `t0`**
    (`horizon_high := t0`, ledger note `functional_point_query_horizon`), but only when every functional in the blueprint is a query at
    that same `t0` or a window ending at or before it. A query that would silently change another functional (for instance one that
    reduces the whole horizon) is **not** trimmed and is reported instead. A point query is never silently stretched over an interval.
* **Taxonomy**: `E_INVALID_FUNCTIONAL_WINDOW` and `E_INVALID_FUNCTIONAL_SPEC` (malformed, repairable) are separate from
  `E_UNSUPPORTED_FUNCTIONAL` (capability: `period`, a point value strictly before the horizon end that cannot be trimmed). Only the
  capability code maps to `NL_UNSUPPORTED_ARCHETYPE`; repairable malformed specs end `NL_FRONTEND_UNRESOLVED`.
* **Schema-grounded diagnostics**: every functional diagnostic names `window_low` / `window_high` and carries structured
  `valid_options` of the form `set functionals:<id>.<field> ...`. The patch allow-list opens exactly `op`, `target`, `window_low`,
  `window_high` (derived from `IntentFunctional.model_fields`) for repairable codes and **nothing** for capability codes (fail fast:
  zero repair calls). The slice context carries the functional's wire values and the horizon. A rejected patch lists the item's real
  wire fields.
* **Repair loop**: a rejected or unusable patch does **not** recompile the unchanged blueprint; the carried-over diagnostics go to the
  next bounded attempt together with the schema-grounded rejection, and when the budget is spent the run halts at once with
  `REPAIR_PATCH_REJECTED: <exact applier error>`.
* **Typed (core) repair**: `BindFunctional.op` is optional (`None` keeps the op), a *malformed* window may be replaced, and `none` clears
  it (so `max -> final` is expressible). A **well-formed** window or op is never changed, and the Claim Lock digest check around every
  transaction is unchanged.
* **Telemetry**: terminal error text is clipped (if ever) at a word boundary at 2000 characters; per-diagnostic messages at 600.
* **Drift guard**: `tests/nl/test_functional_spec.py` fails if any `nl/*.py` string names a functional field that is not a wire field,
  if a slice target references a field outside the item model, or if a diagnostic advertises one.

## 3. Wider architectural signals (not done here, with triggers)

| Signal | Why it is not a patch | Trigger to execute |
|---|---|---|
| Retire `legacy` for `HYPO_NL_STAGE2=core` | `core` has the typed, transactional, monotone repair; `legacy` is raw-JSON patching whose contract drifted (this failure). Both stacks now share `functional_spec`, which closes the functional drift class, but two stacks still double the maintenance surface | Live canary: `core` seals >= 6/7 (currently 4/7, P0-1) over N >= 3 draws per prompt, with no regression on VERDICT-expect prompts |
| `eval_at(t)` as a first-class point reduction (P1-1b) | A point at `t0` is expressed by trimming the horizon, exact only when *every* functional agrees on `t0`. A blueprint that needs `x(8)` **and** the peak over `[0, 10]` fails closed (`E_UNSUPPORTED_FUNCTIONAL`) | The first accepted real prompt that mixes a mid-horizon point with a whole-horizon reduction; implement with a Hermite dense-output readout through `ir/lower.py`, `solvers/ode.rs` and IHCG, with its own certified error bound |
| **P1-1c** (closed) | The nontriviality query inlined `E/E0` over four unbounded states; Z3 QF_NRA could not decide the quartic within 800 ms. Fixed in `research/meaningfulness.py::_certified_witness_or_unknown`: when Z3 is undecided, a deterministic probe searches for a point at which the whole query is certified true by outward-rounded interval evaluation (the search region only chooses where to look). SAT is therefore never wrong; a failed search stays `UNKNOWN`, and `UNSAT` is never inferred from it. Also found on the way: the verification integrator (`research/default_verification.py::_integrator`) emitted algebraic outputs in dictionary order, so a chain `E -> E_ratio -> E_max_ratio` read the previous step's value and failed `ALGEBRAIC_EXECUTABLE_VALUE_MISMATCH`; outputs are now emitted in dependency order | done | `tests/test_nontriviality_witness.py`, `tests/test_multidof_energy_functional.py` |
| **P1-1e** (closed, one part by design) | (1) Pi gate: a canonical-signature Pi group needing a rational power of a sign-indefinite free quantity is now handled by the existing dimensioned fallback (`buckingham_pi.rs`, NF-08(c) widened to "positive free quantity"); that form is strictly finer than the reduced one, so it can split equivalence classes but never merge them. The `v0 = 0.3` run now ends `VERIFIED_FALSIFICATION` (reference `E(8)/E(0) = 0.175 > 0.15`). (2) Null intervention: **not relaxed, deliberately.** A mechanism parameter is a *swept* control with a non-degenerate interval (preflight `DEGENERATE_MECHANISM_DOMAIN`, identifiability audit); inventing one for a fully pinned model would either fail that rule or widen a domain the user pinned, which could falsify a claim on values the user never allowed. A true universal claim over an ODE with every control pinned is not establishable anyway (`TEMPORAL_UNIVERSAL_DOMAIN_UNVERIFIED`), so `v0 = 3.0` correctly stays `INCONCLUSIVE_UNVERIFIED`; the message now says why | done | `tests/test_multidof_energy_functional.py` |
| A prompt percentage restated as a fraction (`at least 85%` against a claim written `<= 0.15 E(0)`) ends `CLAIM_UNCOVERED` because `0.85` is in no obligation | Pre-existing fidelity rule, correct by design (it blocks threshold swapping). The model must also state the `0.85` claim, for example on `1 - E_ratio`; the Stage-2 prompt does not teach that | Add a Stage-2 rule and a typed repair that binds complement claims when it recurs in a live run |
| Capability vs repairable as a typed class | The taxonomy is now right for functionals only; `E_UNSUPPORTED_SYNTAX` and `E_UNSUPPORTED_ARCHETYPE` still rely on naming conventions | When a second emitter shows the same conflation, hoist `CAPABILITY_CODES` / `REPAIRABLE_CODES` out of `functional_spec` into `contracts` |

## 4. Verification

The code paths above are verified offline (see the commit message for gate results). A live check needs a configured provider key
(`DEEPSEEK_API_KEY`); `tests/test_multidof_energy_functional.py` is the zero-token replay stand-in.
