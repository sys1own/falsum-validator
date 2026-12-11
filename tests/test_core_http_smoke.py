"""Offline HTTP smoke: POST /research/run -> SSE -> report -> `vault verify`, with a mocked LLM answering an `IntentCore`."""
from __future__ import annotations

import json
import pathlib

import pytest
from fastapi.testclient import TestClient

from hypo_verify.server import create_app
from tests.audit.corpus import CORPUS

FIXTURE = pathlib.Path(__file__).parent / "audit" / "fixtures" / "A_damped_oscillator_claim.0.json"


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch):
    from hypo_verify.config import GENERIC_KEY_ENV, PROVIDER_KEY_ENVS
    for name in set(PROVIDER_KEY_ENVS.values()) | {GENERIC_KEY_ENV}:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HYPO_RESEARCH_SEARCH_LIVE", "0")
    monkeypatch.setenv("HYPO_NL_STAGE2", "core")


@pytest.mark.serial
@pytest.mark.xdist_group("serial")
def test_run_endpoint_streams_a_sealed_core_run_to_a_verifiable_vault_entry(tmp_path, monkeypatch):
    import hypo_verify.server as server
    from hypo_verify.research.vault import ResearchVaultManager, verify_vault_manifest
    from tests.audit.harness import ReplayCaller

    prompt = next(item.prompt for item in CORPUS if item.id == "A_damped_oscillator_claim")
    replay = ReplayCaller(json.loads(FIXTURE.read_text(encoding="utf-8")))
    monkeypatch.setattr(server, "_nl_llm_callable", lambda state: replay)
    server._STATE = None
    client = TestClient(create_app(workspace_root=str(tmp_path)))

    run_uid = "core-http-smoke"
    resp = client.post("/api/v1/research/run", json={"question": prompt, "run_uid": run_uid})
    assert resp.status_code == 200, resp.text

    events: list[dict] = []
    with client.stream("GET", f"/api/v1/research/stream?run_uid={run_uid}", timeout=300) as stream:
        for line in stream.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
                if events[-1].get("event") in {"research_complete", "research_failed", "research_error", "research_inconclusive"}:
                    break
    assert events, "the SSE stream delivered no events"
    terminal = events[-1]
    assert terminal.get("event_version") == "2.0"
    assert "VERIFIED_FALSIFICATION" in json.dumps(terminal), terminal

    vault = ResearchVaultManager(tmp_path)
    runs = vault.list_runs()
    assert runs, "no vault entry was archived"
    run_id = runs[0]["run_id"]
    detail = vault.get_run(run_id)
    assert detail and "VERIFIED_FALSIFICATION" in (detail.get("report_md") or "")
    verify_vault_manifest(vault.run_dir(run_id))  # raises VaultIntegrityError on any tamper
