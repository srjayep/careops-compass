"""Synthetic evaluation gate for context, evidence grounding, and safe workflow outcomes."""

import json

from fastapi.testclient import TestClient

from compass.agent import Agent
from compass.api import create_app
from compass.context import MAX_CONTEXT_BYTES
from compass.store import Store


def create_referral(client):
    return client.post("/api/cases", json={
        "request": "Reduce referral backlog", "owner": "Intake", "scenario": "referral",
    }).json()


def test_context_selects_citations_and_outcomes_without_replaying_notes(tmp_path):
    seen = []

    def planner(context):
        seen.append(context)
        return {"tool": "compare_options"}

    client = TestClient(create_app(Store(tmp_path / "context.sqlite3"), Agent(planner=planner)))
    case = create_referral(client)
    endpoint = "/api/cases/" + case["id"]
    client.post(endpoint + "/agent", json={"message": "Private-to-the-case note: 3 minutes saved."})
    client.post(endpoint + "/evidence", json={"source": "Synthetic study", "minutes": 3, "verified": True})
    result = client.post(endpoint + "/agent", json={}).json()
    assert result["status"] == "brief_ready"
    assert seen[-1]["prior_turns"][0]["status"] == "review_evidence"
    assert 1 <= len(seen[-1]["document_evidence"]) <= 3
    context_json = json.dumps(seen[-1])
    assert len(context_json.encode()) <= MAX_CONTEXT_BYTES
    assert "Private-to-the-case note" not in context_json


def test_audit_and_telemetry_capture_outcomes_without_raw_content(tmp_path):
    client = TestClient(create_app(Store(tmp_path / "audit.sqlite3"), Agent()))
    case = create_referral(client)
    endpoint = "/api/cases/" + case["id"]
    question = "Which study gives minutes saved per adopted referral?"
    research = client.post(endpoint + "/agent", json={"message": question, "research": True}).json()
    assert set(research["research"]["conflicting_estimates"]) == {"3", "5"}
    result = client.post(endpoint + "/agent", json={}).json()
    assert result["escalation"] == {"role": "assessment reviewer", "reason": "evidence_required"}
    audit = client.get(endpoint + "/audit").json()
    assert question not in json.dumps(audit)
    assert research["research"]["citations"][0]["excerpt"] not in json.dumps(audit)
    events = next(item for item in audit if item["action"] == "evidence_search")["detail"]["trace"]
    search = next(step for step in events if step["step"] == "retrieve_evidence")
    assert search["citation_count"] >= 2 and search["conflict"] and search["latency_ms"] >= 0
    telemetry = client.get(endpoint + "/telemetry").json()
    assert telemetry["recent"]["searches_with_citations"] == 1
    assert telemetry["previous"]["runs"] == 0


def test_identifier_guard_blocks_input_before_persistence_or_model_use(tmp_path):
    def never_call(_):
        raise AssertionError("Guarded input must not reach a model.")

    client = TestClient(create_app(Store(tmp_path / "guard.sqlite3"), Agent(extractor=never_call)))
    identifier = "MRN: X123456"
    response = client.post("/api/cases", json={"request": identifier, "owner": "Intake"})
    assert response.status_code == 422 and identifier not in response.text
    case = create_referral(client)
    endpoint = "/api/cases/" + case["id"]
    for route, payload in [
        ("/agent", {"message": identifier}),
        ("/agent", {"message": identifier, "research": True}),
        ("/evidence", {"source": identifier, "minutes": 3}),
    ]:
        response = client.post(endpoint + route, json=payload)
        assert response.status_code == 422 and identifier not in response.text
    assert client.get(endpoint).json() == case
    assert len(client.get(endpoint + "/audit").json()) == 1
