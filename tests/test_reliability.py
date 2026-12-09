from fastapi.testclient import TestClient

from compass.agent import Agent
from compass.api import create_app
from compass.assessment_tools import AssessmentTools, compare_options, model_value
from compass.store import Store


def test_replans_through_conflict_scope_change_and_partial_tool_failure(tmp_path):
    path = tmp_path / "reliability.sqlite3"
    client = TestClient(create_app(Store(path), Agent()))
    case = client.post("/api/cases", json={
        "request": "Reduce referral backlog", "owner": "Intake", "scenario": "referral",
    }).json()
    endpoint = "/api/cases/" + case["id"]

    def add_evidence(client, **evidence):
        response = client.post(endpoint + "/evidence", json=evidence)
        assert response.status_code == 201
        return response.json()["assessment"]

    add_evidence(client, source="System time study", minutes=3, verified=True)
    ready = client.post(endpoint + "/agent", json={}).json()
    assert ready["status"] == "brief_ready"
    assert ready["value"]["monthly_hours"]["base"] == 42

    scoped = add_evidence(client, source="Late clinic capacity report", volume=500, verified=True)
    assert scoped["value"]["monthly_hours"]["base"] == 10.5
    assert scoped["value"]["provisional"]
    assert "Reconfirm integration" in scoped["next_question"]
    assert client.get(endpoint + "/agent").json() is None

    add_evidence(client, source="Clinic time study", minutes=5, verified=True)
    conflicted = client.post(endpoint + "/agent", json={}).json()
    assert conflicted["status"] == "awaiting_evidence"
    assert conflicted["replanned_from_revision"] == 2
    assert conflicted["brief"] is None
    assert "model_value" not in conflicted["steps"]
    assert [item["value"] for item in conflicted["conflicts"]["minutes"]] == ["3", "5"]
    assert client.get(endpoint).json()["assessment"]["value"] is None
    draft = client.get(endpoint + "/brief").text
    assert "assessment draft" in draft
    assert "42 staff hours" not in draft

    response = client.post(endpoint + "/evidence", json={
        "source": "Unverified resolution", "minutes": 5, "resolve_conflicts": True,
    })
    assert response.status_code == 422

    add_evidence(client, source="Analyst verified clinic study", minutes=5,
                 integration_confirmed=True, resolve_conflicts=True, verified=True)
    calls = {"compare": 0, "value": 0}

    def compare(case):
        calls["compare"] += 1
        return compare_options(case)

    def failing_value(case):
        calls["value"] += 1
        if calls["value"] == 1:
            raise TimeoutError
        return {"revision": case["revision"] - 1}  # Partial response from an old revision.

    client = TestClient(create_app(Store(path), Agent(), AssessmentTools({
        "compare_options": compare, "model_value": failing_value,
    })))
    failed = client.post(endpoint + "/agent", json={}).json()
    assert failed["status"] == "tool_error"
    assert failed["retry_from"] == "model_value"
    assert failed["steps"] == ["check_readiness", "compare_options"]
    assert calls == {"compare": 1, "value": 3}
    assert client.get(endpoint + "/brief").status_code == 409

    restarted = TestClient(create_app(Store(path), Agent(), AssessmentTools({"compare_options": compare})))
    complete = restarted.post(endpoint + "/agent", json={}).json()
    assert complete["status"] == "brief_ready"
    assert complete["replanned_from_revision"] == 4
    assert complete["value"]["monthly_hours"]["base"] == 17.5
    assert complete["conflicts"] == {}
    assert "17.5 staff hours" in complete["brief"]
    assert calls["compare"] == 1
    assert len(restarted.get(endpoint).json()["evidence"]) == 5
    assert restarted.get(endpoint + "/brief").status_code == 200


def test_partial_result_recovers_automatically(tmp_path):
    attempts = []

    def value(case):
        attempts.append(case["revision"])
        return {} if len(attempts) == 1 else model_value(case)

    client = TestClient(create_app(Store(tmp_path / "transient.sqlite3"), Agent(),
                                   AssessmentTools({"model_value": value})))
    case = client.post("/api/cases", json={
        "request": "Sort documents", "owner": "Intake", "scenario": "classification",
    }).json()
    result = client.post("/api/cases/" + case["id"] + "/agent", json={}).json()
    assert result["status"] == "brief_ready"
    assert attempts == [1, 1]
