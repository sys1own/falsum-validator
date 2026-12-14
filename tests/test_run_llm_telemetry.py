"""The Vault's `llm_telemetry` counts the planning calls (Stage 1 and Stage 2) of CLI and server runs.

Offline: a replayed caller records each served response the way the real clients do, so the accounting under test is
the production one.
"""
from __future__ import annotations

import asyncio
import json
import pathlib

import pytest
from fastapi.testclient import TestClient

from hypo_verify.llm.telemetry import record_llm_call
from tests.audit.corpus import CORPUS
from tests.audit.harness import ReplayCaller

FIXTURE = pathlib.Path(__file__).parent / "audit" / "fixtures" / "A_damped_oscillator_claim.0.json"
PROMPT = next(item.prompt for item in CORPUS if item.id == "A_damped_oscillator_claim")
TOKENS = {"nl_stage1": (1100, 210), "nl_stage2_core": (2300, 470)}
FAKE_KEY = "sk-telemetry-sentinel-0123456789abcdef"
# Refused from its vocabulary alone, before literature search or any LLM call.
REFUSED_PROMPT = ("Solve the 2D unsteady incompressible Navier-Stokes PDE around a NACA 0012 airfoil at Re=10^6 "
                  "and verify lift-to-drag ratio > 40.")
CLIENT_BLUEPRINT = {
    "blueprint_id": "bp_client", "title": "Client blueprint", "falsifiable_hypothesis": "H", "search_queries": ["q"],
    "contracts": [{"contract_id": "c1", "target_backend": "cpp", "timeout_seconds": 30.0,
                   "invariants": [{"variable_name": "x", "assertion": "telemetry['final_max'] > 0.0"}]}],
    "code_template": ("def simulation_step(buf, dt):\n"
                      "    for i in range(buf.size):\n"
                      "        buf.data[i] = buf.data[i] - 0.1 * buf.data[i] * dt\n"),
    "max_feedback_rounds": 1,
}


class MeteredReplayCaller(ReplayCaller):
    """Records telemetry from a worker thread, where the real clients record it (`asyncio.to_thread`)."""

    async def __call__(self, stage, messages, schema):
        result = await super().__call__(stage, messages, schema)
        if result.input_tokens:
            await asyncio.to_thread(record_llm_call, model="replay-model", phase=stage,
                                    prompt_tokens=result.input_tokens, completion_tokens=result.output_tokens)
        return result


def _caller(stages=tuple(TOKENS)) -> MeteredReplayCaller:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    calls = [{**c, "input_tokens": TOKENS[c["stage"]][0], "output_tokens": TOKENS[c["stage"]][1]}
             for c in fixture["calls"] if c["stage"] in stages]
    return MeteredReplayCaller({"calls": calls})


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch):
    import hypo_verify.server as server
    from hypo_verify.config import GENERIC_KEY_ENV, PROVIDER_KEY_ENVS

    for name in set(PROVIDER_KEY_ENVS.values()) | {GENERIC_KEY_ENV}:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(GENERIC_KEY_ENV, FAKE_KEY)
    monkeypatch.setenv("HYPO_RESEARCH_SEARCH_LIVE", "0")
    monkeypatch.setenv("HYPO_NL_STAGE2", "core")
    monkeypatch.setattr(server, "_STATE", None)


def _use(monkeypatch, caller) -> None:
    import hypo_verify.server as server

    monkeypatch.setattr(server, "_nl_llm_callable", lambda state: caller)


def _assert_counts_planning(telemetry: dict) -> None:
    assert telemetry["total_calls"] == 2
    assert telemetry["prompt_tokens"] == sum(p for p, _ in TOKENS.values())
    assert telemetry["completion_tokens"] == sum(c for _, c in TOKENS.values())
    assert telemetry["total_tokens"] == telemetry["prompt_tokens"] + telemetry["completion_tokens"]
    assert sorted(telemetry["by_phase"]) == sorted(TOKENS)


def _assert_no_key_or_host_path(directory: pathlib.Path, root: pathlib.Path) -> None:
    for path in directory.rglob("*"):
        if path.is_file():
            text = path.read_text(encoding="utf-8", errors="replace")
            assert FAKE_KEY not in text, path.name
            for spelling in (str(root), root.as_posix(), json.dumps(str(root))[1:-1]):
                assert spelling not in text, path.name


def _assert_archived_run(root: pathlib.Path) -> None:
    from hypo_verify.research.vault import ResearchVaultManager, verify_vault_manifest

    vault = ResearchVaultManager(root)
    runs = vault.list_runs()
    assert len(runs) == 1, runs
    directory = vault.run_dir(runs[0]["run_id"])
    verify_vault_manifest(directory)
    for name in ("metadata.json", "manifest.json"):
        _assert_counts_planning(json.loads((directory / name).read_text(encoding="utf-8"))["llm_telemetry"])
    _assert_no_key_or_host_path(directory, root)


