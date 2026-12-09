import io
import json

from fastapi.testclient import TestClient

from compass.agent import Agent
from compass.api import create_app
from compass.retrieval import EvidenceLibrary
from compass.store import Store


def test_hybrid_retrieval_cites_sources_and_preserves_conflicting_estimates(tmp_path):
    library = EvidenceLibrary(tmp_path / "research.sqlite3")
    result = library.answer("Which study estimates minutes saved per adopted referral?")
    assert set(result["conflicting_estimates"]) == {"3", "5"}
    assert "disagree" in result["message"]
    cites = {cite["id"]: cite for cite in result["citations"]}
    for estimate, ids in result["conflicting_estimates"].items():
        for citation_id in ids:
            assert f"{estimate} minutes saved" in cites[citation_id]["excerpt"]
            assert cites[citation_id]["document"].endswith(".md")
    assert library.answer("What determines photosynthesis in orchids?")["citations"] == []
    assert library.answer("Which study estimates minutes saved per adopted referral?") == result


def test_agent_research_keeps_review_checkpoint_and_evidence_intact(tmp_path):
    client = TestClient(create_app(Store(tmp_path / "cases.sqlite3"), Agent()))
    case = client.post("/api/cases", json={
        "request": "Reduce referral backlog", "owner": "Intake", "scenario": "referral",
    }).json()
    path = "/api/cases/" + case["id"]
    proposal = client.post(path + "/agent", json={"message": "3 minutes saved"}).json()
    assert proposal["status"] == "review_evidence"
    research = client.post(path + "/agent", json={
        "message": "What is the one-clinic pilot scope and integration status?",
        "research": True,
    }).json()
    assert research["status"] == "research_ready"
    assert research["steps"][-1] == "retrieve_evidence"
    excerpts = [citation["excerpt"] for citation in research["research"]["citations"]]
    assert any("500 monthly referrals" in excerpt for excerpt in excerpts)
    assert any("has not been confirmed" in excerpt for excerpt in excerpts)
    assert client.get(path + "/agent").json() == proposal
    assert client.get(path).json() == case
    assert client.post(path + "/agent", json={"research": True}).status_code == 422


def test_neural_embedding_adapter_batches_and_reuses_the_index(tmp_path, monkeypatch):
    calls = []

    def fake_urlopen(request, timeout):
        payload = json.loads(request.data)
        calls.append(payload)
        items = [{"index": i, "embedding": [1, 0]} for i in range(len(payload["input"]))]
        return io.BytesIO(json.dumps({"data": items}).encode())

    monkeypatch.setenv("OPENAI_API_KEY", "fake")
    monkeypatch.setenv("CAREOPS_EMBEDDING_MODEL", "text-embedding-3-small")
    monkeypatch.setattr("compass.retrieval.urlopen", fake_urlopen)
    library = EvidenceLibrary(tmp_path / "index.sqlite3")
    assert library.search("referral integration")
    assert library.search("referral integration")
    assert len(calls[0]["input"]) > 1
    assert [len(call["input"]) for call in calls[1:]] == [1, 1]
