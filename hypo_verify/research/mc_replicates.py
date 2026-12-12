"""Replicate runner for probability-contrast claims (`research`, layer 3): ONE engine, exact intervals, spent-alpha schedule.

Input: a sealed MONTE_CARLO SciIR (Rust JSON) that carries one structural 0/1 observable per probability estimand, plus the
parsed `ContrastPlan` (`nl/contrast.py`). Output: one `ClaimCertificate` per claim with a verdict that is only ever
``SUPPORTED`` / ``REFUTED`` / ``UNDECIDED`` and a provenance record.

Soundness, in the order a reviewer should check it:

* **One engine per certificate.** Every replicate comes from the native seeded evaluator (`py_solve_sciir_mc`). The Python-kernel
  draws of `ir/lower.py` use a different key schedule and are never mixed in (hazard 3 of the P1-7 design note).
* **Exact per-estimand intervals.** Clopper-Pearson on an indicator count (`mc_contrast.clopper_pearson`), only for observables
  that are 0/1 by construction (`mc_contrast.indicator_counts_from_native`). A NaN draw or a non-indicator fails closed.
* **Union bound across the two estimands**, so coverage holds whatever their dependence (common random numbers only tighten it).
* **Alpha is spent across looks.** The schedule examines the same model at increasing replicate counts and stops at the first
  decided look; each look uses ``alpha / K`` (Bonferroni over the K scheduled looks), so peeking cannot inflate the error rate.
* **Conservative at the boundary.** The intervals are widened outward by a tiny fixed slack before any comparison with the exact
  rational threshold, so a float rounding can only turn a verdict into ``UNDECIDED``, never the reverse.
* **One-sided by construction.** A claim is ``REFUTED`` only when the whole interval lies on the wrong side of the threshold, and
  ``SUPPORTED`` only when it lies wholly on the right side; otherwise ``UNDECIDED``. This module never produces a gate verdict.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from fractions import Fraction
from typing import Literal, Sequence

from hypo_verify.nl.contrast import ContrastPlan, ContrastSpec, indicator_symbol
from hypo_verify.research.mc_contrast import ContrastError, ProbabilityEstimate, clopper_pearson, indicator_counts_from_native

ClaimVerdict = Literal["SUPPORTED", "REFUTED", "UNDECIDED"]

DEFAULT_SCHEDULE: tuple[int, ...] = (1024, 4096, 16384)
MAX_REPLICATES = 1 << 20
#: Outward widening applied to every interval before it is compared with the (exact rational) threshold.
BOUNDARY_SLACK = 1e-12


@dataclass(frozen=True)
class ReplicateProvenance:
    engine: str
    base_seed: int
    replicates: int  # replicates of the deciding (or last) look
    looks: int  # looks used
    scheduled_looks: int
    alpha: float  # family-wise error level requested
    alpha_per_look: float
    model_digest: str  # sha256 of the sealed SciIR JSON with the final replicate count and seed


@dataclass(frozen=True)
class ClaimCertificate:
    spec: ContrastSpec
    verdict: ClaimVerdict
    lo: float  # interval for the claimed quantity (difference of probabilities, or a single probability)
    hi: float
    estimates: dict[str, ProbabilityEstimate]
    provenance: ReplicateProvenance

    @property
    def refutes_claim(self) -> bool:
        return self.verdict == "REFUTED"


def _decide(spec: ContrastSpec, lo: float, hi: float) -> ClaimVerdict:
    """Compare the (outward-widened) interval of the claimed quantity with the exact threshold; strictness is respected."""
    delta = spec.delta
    lo_q, hi_q = Fraction(lo) - Fraction(BOUNDARY_SLACK), Fraction(hi) + Fraction(BOUNDARY_SLACK)
    if spec.sense == "ge":
        supported = lo_q > delta if spec.strict else lo_q >= delta
        refuted = hi_q <= delta if spec.strict else hi_q < delta
    else:
        supported = hi_q < delta if spec.strict else hi_q <= delta
        refuted = lo_q >= delta if spec.strict else lo_q > delta
    if supported and refuted:  # impossible for a non-empty interval; refuse rather than pick one
        raise ContrastError("CLAIM_VERDICT_INCONSISTENT")
    return "SUPPORTED" if supported else "REFUTED" if refuted else "UNDECIDED"


def _interval(spec: ContrastSpec, est: dict[str, ProbabilityEstimate]) -> tuple[float, float]:
    pos = est[spec.positive]
    if spec.negative is None:
        return pos.lo, pos.hi
    neg = est[spec.negative]
    return pos.lo - neg.hi, pos.hi - neg.lo


def _digest(ir: dict) -> str:
    return hashlib.sha256(json.dumps(ir, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def run_contrast_claims(
    sci_ir_json: str,
    plan: ContrastPlan,
    *,
    alpha: float = 0.05,
    schedule: Sequence[int] = DEFAULT_SCHEDULE,
    base_seed: int = 0,
) -> list[ClaimCertificate]:
    """Certify every claim of ``plan`` against one sealed MONTE_CARLO SciIR. See the module docstring for the guarantees."""
    if not 0.0 < alpha < 1.0:
        raise ContrastError("CONTRAST_ALPHA_INVALID")
    looks = [int(n) for n in schedule]
    if not looks or any(n < 1 or n > MAX_REPLICATES for n in looks) or looks != sorted(set(looks)):
        raise ContrastError("REPLICATE_SCHEDULE_INVALID")
    if not isinstance(base_seed, int) or isinstance(base_seed, bool) or not 0 <= base_seed < 2**53:
        raise ContrastError("REPLICATE_SEED_INVALID")
    if not plan.contrasts:
        raise ContrastError("E_CONTRAST_NO_CLAIM")
    base = json.loads(sci_ir_json)
    if str(base.get("archetype", "")).upper() not in {"MONTE_CARLO", "MONTECARLO"}:
        raise ContrastError("REPLICATE_MODEL_NOT_MONTE_CARLO")
    symbols = {e.name: indicator_symbol(e.name) for e in plan.estimands}
    alpha_look = alpha / len(looks)
    pending = list(plan.contrasts)
    done: dict[str, ClaimCertificate] = {}
    for index, n in enumerate(looks, start=1):
        ir = json.loads(sci_ir_json)
        ir["config"].update(replicates=n, base_seed=base_seed)
        text = json.dumps(ir)
        count, successes = indicator_counts_from_native(text, [symbols[e.name] for e in plan.estimands])
        provenance = ReplicateProvenance("native-sciir-mc", base_seed, count, index, len(looks), alpha, alpha_look, _digest(ir))
        still: list[ContrastSpec] = []
        for spec in pending:
            names = [spec.positive] + ([spec.negative] if spec.negative else [])
            level = alpha_look / len(names)  # union bound over the estimands this claim uses
            est = {nm: clopper_pearson(successes[symbols[nm]], count, level) for nm in names}
            lo, hi = _interval(spec, est)
            verdict = _decide(spec, lo, hi)
            if verdict != "UNDECIDED" or index == len(looks):
                done[spec.claim_name] = ClaimCertificate(spec, verdict, lo, hi, est, provenance)
            else:
                still.append(spec)
        pending = still
        if not pending:
            break
    return [done[c.claim_name] for c in plan.contrasts]
