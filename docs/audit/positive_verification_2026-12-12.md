# Positive hypothesis verification (2026-12-12)

`VERIFIED_DISCOVERY` can now come from a closed proof object, not only from significance. The eight gates
(`lock`, `nonvac`, `pure`, `fid`, `active`, `epistemic`, `novel`, `nontrivial`) are unchanged.

## Verified capabilities

| Proof mode | Target | What closes it |
|---|---|---|
| `DUAL_MODE1_UNIVERSAL_UNSAT` | `PARAM_SWEEP_UNIVERSAL` (polynomial) | model and box satisfiable, negated claim unsatisfiable, minimal core, proof digest |
| `DUAL_MODE2B_UNIVERSAL_INTERVAL` | `PARAM_SWEEP_UNIVERSAL` | strictly positive margin over the whole box by outward-rounded branch-and-bound |
| `DUAL_MODE2A_EXISTENCE_WITNESS` | `PARAM_SWEEP_EXISTENCE`, `PARAM_SWEEP_GLOBAL_EXTREMUM` | witness with a strictly positive outward-rounded margin |
| `FIXED_POINT_KRAWCZYK_HURWITZ` | `FIXED_POINT_STABILITY` | Krawczyk box with one root, claim holds on it, certified stability, implicit-function sensitivities |
| `MC_CLOPPER_PEARSON` (opt-in) | `MONTE_CARLO_PROBABILITY_CONTRAST` | exact interval strictly on one side of the threshold; statistical, not a proof; default off |

`FIXED_POINT_STABILITY` can also end `VERIFIED_FALSIFICATION` (`FIXED_POINT_EXHAUSTIVE_ENCLOSURE`): no equilibrium, or none
that is both stable and satisfies the claim.

## Live check

DeepSeek `deepseek-v4-pro`, offline literature, temporary workspaces, `vault verify` on every run.

| Prompt | Verdict | Proof mode | `vault verify` |
|---|---|---|---|
| PV cell: `P <= 0.56 W` for every V | VERIFIED_DISCOVERY | `DUAL_MODE2B_UNIVERSAL_INTERVAL` | certificate ok, EVIDENCE |
| PV cell: some V gives `P >= 0.50 W` | VERIFIED_DISCOVERY | `DUAL_MODE2A_EXISTENCE_WITNESS` | certificate ok, EVIDENCE |
| Replicator-mutator stable equilibrium with `x >= 0.5` | VERIFIED_DISCOVERY | `FIXED_POINT_KRAWCZYK_HURWITZ` | certificate ok, EVIDENCE |
| Series RLC: `I <= 1.5 A` for every frequency (false) | VERIFIED_FALSIFICATION | `MODE2A_COUNTEREXAMPLE` | certificate ok, NEGATIVE_CONSTRAINT_ONLY |

The first pass of the second and fourth prompts ended `INCONCLUSIVE_UNVERIFIED`; both outcomes are explained below, and the
table shows the rerun of each in an empty vault. Twelve LLM calls in total (24660 prompt, 6971 completion tokens).

## Fixed along the way

- **Canonicalizer (Rust).** An even power is now known to be nonnegative, so `sqrt(R^2 + X^2)` with `R > 0` is a proven
  nonzero denominator. Before, any impedance-style claim ended `FORMAL_EVIDENCE_UNVERIFIED`.
- **Interval bridge.** Powers are still unrolled for the native solver; when that leaves a function's domain (`x*x` forgets
  that `x^2 >= 0`), the solver's own `**` is used.
- **Vault.** Run ids follow from the prompt, so a refused rerun used to overwrite the verified record, after which a renamed
  copy was certified as new. An intact verified record is now kept; the rerun still returns its own refusal.
- **Extremum claims.** An unreadable certified bracket now fails the lowering instead of being ignored.

## Behaviour changes to know about

- The pre-seal tautology guard is narrower for static sweeps with stated ranges: a claim that holds only through the model on
  those ranges is no longer refused as tautological, and goes to proof.
- Compiled static sweeps and fixed points can no longer be certified by significance alone; they need one of the proofs above.
- One recorded fixture (`P1_wpt_exists`) changed its expected downstream verdict to `VERIFIED_DISCOVERY`.

## Remaining caveats

- Novelty is relative to the vault and conservative: a second, different true claim about a model that already has a verified
  claim is usually refused (`UNIQUENESS_FAILED:UNCLASSIFIED`). This is what stopped the existence prompt on its first pass.
- ODE targets have no positive proof; a true claim stays `INCONCLUSIVE_UNVERIFIED`.
- A false transcendental existence claim can end inconclusive rather than falsified.
- `FIXED_POINT_STABILITY` needs the core compiler. The enumeration has a box and time budget, and exceeding it is inconclusive.
- Statistical certification cannot check that the model assigned the two estimands the way the prompt meant them.
