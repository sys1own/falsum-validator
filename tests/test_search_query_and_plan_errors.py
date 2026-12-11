"""Regression tests for literature query hygiene, readable search telemetry and Plan-mode error isolation.

Live failure that motivated them (resonant wireless-power-transfer prompt): the pre-seal literature query was the raw,
LaTeX-heavy prompt cut mid-token (``... $V_s = 10\\``), every retrieved paper was logged as a bare ``paper`` line, and
a Plan-mode provider failure surfaced as a log line while the hypothesis box was cleared.
"""
from __future__ import annotations

import asyncio
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import hypo_verify
from hypo_verify.research.expert_prompt import generate_expert_research_prompt, looks_like_failure_text
from hypo_verify.research.search import (
    LiteratureResult,
    retrieve_before_sealing,
    sanitize_literature_query,
    strip_math_markup,
)
from hypo_verify.server import create_app

WPT_PROMPT = (
    r"Consider a resonant inductive wireless power transfer link operating at its exact resonant frequency with coil "
    r"resistances $R_1 = 1.0\ \Omega$, $R_2 = 1.0\ \Omega$, fixed RMS source voltage $V_s = 10\ \text{V}$, mutual "
    r"coupling reactance $X_M \in [2.0, 20.0]\ \Omega$, and positive resistive load $R_L > 0\ \Omega$. At resonance, load "
    r"power is $P_L = V_s^2 X_M^2 R_L / [R_1(R_2 + R_L) + X_M^2]^2$. Does there exist any pair $(X_M, R_L)$ that "
    r"simultaneously achieves $\eta \ge 0.80$ and $P_L \ge 0.80\,P_{L,\max}$?"
)
LATEX_RESIDUE = re.compile(r"[\\$^{}]|_\w")


# -- query sanitization ---------------------------------------------------------------------------------------------

def test_latex_heavy_prompt_yields_a_clean_word_boundary_query():
    query = sanitize_literature_query(WPT_PROMPT)
    assert query and not LATEX_RESIDUE.search(query), query
    assert len(query) <= 120 and len(query.split()) <= 12
    assert {"wireless", "power", "transfer"} <= set(query.lower().split())
    plain_words = set(re.findall(r"[A-Za-z]+", strip_math_markup(WPT_PROMPT)))
    assert all(word in plain_words for word in query.split()), "every query word must be a whole word of the prompt"


@pytest.mark.parametrize("cut", range(40, len(WPT_PROMPT), 23))
def test_truncating_the_prompt_anywhere_never_leaves_dangling_latex(cut):
    fragment = WPT_PROMPT[:cut]
    assert not LATEX_RESIDUE.search(sanitize_literature_query(fragment))
    # A dangling math opener that is never closed (e.g. "$V_s = 10\") must not survive either.
    assert "$" not in strip_math_markup(fragment) and "\\" not in strip_math_markup(fragment)


def test_clean_text_is_left_alone():
    assert strip_math_markup("damped pendulum energy loss") == "damped pendulum energy loss"
    assert sanitize_literature_query("damped pendulum energy loss") == "damped pendulum energy loss"
    assert sanitize_literature_query("") == ""


# -- pre-seal retrieval telemetry -------------------------------------------------------------------------------------

class _FakeClient:
    offline = False
    timeout = 2.0
    cache_dir = None

    def __init__(self):
        self.calls = []

    def search(self, query, max_results=None, sources=None, prompt_or_query=None):
        self.calls.append((query, prompt_or_query))
        return [LiteratureResult(source="arxiv", title=f"Resonant coupling study {i}", url=f"https://example.org/{i}",
                                 summary="s", year=2020 + i) for i in range(3)]


def test_pre_seal_retrieval_emits_clean_query_and_readable_paper_events():
    events = []

    async def progress(channel, payload):
        events.append((channel, payload))

    client = _FakeClient()
    items, _digest, status = asyncio.run(retrieve_before_sealing(WPT_PROMPT, client, progress_cb=progress))
    assert status == "OK" and len(items) == 3

    sent_query, routing_context = client.calls[0]
    assert not LATEX_RESIDUE.search(sent_query) and "$" not in routing_context and "\\" not in routing_context

    by_event = {}
    for channel, payload in events:
        assert channel == "search_log"
        by_event.setdefault(payload["event"], []).append(payload)
    assert not LATEX_RESIDUE.search(by_event["query"][0]["query"])
    papers = by_event["paper"]
    assert len(papers) == 3
    for paper in papers:
        assert paper["source"] == "arxiv" and paper["title"].startswith("Resonant coupling study") and paper["year"]
        assert paper["query"] and not LATEX_RESIDUE.search(paper["query"])
    done = by_event["query_done"][0]
    assert done["count"] == 3 and done["results"] == 3


def test_console_formats_search_events_instead_of_bare_event_names():
    html = (Path(hypo_verify.__file__).parent / "static" / "index.html").read_text(encoding="utf-8")
    assert "function formatSearchEvent" in html
    for event in ("query", "paper", "query_done", "search_error"):
        assert f"case '{event}'" in html
    assert "(msg.query || msg.event" not in html, "search events must not fall back to the bare event name"


# -- Plan-mode failure isolation ----------------------------------------------------------------------------------------

@pytest.fixture()
def client(tmp_path, monkeypatch):
    import hypo_verify.server as server

    monkeypatch.setenv("HYPO_RESEARCH_SEARCH_LIVE", "0")
    server._STATE = None
    tc = TestClient(create_app(workspace_root=str(tmp_path)))
    server._STATE.api_key = "dummy-" + "key"
    yield tc
    server._STATE = None


