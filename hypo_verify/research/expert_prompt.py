"""Plan Mode: feasibility + an editable expert research prompt from one LLM call.

The brief is natural language for the user to review and edit before Direct-Mode planning; it never
carries raw blueprint JSON or code.
"""

from __future__ import annotations

import re
from typing import Any, Awaitable, Callable, Dict, Optional

from ..llm.telemetry import llm_call_context
from .feasibility import (
    _assessment_from_llm,
    _extract_json,
    _heuristic_verdict,
    format_advisory_hint,
    is_computational_dynamical_benchmark,
    override_refusal_for_computational_benchmark,
)

_THINK_BLOCK = re.compile(r"<think>.*?</think>", re.S | re.I)
_WHOLE_FENCE_RE = re.compile(r"^```[a-zA-Z]*\s*\n?(.*?)\n?```\s*$", re.S)

EXPERT_PROMPT_PLANNER_PROMPT = """You are the Expert Research Prompt Planner of a mathematically verified
computational research engine. Turn the user's request into an EXPERT RESEARCH PROMPT that a verifying
pipeline will execute verbatim, and classify feasibility in the same pass.

## Feasibility gate
Choose EXACTLY ONE verdict:
- OPTIMAL_DIRECT: a fully specified computable model.
- REFORMULATED_SURROGATE: a real-world problem that becomes computable through a rigorous 0D/1D reduced-order model.
- REFUSED_IMPOSSIBLE: violates conservation laws or physical upper bounds (COP above the Carnot bound, perpetual motion).
- REFUSED_UNSUITABLE: no falsifiable mathematical model exists (literary analysis, opinion).
Never refuse a quantitative physics or engineering request merely because it needs a surrogate: reformulate it.

## Output: strict JSON only
{{"feasibility": {{"verdict": ..., "rationale": ..., "violated_boundary": ..., "reformulation": ...}},
"expert_prompt": "..."}}
For a refusal set expert_prompt to "". Otherwise expert_prompt is an editable Markdown brief (at most about
900 words) with EXACTLY these sections:
1. **Objective & Quantitative Targets**: the exact quantities to compute, with units and thresholds.
2. **Governing Physics Formulation**: equations, state variables, parameters with SI units, boundary and initial conditions.
3. **Literature Retrieval Directives**: the empirical constants and benchmark values to look up, as short keyword queries.
4. **Verification Protocol**: quantifier (exists / for-all), horizon, tolerances, and what would falsify the claim.
Copy every numerical parameter of the request verbatim; mark each unknown constant as an assumption, never invent
a measured value. The brief must not contain raw JSON blueprints or code. No fences, no <think> blocks.

## User request
{question}
"""


def _is_refusal(assessment: Any) -> bool:
    verdict = getattr(assessment, "verdict", "")
    return str(getattr(verdict, "value", verdict)).upper().startswith("REFUSED")


def _fill(template: str, **values: Any) -> str:
    out = template.replace("{{", "\x00").replace("}}", "\x01")
    for key, val in values.items():
        out = out.replace("{" + key + "}", str(val))
    return out.replace("\x00", "{").replace("\x01", "}")


def clean_prompt_text(raw: Any) -> str:
    """Think-block-stripped, fence-unwrapped text for the Markdown fallback path."""
    text = _THINK_BLOCK.sub("", str(raw or "")).strip()
    whole = _WHOLE_FENCE_RE.match(text)
    return whole.group(1).strip() if whole else text


_FAILURE_TEXT_RE = re.compile(
    r"^\s*(?:request failed:|expert prompt synthesis failed|research plan synthesis failed|"
    r"run (?:inconclusive_unverified|failed)\b|invalid timeout:)", re.IGNORECASE)


def looks_like_failure_text(text: object) -> bool:
    """True for text that is an error message rather than a hypothesis or an expert prompt.

    A planning failure must never be able to flow back into the editable prompt field or be submitted as a run.
    """
    return bool(_FAILURE_TEXT_RE.match(str(text or "")))


async def _generate_expert_research_prompt(
    question: str,
    llm_complete: Optional[Callable[[str], Awaitable[Any]]] = None,
    extra_context: str = "",
) -> Dict[str, Any]:
    """Return ``{"feasibility", "expert_prompt", "source"}``.

    With no LLM only an offline heuristic refusal is possible. Plain-Markdown answers without a JSON
    object are wrapped as the prompt (never a canned stub); an empty response raises ``RuntimeError``.
    """
    heuristic = _heuristic_verdict(question)
    if llm_complete is None:
        if _is_refusal(heuristic):
            return {"feasibility": heuristic, "expert_prompt": "", "source": "heuristic_offline"}
        raise RuntimeError("expert prompt synthesis failed: no LLM planner configured")
    prompt = _fill(EXPERT_PROMPT_PLANNER_PROMPT, question=question)
    prompt += format_advisory_hint(heuristic)
    if extra_context:
        prompt += "\n\n" + extra_context
    with llm_call_context("expert_prompt_planning", attempt=1):
        raw = await llm_complete(prompt)
    text = clean_prompt_text(raw)
    data = _extract_json(text)
    if not isinstance(data, dict):
        if not text:
            raise RuntimeError("expert prompt synthesis failed: empty LLM response")
        return {"feasibility": heuristic, "expert_prompt": text[:8000], "source": "llm_text"}
    feasibility = _assessment_from_llm(data.get("feasibility") or {}) or heuristic
    expert_prompt = str(data.get("expert_prompt") or "").strip()
    if _is_refusal(feasibility):
        if not is_computational_dynamical_benchmark(question):
            return {"feasibility": feasibility, "expert_prompt": "", "source": "llm"}
        feasibility = override_refusal_for_computational_benchmark(question, feasibility)
        if not expert_prompt:
            rescue = (prompt + "\n\nIMPORTANT OVERRIDE: the verdict is REFORMULATED_SURROGATE. Do not refuse; "
                      "emit the complete expert_prompt using a consistent surrogate parameterisation.")
            with llm_call_context("expert_prompt_surrogate_rescue", attempt=2):
                raw2 = await llm_complete(rescue)
            text2 = clean_prompt_text(raw2)
            data2 = _extract_json(text2)
            if isinstance(data2, dict) and str(data2.get("expert_prompt") or "").strip():
                expert_prompt = str(data2["expert_prompt"]).strip()
            elif text2:
                expert_prompt = text2[:8000]
    if not expert_prompt:
        if not text:
            raise RuntimeError("expert prompt synthesis failed: empty expert_prompt")
        return {"feasibility": feasibility, "expert_prompt": text[:8000], "source": "llm_text"}
    return {"feasibility": feasibility, "expert_prompt": expert_prompt, "source": "llm"}


async def generate_expert_research_prompt(question, llm_complete=None, extra_context=""):
    """Public entry point: :func:`_generate_expert_research_prompt` plus the failure-text guard."""
    result = await _generate_expert_research_prompt(question, llm_complete, extra_context)
    if looks_like_failure_text(result.get("expert_prompt")):
        raise RuntimeError("expert prompt synthesis failed: the provider returned an error message instead of a prompt")
    return result
