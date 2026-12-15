# Four engine gaps from the edge-case session of 2026-12-15

All four prompts compiled on attempt 1 and none produced a false `VERIFIED_*` verdict. Each failure below is a gap in what
the engine can certify, found by replaying the session's four prompts offline (`tests/edge4_cases.py`).

| # | Prompt | Symptom | Root cause | Fix |
|---|--------|---------|------------|-----|
| 1 | Parallel resistors, `P_load <= 6.5` for all `R_a, R_b` | `phi_active` false (`IDENTIFIABILITY_FAILED`), `phi_novel` false | `default_verification.py` set `coupling_passed = not dead and rank == k`. `R_a` and `R_b` reach every observable through `R_p`, so the joint Jacobian is rank 1 (singular values `[1.448, 0.0]`, both column norms 1.02). `collinear_only` then waived refutation only. | For `PARAM_SWEEP` the gate is per parameter: no dead column and some column alive. Every other archetype keeps full joint rank. A dead column (`0*R_b`, `R_b - R_b`) still fails. |
| 1, 4 | any run after the first verified entry | `phi_novel` false, `UNIQUENESS_FAILED:UNCLASSIFIED` | `check_intra_vault_uniqueness` rejects a new model whose `canonical_claim` equals a prior entry's (model swapping). When every quantity a claim compares collapses onto the Pi repeating set, that string is the constant `1 >= 0` for **every** model, so one verified entry made all later runs "uncoupled substitutions". The rejection also carried no `vault_class`, hence `UNCLASSIFIED`. | The equality test applies only to a claim that still mentions a Pi coordinate. Every failing path now names its class (`UNCOUPLED_MODEL_SUBSTITUTION`, `UNRESOLVED_PRIOR_RELATION`). `EXACT_ALGEBRAIC_DUPLICATE` is untouched. |
| 2 | Bistable toggle switch, "a unique, stable equilibrium" | `INCONCLUSIVE_UNVERIFIED: UNIQUE_EQUILIBRIUM_NOT_PROVEN` | Enumeration (`equilibria._enumerate`) found all three roots, but `certify_fixed_point` only ever asked whether uniqueness was *proven*, never whether it was *refuted*. | With `unique` asked and pinned controls, two pairwise-disjoint Krawczyk boxes (`K(X) in int(X)`, each inside the state box) emit `FIXED_POINT_MULTIPLE_ROOTS` / `VERIFIED_FALSIFICATION`. The certificate re-checks disjointness itself. One root with an unresolved remainder stays `UNIQUE_EQUILIBRIUM_NOT_PROVEN`. |
| 3 | Dielectric slab waveguide, `u tan(u)` on `[0.20, 0.75]` | `FORMAL_EVIDENCE_UNVERIFIED: formal division requires a domain-proven nonzero denominator` | The front end writes `tan(u)` as `sin(u) / cos(u)`. In `buckingham_pi.rs` the dimensional lowering gave a transcendental call no bounds, so `cos(u)` was never provably nonzero (the micro-scale `lambda0` was never the problem). | `sin`/`cos` of a bounded argument now carry the outward-rounded interval enclosure from `adjoint::eval_interval`; the divisor is nonzero exactly when that enclosure excludes 0. `tan` on `[0.20, 2.0]`, `[1.5, 1.6]` or any interval wider than pi still fails closed. |

The `tan` adjoint (`1 + tan^2`) and the interval `tan` were already exact; neither changed.

## Semantics worth knowing

* "Unique" counts every certified equilibrium in the state box, stable or not (the existing `in_box` rule). Two disjoint roots
  therefore refute "a unique stable equilibrium" even when one is a saddle; a reading of "exactly one *stable* equilibrium"
  that tolerates a saddle is not modelled.
* A product `y = x * z` over two live inputs is now verifiable when the claim is true. Before, the rank-1 Jacobian kept every
  true claim over a product `INCONCLUSIVE_UNVERIFIED`.

## Report typography

`research/typography.py` is display-only: `mol/(m^3*s)` becomes `mol/(m³·s)`, `ohm` becomes `Ω`, `not ((P_load <= 6.5))`
becomes `$\neg\, (P_{\text{load}} \le 6.5)$`, and a metric `I_tot` is shown as `$I_{\text{tot}}$` rather than `I tot`. Sealed
IR, certificates and Vault records keep their ASCII forms. The web console parks code spans before extracting `$...$`, and
falls back to escaped text with `<sup>`/`<sub>` and Unicode when KaTeX is unavailable or rejects an expression.