def test_plan_failure_returns_structured_error_without_a_runnable_prompt(client, monkeypatch):
    import hypo_verify.server as server

    async def failing(state, question, max_tokens=8192):
        raise RuntimeError("Invalid timeout: expected a number, None, a tuple or httpx2.Timeout")

    monkeypatch.setattr(server, "_plan_llm_callable", failing)
    resp = client.post("/api/v1/research/plan-prompt", json={"question": WPT_PROMPT})
    assert resp.status_code == 502
    body = resp.json()
    assert set(body) == {"detail"} and "expert_prompt" not in body and "expert_prompt" not in resp.text.split('"detail"')[0]
    detail = body["detail"]
    assert detail["code"] == "EXPERT_PROMPT_FAILED" and detail["retryable"] is True
    assert detail["message"].startswith("expert prompt synthesis failed")


def test_error_text_returned_as_the_prompt_is_rejected(client, monkeypatch):
    import hypo_verify.server as server

    async def leaking(state, question, max_tokens=8192):
        return "Request failed: expert prompt synthesis failed: Invalid timeout: expected a number"

    monkeypatch.setattr(server, "_plan_llm_callable", leaking)
    resp = client.post("/api/v1/research/plan-prompt", json={"question": WPT_PROMPT})
    assert resp.status_code == 502
    assert resp.json()["detail"]["code"] == "EXPERT_PROMPT_FAILED"


@pytest.mark.parametrize("route", ["plan-prompt", "plan", "run"])
@pytest.mark.parametrize("text", [
    "Request failed: expert prompt synthesis failed: Invalid timeout",
    "expert prompt synthesis failed: boom",
    "Run inconclusive_unverified: Invalid timeout: expected a number",
])
def test_error_text_cannot_be_submitted_as_a_hypothesis(client, route, text):
    resp = client.post(f"/api/v1/research/{route}", json={"question": text})
    assert resp.status_code == 422
    assert "ERROR_TEXT_NOT_A_HYPOTHESIS" in resp.text


def test_failure_text_detector_has_no_false_positives_on_physics():
    assert looks_like_failure_text("Request failed: x") and looks_like_failure_text("  Invalid timeout: y")
    assert not looks_like_failure_text("Does a request for energy fail when the timeout is invalid in a relay?")
    assert not looks_like_failure_text(WPT_PROMPT)


def test_generator_refuses_to_wrap_an_error_message_as_a_prompt():
    async def leaking(_prompt):
        return "expert prompt synthesis failed: upstream said no"

    with pytest.raises(RuntimeError, match="error message instead of a prompt"):
        asyncio.run(generate_expert_research_prompt("Verify energy conservation of a harmonic oscillator", leaking))


def test_console_keeps_the_hypothesis_and_blocks_approving_error_text():
    html = (Path(hypo_verify.__file__).parent / "static" / "index.html").read_text(encoding="utf-8")
    assert "function isRunnablePrompt" in html and "FAILURE_TEXT" in html
    assert "syncApprove" in html and "go.disabled" in html
    assert "ta.value = data.expert_prompt || text" not in html, "an error must never fall back into the prompt field"
    assert "if (!$('input').value) $('input').value = text;" in html


# -- claim ledger on LaTeX-typeset prompts ---------------------------------------------------------------------------------

def test_ledger_reads_latex_intervals_and_relations():
    from hypo_verify.research.claim_ledger import extract_claim_ledger

    ledger = extract_claim_ledger(WPT_PROMPT + r" Take $X_M \in [2.0, 20.0]\ \Omega$ and $R_L \in [0.1, 1000]\ \Omega$.")
    assert ledger.intervals["X_M"] == (2.0, 20.0) and ledger.intervals["R_L"] == (0.1, 1000.0)
    cmps = {(c.symbol_hint, c.comparator, c.threshold) for c in ledger.claim_clauses}
    assert ("eta", ">=", 0.8) in cmps and ("P_L", ">=", 0.8) in cmps


def test_domain_implied_clause_is_not_a_hypothesis_but_an_unguaranteed_one_is():
    from hypo_verify.research.claim_ledger import ClaimClause, clause_implied_by_domain, resolve_symbol

    box = {"R_L": [0.1, 1000.0]}
    mk = lambda sym, op, t: ClaimClause(raw_text="x", comparator=op, threshold=t, symbol_hint=sym, span=(0, 1))  # noqa: E731
    assert clause_implied_by_domain(mk("R_L", ">", 0.0), box)
    assert clause_implied_by_domain(mk("RL", ">=", 0.1), box)           # spelling-insensitive
    assert not clause_implied_by_domain(mk("R_L", ">", 1.0), box)       # a real, falsifiable claim
    assert not clause_implied_by_domain(mk("net_drive", ">", 0.0), box)  # unknown symbol is never implied
    assert resolve_symbol("X_{M}", ["XM", "R_L"]) == "XM"


def test_pinned_values_bind_to_differently_spelled_symbols():
    from hypo_verify.research.claim_ledger import extract_claim_ledger, user_locked_constants

    ledger = extract_claim_ledger(WPT_PROMPT)
    locked = user_locked_constants(ledger, ["R1", "R2", "Vs", "X_M"])
    assert locked["R1"] == 1.0 and locked["R2"] == 1.0, locked
    assert "X_M" not in locked


def test_every_query_done_event_names_its_query_even_on_deadline_or_error():
    class _Slow(_FakeClient):
        def search(self, *a, **k):
            raise RuntimeError("upstream down")

    events = []

    async def progress(channel, payload):
        events.append(payload)

    items, _digest, status = asyncio.run(retrieve_before_sealing(WPT_PROMPT, _Slow(), progress_cb=progress))
    assert items == [] and status == "ERROR"
    done = [e for e in events if e["event"] == "query_done"]
    assert done and all(e.get("query") and not LATEX_RESIDUE.search(e["query"]) for e in done)
