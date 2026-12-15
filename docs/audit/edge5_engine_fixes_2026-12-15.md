# Edge-case 5: engine fixes (2026-12-15)

Three gaps found by a four-prompt live sweep (the Brusselator `FIXED_POINT_STABILITY` prompt passed and is untouched).

| # | Prompt | Root cause | Fix |
|---|--------|-----------|-----|
| 1 | Isentropic nozzle, `(...)^(-3.5)` | `research/meaningfulness.py::_native_equation_domain_valid` took the interval image of the folded exponent `-(7.0/2.0)`, a non-degenerate interval, and reported `NATIVE_HEALING_DOMAIN_MISMATCH`; `_native/src/adjoint.rs` accepted only a literal or `-literal` exponent. | A constant exponent is an exact rational point in the Python check; `adjoint::const_value` folds any constant exponent expression for `iv_pow_const`, `power_rule` and `reverse_adjoint`. A base interval that reaches `<= 0` still fails closed. |
| 2 | Optical receiver boundary | `nl/fidelity.py::_NOT_ALGEBRAIC` vetoed boundary routing on the bare words "probability"/"noise", so the prompt never reached `FIXED_POINT_BOUNDARY` and the generic path bound two contradictory claims. | Routing vetoes only genuinely stochastic wording; `_partition_cover` lets the single boundary claim cover the exact complementary clause (`X <= c` / `X > c`, same observable and threshold). Dropped conjuncts and altered thresholds still raise `E_GAMED_CLAIM_DEMOTION`. |
| 3 | 2-DOF absorber, `v1(0) = v0` | `nl/lower_sciir.py` evaluated a state's `value_expr` with no parameters in scope (`E_UNDEFINED_SYMBOL`). | A state whose initial value is one bare declared parameter/constant of the same unit carries `SymbolDecl.initial_from`; `VerificationContract.initial_bindings` re-applies it in `_Kernel.run`, the pilot domain and the Rust SciIR solver, so every sweep, GCI, witness and sensitivity probe moves `v1(0)` with `v0`. Undeclared names, other states, expressions and a missing value still fail closed. |

Two further gaps surfaced while verifying prompt 3 and are fixed in the same change:

* `nl/assemble.py::_lift_linear_trajectory_targets`: a peak (or peak magnitude, also through an intermediate `abs(...)` observable) of a constant-coefficient linear combination of ODE states, such as `x2 - x1`, becomes an exact state with its own rate, so the certified trajectory-extremum path applies. Nonlinear, guarded or symbolic-initial-value targets are unchanged.
* `research/default_verification.py::_snap_to_omega`: a witness whose accumulated clock overshoots the horizon by rounding error (here `10.00000000000022`) is snapped to the interval, as the candidate-search path already did. Overshoots beyond `1e-9` of the interval scale are still refused.

Tests: `tests/test_edge5_fixes.py`, `tests/edge5_cases.py`, and the Rust tests in `adjoint.rs`, `sci_ir.rs` and `solvers/ode.rs`.
