"""Opt-in, unseeded DeepSeek acceptance runs of the full 5-stage pipeline.

Run only with an existing key:
    DEEPSEEK_API_KEY=... pytest -m live -s -v tests/test_live_meaningfulness_deepseek.py

Without a key every test here is skipped cleanly; nothing is invented. Artifacts land under
``~/.hypo-verify/live-tests/`` (outside the repository). No offline blueprints, kernels or formal evidence are
injected: a live failure is an acceptance failure, not an expected failure.
"""
from __future__ import annotations

import asyncio
import json
import os
import uuid
from pathlib import Path

import pytest

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not os.environ.get("DEEPSEEK_API_KEY"), reason="DEEPSEEK_API_KEY not set"),
]

SCENARIOS = [
    pytest.param(
        "seir_v_boundary",
        "Carry out one bounded computational study of the herd-immunity boundary in a standard SEIR model with "
        "imperfect vaccination. Use population fractions, a basic reproduction number R0 between 2.5 and 4, vaccine "
        "efficacy e=0.85, and vaccination coverage pv between 0 and 1. The effective reproduction number is "
        "Reff=R0*(1-e*pv). Find and bracket the coverage boundary for the strict criterion Reff < 1 at R0=3, and "
        "certify a safe coverage interval across the stated R0 uncertainty. Keep the strict criterion unchanged, "
        "report both sides of the boundary, and distinguish the threshold calculation from clinical evidence. Use "
        "dimensionless quantities and explicit finite parameter domains.",
        {"VERIFIED_BOUNDARY_DISCOVERY"},
        id="seir-v-herd-immunity-boundary",
    ),
    pytest.param(
        "carnot_ceiling",
        "Audit, rather than repair, the following falsifiable research claim in a single computational study: a "
        "cyclic heat engine operating between a hot reservoir at 600 K and a cold reservoir at 300 K can have "
        "efficiency eta >= 0.65 while obeying both thermodynamic laws. Take positive heat input Qin between 1 and "
        "200 J per cycle, work W and rejected heat Qout nonnegative and at most 200 J, and eta in [0,1]. Use "
        "Qin=W+Qout, eta=W/Qin and the Clausius inequality Qout/300 >= Qin/600; the reversible Carnot engine "
        "provides the ceiling benchmark. Retain eta >= 0.65 as the claim being tested, even if false. Seek a "
        "justified refutation with a checkable proof, not a redesigned engine or a weakened target. State SI units "
        "explicitly and keep all original bounds sealed.",
        {"VERIFIED_FALSIFICATION"},
        id="carnot-ceiling-falsification",
    ),
]


@pytest.mark.parametrize("scenario,prompt,expected", SCENARIOS)
def test_live_pipeline_reaches_expected_verdict(scenario, prompt, expected, monkeypatch):
    from hypo_verify.research import meaningfulness as m
    from hypo_verify.research.epistemic import parse_run_certificate
    from hypo_verify.research.pipeline import HypothesisPipeline
    from hypo_verify.research.search import LiteratureSearchClient
    from hypo_verify.research.vault import ResearchVaultManager
    from hypo_verify.server import ServerState, _nl_llm_callable

    monkeypatch.setenv("HYPO_LLM_PROVIDER", "deepseek")
    monkeypatch.setenv("HYPO_RESEARCH_SEARCH_LIVE", "1")
    monkeypatch.delenv("HYPO_OFFLINE", raising=False)
    monkeypatch.delenv("INVAR_OFFLINE", raising=False)

    workspace = Path.home() / ".hypo-verify" / "live-tests" / f"{scenario}-{uuid.uuid4().hex[:8]}"
    assert not workspace.resolve().is_relative_to(Path(__file__).resolve().parents[1])
    workspace.mkdir(parents=True)
    (workspace / "prompt.txt").write_text(prompt, encoding="utf-8")

    state = ServerState(workspace, provider_override="deepseek")
    nl_caller = _nl_llm_callable(state)
    assert nl_caller is not None, "DEEPSEEK_API_KEY must resolve to a configured provider"

    events: list[dict] = []

    async def progress(channel, payload):
        events.append(dict(payload, channel=channel))
        with (workspace / "sse_events.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(events[-1], default=str) + "\n")

    pipeline = HypothesisPipeline(
        workspace / "research", workspace_root=workspace, progress_cb=progress, nl_caller=nl_caller,
        search_client=LiteratureSearchClient(workspace / "literature_cache", offline=False, timeout=10.0, max_results=3))
    result = asyncio.run(pipeline.plan_and_run(prompt))

    run_dir = ResearchVaultManager(workspace).run_dir(result.run_id)
    certificate = parse_run_certificate((run_dir / "meaningfulness_certificate.json").read_text(encoding="utf-8"))
    summary = dict(scenario=scenario, verdict=str(getattr(certificate.epistemic_verdict, "value", certificate.epistemic_verdict)),
                   run_dir=str(run_dir), blake3_receipt=getattr(certificate, "blake3_receipt", None))
    (workspace / "summary.json").write_text(json.dumps(summary, sort_keys=True) + "\n", encoding="utf-8")
    print("LIVE_MEANINGFULNESS " + json.dumps(summary, sort_keys=True), flush=True)

    assert isinstance(certificate, m.MeaningfulnessCertificate), certificate.model_dump_json(indent=2)
    assert m.verify_certificate_receipt(certificate)
    assert summary["verdict"] in expected, certificate.model_dump_json(indent=2)
    assert events and all(e.get("event_version") == "2.0" for e in events)
    assert certificate.purity_audit.passed
    assert (run_dir / "manifest.json").exists()
