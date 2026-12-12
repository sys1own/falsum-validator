# Addendum 2026-12-12: front-end upgrade and `core` promotion

Baseline: `main` @ `ea22875`. Every claim below is labelled **measured**, **read from code**, or **hypothesis**.
Model for all live numbers: `deepseek-v4-pro`, thinking off.

## 1. Root cause of the repair failures (B2)

* **Unknown equation ids.** *read from code*, reproduced offline. The typed-repair slice listed an equation only when a
  diagnostic named it, so claim- and root-level diagnostics produced `"equations": []`. The slice was also cut at a fixed
  character count in the middle of the JSON. Assembly mints ids as `eq_<name>`, which the model was therefore often never
  shown, so it guessed `eq_<lhs>`.
* **"no diagnostics" on repair attempts.** *read from code.* The core attempt log wrote `"diagnostics": []` for every repair
  attempt, and `RepairAttempt` did not store them.

Fixed: the slice always carries a `valid_ids` inventory and is bounded by whole rows; attempts record their diagnostics;
an edit on an unknown id is mapped only when exactly one equation matches (logged), otherwise dropped with the list of
valid ids. The 300-character re-ask truncation is replaced by a digest of the first diagnostic per distinct error.

## 2. Target forms, brief linter, planner block

*read from code.*

* `nl/target_schemas.py`: six wire forms (`sweep`, `ode`, `boundary`, `mc_contrast`, `fixed_value`, `compute`) for the nine
  manifest targets, lifted purely into `invar.intent_core.v2`. A form that cannot hold the question answers `OUTSIDE_FORM`
  and the full contract is used.
* **Which prompts get a form:** a caller-supplied target id or a brief's `Target:` line; otherwise only an unambiguous
  reading of the wording. Stage 1's guess may confirm that reading but never overrides it (see section 4, pass 1).
* `HYPO_NL_TARGET_FORMS=0` turns the forms off.
* `nl/brief_lint.py` runs on planner briefs only: numerals leave retrieval queries, the claim sentence is kept once,
  trial-count directives leave advisory briefs, and an unresolvable conflict triggers at most one planner re-ask.

*measured:* planner capability block 1,529 -> **1,416** tokens (characters / 4; limit 1,560). Form system prompts are about
490-800 tokens against about 2,800 for the full contract.

## 3. Offline gates

*measured* on the final tree:

| Gate | Result |
|---|---|
| `cargo test --release` (native crate, unchanged) | 62 passed |
| `ruff check hypo_verify tests --select F821,PLW1514` | clean |
| `pytest -m "not live" -n 4`, `PYTHONUTF8` empty | 1,168 passed, 1 skipped (1,166 before the follow-up) |
| `tests.audit.draw_replay` | 0 regressions against the baseline |

`tests/audit/draw_replay.py` replays committed draws with no LLM call. **The `authored_*` fixtures are hand-written
regression checks, not yields.** Only the `recorded_*` fixtures estimate a model rate:

| Recording (16-comparator brief) | Single draw | Wilson 95 % |
|---|---|---|
| full `IntentCore`, before the Stage 2 worked example | 3/20 | 0.05-0.36 |
| full `IntentCore`, after it | 4/20 | 0.08-0.42 |
| `invar.form.mc_contrast.v1`, as recorded live | 2/10 | 0.06-0.51 |
| the same 10 draws after two exact lifter identities (in-sample) | 3/10 | 0.11-0.60 |
| the same 10 draws after unquoted `event_quote`s are also dropped (in-sample, see below) | 9/10 | 0.60-0.98 |

**As recorded live, the contrast form showed no measurable gain on this brief.** It did remove the signatures it targeted
(no hand-expanded `binom_pmf`, no `E_CONTRAST_NO_CLAIM`), and left one dominant new one: the model paraphrases the optional
`event_quote`, which grounding rejects (`E_PREDICATE_DRIFT`, 7 of 10 draws).

**Follow-up, same day:** the contrast lifter now drops an `event_quote` that is not in the prompt (by the matcher the
compiler already applies before grounding, `nl/quote_anchor.py`), as if the model had written `""`, and records it on the
draw. `nl/fidelity.py` is unchanged, claim quotes are never dropped, and the prompt's clauses are still checked for
coverage. The same 10 draws then replay at 9/10 (the other fails on an undeclared symbol). **9/10 is in-sample:** all three
lifter changes were designed from these draws, so it shows the signatures are gone, not what a new recording would give.

## 4. Live canaries and promotion

*measured*, one draw per prompt, so indicative only. `vault verify` ran on every completed run.

| Prompt | Pass 1 | Pass 2 (final code) | Pass-2 verdict | Truth |
|---|---|---|---|---|
| A damped oscillator | sealed | sealed | `VERIFIED_FALSIFICATION` | fails |
| D Gaussian tail | sealed | sealed | `INCONCLUSIVE_UNVERIFIED` | holds |
| B heat sink | failed | sealed | `INCONCLUSIVE_UNVERIFIED` | holds |
| P1 wireless power | failed | sealed | `INCONCLUSIVE_UNVERIFIED` | holds |
| P2 thermal fold | clarification | sealed | `VERIFIED_BOUNDARY_DISCOVERY` | boundary |
| T1 ATP driving force | failed | sealed | `COMPUTED_NO_CLAIM` | no claim |
| T4 de Sitter | refused | refused | `REFUSED_UNSUITABLE` | no claim |
| **Sealed** | **2/7** | **6/7** | 0 false verdicts in both passes | |

Pass 1 exposed two defects in the new forms, fixed before pass 2: Stage 1's target guess was trusted outright (wrong on D
and T1, and it missed the global maximum on P1), and the forms had dropped the full prompt's unit rules (B).

**Attribution.** In pass 2 only P2 was answered through a form; A, B, D, P1 and T1 went to the full `IntentCore`. The
pass-2 result is therefore evidence for the `core` compiler, **not** for the forms.

**`core` is now the default** (`HYPO_NL_STAGE2=legacy` restores the previous path): 6/7 sealed (>= 6), 7/7 meeting the
corpus expectation (>= 5; a true claim ending inconclusive counts, as in the earlier pass), 0 false verdicts, T4 fails
closed. Nine mock tests that script legacy-format replies are now pinned to `legacy` (the 5 known replay tests and 4 in
`tests/nl/test_functional_spec.py`).

Pass 2 used 25 LLM calls (104,915 input, 25,321 output tokens), pass 1 used 32 (102,805, 29,782), the draw recording 11.

## 5. Open findings (none fixed here)

| Finding | Evidence | Note |
|---|---|---|
| Falsification of a false **existence** claim is lost when the prompt states the parameter box in words, and for product formulas such as `x*z >= 20`: the run ends `INCONCLUSIVE_UNVERIFIED` (`FINAL_CLAIM_INFEASIBLE`) | *measured*, identical on an untouched export of `ea22875` with a plain `IntentCore` | **Updated:** the stated-box existence case is fixed; the product case under "for all" is not. See `existence_falsification_gap.md` |
| Existence claims of different dimensions, split over one quote, are rejoined with claim unit `"1"`, which lowering rejects (`E_CLAIM_UNIT_MISMATCH`) | *measured* offline, *read from code* (`nl/assemble.py`, `nl/lower_sciir.py`) | The forms avoid it by falling back to the full contract |
| The contrast form's yield after the three lifter changes | *hypothesis*; only in-sample replay so far (9/10) | Needs a fresh recording of N >= 10 draws |
| Forms improve yield on unambiguous direct prompts | *hypothesis*; not supported by the measurements above | Needs N >= 10 draws per target, forms on against off |
