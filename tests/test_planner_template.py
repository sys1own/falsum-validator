"""The planner template's retrieval-directive rule (live finding). Zero LLM calls.

A live brief for a Gaussian-tail claim carried numerals in its retrieval queries ("... for z = 2.0", "... at 2.0 for cross-checking"). The
fidelity gate requires every numeral of the brief to appear in the compiled model, so it raised E_NUMERIC_LITERAL_LOST for a number that
was only ever a search query, and the run failed after repairs that tried to rewrite equations that did not exist.
"""
from __future__ import annotations

import re

from hypo_verify.research.expert_prompt import EXPERT_PROMPT_PLANNER_PROMPT


def test_the_template_forbids_numerals_in_retrieval_queries():
    line = next(l for l in EXPERT_PROMPT_PLANNER_PROMPT.splitlines() if l.startswith("## Literature Retrieval Directives"))
    assert "words only" in line and "NO digit or numeral" in line and "read as a model input" in line


def test_the_rule_is_scoped_to_the_queries_and_digits_stay_everywhere_else():
    """Found live: after the no-numerals rule a brief spelled its inputs out in words ("three point zero volts"), and the claim could not
    be bound to its quote. The rule must say it covers the queries only and that every other number stays a digit, verbatim."""
    line = next(l for l in EXPERT_PROMPT_PLANNER_PROMPT.splitlines() if l.startswith("## Literature Retrieval Directives"))
    assert "applies to the queries ONLY" in line and "every number stays a digit" in line and "never spell a number out in words" in line


def test_the_event_and_comparator_live_in_the_one_claim_sentence_only():
    """Live finding (four failed runs): the brief restated the event ("P(Z > 3.0 V)", "exceeds the level ...") in the Objective and the
    Governing section and described the falsification with a comparator in words ("greater than or equal to"). Each is a separate
    testable clause the fidelity gate wants a bound claim for, so the claim could not be bound."""
    lines = {l.split(":", 1)[0]: l for l in EXPERT_PROMPT_PLANNER_PROMPT.splitlines() if l.startswith("## ")}
    objective = lines["## Objective & Quantitative Targets"]
    assert "Name each quantity by a plain symbol" in objective and 'no "P(Z > ...)"' in objective and 'no "exceeds"' in objective
    governing = lines["## Governing Formulation"]
    assert "Define each named quantity by its formula" in governing and "never restate the event or the claim as a comparison here" in governing
    verification = lines["## Verification Protocol"]
    for word in ("exceeds", "above", "below", "greater", "less", "at least", "at most"):
        assert word in verification.split("what would falsify it:")[1], word
    assert "the claim fails if the computed value contradicts it" in verification
    assert "appear exactly once in the whole brief, in that one claim sentence" in EXPERT_PROMPT_PLANNER_PROMPT


def test_the_other_sections_keep_their_rules():
    text = EXPERT_PROMPT_PLANNER_PROMPT
    for head in ("## Objective & Quantitative Targets", "## Governing Formulation", "## Verification Protocol"):
        assert head in text
    assert "appear exactly once in the whole brief" in text and "never number headings" in text


def test_the_rule_adds_no_digit_to_the_template_line_itself():
    """The rule line must not teach the model the habit it forbids."""
    line = next(l for l in EXPERT_PROMPT_PLANNER_PROMPT.splitlines() if l.startswith("## Literature Retrieval Directives"))
    assert not re.search(r"\d", line)