def test_cli_run_archives_the_planning_calls(tmp_path, monkeypatch) -> None:
    from hypo_verify import cli

    _use(monkeypatch, _caller())
    assert cli.main(["--workspace", str(tmp_path), "run", PROMPT]) == cli.EXIT_OK
    _assert_archived_run(tmp_path)
    [metadata] = [json.loads(p.read_text(encoding="utf-8")) for p in tmp_path.rglob("metadata.json")]
    assert metadata["llm_telemetry"]["run_id"] == metadata["run_id"]


def test_cli_planning_failure_archives_the_calls_it_made(tmp_path, monkeypatch) -> None:
    """Stage 2 never answers, so no blueprint exists; Stage 1's tokens were still spent and are archived."""
    from hypo_verify import cli

    _use(monkeypatch, _caller(stages=("nl_stage1",)))
    assert cli.main(["--workspace", str(tmp_path), "run", PROMPT]) == cli.EXIT_NOT_VERIFIED
    [metadata] = list(tmp_path.rglob("metadata.json"))
    record = json.loads(metadata.read_text(encoding="utf-8"))
    telemetry = record["llm_telemetry"]
    assert telemetry["run_id"] == record["run_id"]
    assert telemetry["total_calls"] == 1
    assert telemetry["total_tokens"] == sum(TOKENS["nl_stage1"])
    _assert_no_key_or_host_path(metadata.parent, tmp_path)


def _wait_for_terminal(client: TestClient, run_uid: str) -> None:
    with client.stream("GET", f"/api/v1/research/stream?run_uid={run_uid}", timeout=300) as stream:
        for line in stream.iter_lines():
            if line.startswith("data: "):
                event = json.loads(line[6:]).get("event")
                if event in {"research_complete", "research_failed", "research_error", "research_inconclusive"}:
                    return


@pytest.mark.serial
@pytest.mark.xdist_group("serial")
@pytest.mark.parametrize("approval", ["direct", "plan_then_approve"])
def test_server_run_archives_the_planning_calls(tmp_path, monkeypatch, approval) -> None:
    from hypo_verify.server import create_app

    _use(monkeypatch, _caller())
    client = TestClient(create_app(workspace_root=str(tmp_path)))
    if approval == "direct":
        run_uid = "telemetry-direct"
        response = client.post("/api/v1/research/run", json={"question": PROMPT, "run_uid": run_uid})
        assert response.status_code == 200, response.text
    else:
        planned = client.post("/api/v1/research/plan", json={"question": PROMPT})
        assert planned.status_code == 200, planned.text
        run_uid = planned.json()["run_uid"]
        approved = client.post("/api/v1/research/action", json={"action": "approve", "run_uid": run_uid})
        assert approved.status_code == 200, approved.text
    _wait_for_terminal(client, run_uid)
    _assert_archived_run(tmp_path)


def test_server_refusal_without_an_llm_call_archives_no_calls(tmp_path, monkeypatch) -> None:
    """The server process has made calls before; a run refused before planning must not be charged for them."""
    from hypo_verify.server import create_app

    caller = _caller()
    _use(monkeypatch, caller)
    record_llm_call(model="replay-model", phase="earlier_run", prompt_tokens=999, completion_tokens=99)
    client = TestClient(create_app(workspace_root=str(tmp_path)))
    response = client.post("/api/v1/research/run", json={"question": REFUSED_PROMPT, "run_uid": "telemetry-refused"})
    assert response.status_code == 200, response.text
    assert caller.calls == []
    [metadata] = list(tmp_path.rglob("metadata.json"))
    for name in ("metadata.json", "manifest.json"):
        telemetry = json.loads((metadata.parent / name).read_text(encoding="utf-8"))["llm_telemetry"]
        assert (telemetry["total_calls"], telemetry["total_tokens"], telemetry["calls"]) == (0, 0, [])
        assert telemetry["run_id"] == "telemetry-refused"


@pytest.mark.serial
@pytest.mark.xdist_group("serial")
def test_server_client_blueprint_does_not_inherit_an_abandoned_plan(tmp_path, monkeypatch) -> None:
    from hypo_verify.research.vault import ResearchVaultManager
    from hypo_verify.server import create_app

    _use(monkeypatch, _caller())
    client = TestClient(create_app(workspace_root=str(tmp_path)))
    planned = client.post("/api/v1/research/plan", json={"question": PROMPT})
    assert planned.status_code == 200, planned.text
    assert planned.json()["status"] == "pending_approval"

    run_uid = "telemetry-client-blueprint"
    response = client.post("/api/v1/research/run",
                           json={"question": "A client blueprint", "run_uid": run_uid, "blueprint": CLIENT_BLUEPRINT})
    assert response.status_code == 200, response.text
    _wait_for_terminal(client, run_uid)

    directory = ResearchVaultManager(tmp_path).run_dir("bp_client")
    metadata = json.loads((directory / "metadata.json").read_text(encoding="utf-8"))
    assert metadata["llm_telemetry"]["total_calls"] == 0
    assert not (directory / "nl_compile_report.json").exists()
    assert not (directory / "sci_ir.json").exists()
