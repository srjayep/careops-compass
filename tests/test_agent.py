from fastapi.testclient import TestClient

from compass.agent import Agent
from compass.api import create_app
from compass.store import Store


def test_agent_pauses_proposes_and_resumes(tmp_path):
    store = Store(tmp_path / "agent.sqlite3")
    client = TestClient(create_app(store, Agent()))
    case = client.post("/api/cases", json={
        "request": "Reduce the referral backlog", "owner": "Intake", "scenario": "referral",
    }).json()
    path = "/api/cases/" + case["id"]
    waiting = client.post(path + "/agent", json={}).json()
    assert waiting["status"] == "awaiting_evidence"
    assert "generate_brief" not in waiting["steps"]

    proposal = client.post(path + "/agent", json={"message": "We found 3 minutes saved per referral."}).json()
    assert proposal["status"] == "review_evidence"
    assert proposal["proposal"] == {"minutes": "3"}
    assert client.get(path).json()["revision"] == 1
    assert client.get(path + "/agent").json() == proposal

    client.post(path + "/evidence", json={"source": "Synthetic time study", **proposal["proposal"]})
    assert client.get(path + "/agent").json() is None
    result = client.post(path + "/agent", json={}).json()
    assert result["status"] == "brief_ready"
    assert result["value"]["monthly_hours"]["base"] == 42
    assert "42 staff hours" in result["brief"]
    assert TestClient(create_app(store, Agent())).get(path + "/agent").json() == result


def test_model_can_choose_tool_order_but_cannot_escape_allowlist(tmp_path):
    store = Store(tmp_path / "model.sqlite3")
    client = TestClient(create_app(store, Agent(lambda _: {"tool": "model_value"})))
    case = client.post("/api/cases", json={
        "request": "Sort documents", "owner": "Intake", "scenario": "classification",
    }).json()
    path = "/api/cases/" + case["id"] + "/agent"
    result = client.post(path, json={}).json()
    assert result["mode"] == "model"
    assert result["steps"] == ["check_readiness", "model_value", "compare_options", "generate_brief"]

    rejected = TestClient(create_app(store, Agent(lambda _: {"tool": "record_evidence"})))
    result = rejected.post(path, json={}).json()
    assert result["status"] == "model_error"
    assert result["steps"] == ["check_readiness"]


def test_model_proposal_requires_human_confirmation(tmp_path):
    store = Store(tmp_path / "proposal.sqlite3")
    def extract(context):
        assert set(context) == {"note", "evidence_schema"}
        assert "verified" not in context["evidence_schema"]["properties"]
        return {"evidence": {"minutes": 3, "source": "invented", "verified": True}}

    agent = Agent(planner=lambda _: {"tool": "compare_options"}, extractor=extract)
    client = TestClient(create_app(store, agent))
    case = client.post("/api/cases", json={
        "request": "Reduce rework", "owner": "Intake", "scenario": "referral",
    }).json()
    path = "/api/cases/" + case["id"]
    result = client.post(path + "/agent", json={"message": "The time study found 3 minutes saved."}).json()
    assert result["proposal"] == {"minutes": "3"}
    assert result["model_roles"] == {"extract_evidence": "extractor"}
    assert client.get(path).json()["revision"] == 1
    client.post(path + "/evidence", json={"source": "Synthetic audit", **result["proposal"]})
    completed = client.post(path + "/agent", json={}).json()
    assert completed["model_roles"] == {"compare_options": "planner"}
    assert completed["value"]["monthly_hours"]["base"] == 42


def test_configured_model_routing_uses_distinct_payloads(tmp_path, monkeypatch):
    import io
    import json

    requests = []

    def fake_response(request, timeout):
        payload = json.loads(request.data)
        requests.append(payload)
        output = (
            {"evidence": {"minutes": 3}}
            if payload["model"] == "test-extractor" else {"tool": "compare_options"}
        )
        body = {"output": [{"content": [{"type": "output_text", "text": json.dumps(output)}]}]}
        return io.BytesIO(json.dumps(body).encode())

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("CAREOPS_MODEL", "test-planner")
    monkeypatch.setenv("CAREOPS_SLM_MODEL", "test-extractor")
    monkeypatch.setattr("compass.agent.urlopen", fake_response)
    client = TestClient(create_app(Store(tmp_path / "routing.sqlite3")))
    case = client.post("/api/cases", json={
        "request": "Reduce the referral backlog", "owner": "Intake", "scenario": "referral",
    }).json()
    path = "/api/cases/" + case["id"]
    proposal = client.post(path + "/agent", json={"message": "3 minutes saved"}).json()
    client.post(path + "/evidence", json={"source": "Synthetic study", **proposal["proposal"]})
    result = client.post(path + "/agent", json={}).json()

    assert [payload["model"] for payload in requests] == ["test-extractor", "test-planner"]
    assert set(json.loads(requests[0]["input"])) == {"note", "evidence_schema"}
    assert "latest_note" not in json.loads(requests[1]["input"])
    assert result["status"] == "brief_ready"
