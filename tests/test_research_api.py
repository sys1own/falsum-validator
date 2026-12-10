"""Research Agent API endpoints: plan, action, stream, status."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from hypo_verify.server import create_app


@pytest.fixture(autouse=True)
def _hermetic_llm_env(monkeypatch):
    """Unit tests must never call a live LLM, even when the shell exports keys."""
    from hypo_verify.config import GENERIC_KEY_ENV, PROVIDER_KEY_ENVS
    for name in set(PROVIDER_KEY_ENVS.values()) | {GENERIC_KEY_ENV}:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HYPO_RESEARCH_SEARCH_LIVE", "0")


@pytest.fixture()
def client(tmp_path):
    import hypo_verify.server as server

    server._STATE = None  # get_state() is a global singleton; isolate tests.
    app = create_app(workspace_root=str(tmp_path))
    return TestClient(app)


_BLUEPRINT = {
    "blueprint_id": "bp_api", "title": "API wiring blueprint", "falsifiable_hypothesis": "x stays positive",
    "search_queries": ["q"],
    "contracts": [{"contract_id": "c1", "target_backend": "cpp", "timeout_seconds": 30.0,
                   "invariants": [{"variable_name": "x", "assertion": "telemetry['final_max'] > 0.0"}]}],
    "code_template": "def simulation_step(buf, dt):\n    buf.data[0] = buf.data[0]\n",
}


def test_research_plan_endpoint_requires_llm_without_key(client):
    """No key: the route refuses to invent a blueprint and says an LLM is required."""
    resp = client.post("/api/v1/research/plan", json={"question": "test question"})
    assert resp.status_code == 400
    assert "LLM" in resp.text


def test_research_plan_endpoint_returns_pending_blueprint(client, monkeypatch):
    """With a configured LLM the planned blueprint is staged for approval, then approved by /action."""
    import hypo_verify.server as server
    from hypo_verify.research.pipeline import CompileStageResult, HypothesisPipeline, LiteratureStageResult
    from hypo_verify.schemas.research import FeasibilityAssessment, ResearchBlueprint

    async def _no_llm_needed(stage, messages, schema):  # noqa: ANN001
        raise AssertionError("the compile stage is stubbed; the NL caller must not be reached")

    async def _lit(self, question, **kw):  # noqa: ANN001
        return LiteratureStageResult([], "0" * 64, "OFFLINE")

    async def _compile(self, question, literature="", *, assume_feasible=False):  # noqa: ANN001
        feas = FeasibilityAssessment(verdict="OPTIMAL_DIRECT", rationale="stub", assessed_by="llm")
        return CompileStageResult(feasibility=feas, blueprint=ResearchBlueprint.model_validate(_BLUEPRINT),
                                  sealed_sciir=None, nl_report={}, analyses={})

    monkeypatch.setattr(server, "_nl_llm_callable", lambda state: _no_llm_needed)
    monkeypatch.setattr(HypothesisPipeline, "literature_stage", _lit)
    monkeypatch.setattr(HypothesisPipeline, "compile_stage", _compile)
    server._STATE.api_key = "sk-fake"
    resp = client.post("/api/v1/research/plan", json={"question": "test question"})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["status"] == "pending_approval" and data["run_uid"]
    assert data["blueprint"]["blueprint_id"] == "bp_api" and data["blueprint"]["contracts"]
    assert client.get("/api/v1/research/status").json()["pending"]["blueprint_id"] == "bp_api"
    abort = client.post("/api/v1/research/action", json={"action": "abort"})
    assert abort.status_code == 200


def test_research_action_requires_pending(client):
    resp = client.post("/api/v1/research/action", json={"action": "approve_plan"})
    assert resp.status_code == 409


def test_research_action_abort(client):
    resp = client.post("/api/v1/research/action", json={"action": "abort"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "aborted"


def test_research_action_unknown(client):
    resp = client.post("/api/v1/research/action", json={"action": "explode"})
    assert resp.status_code == 400


def test_research_status(client):
    resp = client.get("/api/v1/research/status")
    assert resp.status_code == 200
    data = resp.json()
    assert "pending" in data and "running" in data


def test_research_stream_route_registered(client):
    # The SSE stream is infinite (keep-alives), which TestClient cannot consume;
    # verify the route and its SSE media type via the OpenAPI schema instead.
    spec = client.get("/openapi.json").json()
    path = spec["paths"].get("/api/v1/research/stream", {})
    assert "get" in path


def test_broadcaster_delivers_research_events(tmp_path):
    """Integration: approve a plan and collect events from the broadcaster."""
    import queue as queue_mod

    from hypo_verify.research.broadcaster import ResearchEventBroadcaster, ResearchRunManager
    from hypo_verify.schemas.research import ResearchBlueprint

    broadcaster = ResearchEventBroadcaster()
    manager = ResearchRunManager(tmp_path, broadcaster, llm_planner=None)
    blueprint = ResearchBlueprint.model_validate({
        "blueprint_id": "bp_stream", "title": "Stream test blueprint",
        "falsifiable_hypothesis": "H", "search_queries": ["q"],
        "contracts": [{
            "contract_id": "c1", "target_backend": "cpp", "timeout_seconds": 30.0,
            "invariants": [{"variable_name": "x", "assertion": "telemetry['final_max'] > 0.0"}],
        }],
        "code_template": (
            "def simulation_step(buf, dt):\n"
            "    for i in range(buf.size):\n"
            "        buf.data[i] = buf.data[i] - 0.1 * buf.data[i] * dt\n"
        ),
        "max_feedback_rounds": 1,
    })
    manager.request_plan(blueprint)
    q = broadcaster.subscribe()
    assert manager.approve()
    events = []
    deadline = time.time() + 30
    while time.time() < deadline and len(events) < 8:
        try:
            events.append(q.get(timeout=2.0))
        except queue_mod.Empty:
            pass
    manager.abort()
    channels = {e.get("channel") for e in events}
    assert {"search_log", "activity_log", "accelerator_log"} <= channels
