import asyncio
import os
import sys

from fastapi.testclient import TestClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from compass.api import create_app
from compass.brief import plain_markdown
from compass.store import Store


def test_referral_workflow(tmp_path):
    db = tmp_path / "test.sqlite3"
    client = TestClient(create_app(Store(db)))
    assert client.get("/").status_code == 200
    response = client.post("/api/cases", json={
        "request": "Reduce the referral backlog", "owner": "Patient Access", "scenario": "referral",
    })
    assert response.status_code == 201
    case = response.json()
    assert case["assessment"]["value"] is None
    assert "minutes saved" in case["assessment"]["next_question"]
    path = "/api/cases/" + case["id"]
    response = client.post(path + "/evidence", json={
        "minutes": 3, "source": "Synthetic time study", "verified": True,
    })
    assert response.status_code == 201
    case = response.json()
    assert case["assessment"]["value"]["monthly_hours"] == {"low": 33, "base": 42, "high": 51}
    assert case["assessment"]["recommendation"] == "Pilot structured intake form."
    assert "Synthetic time study" in client.get(path + "/brief").text
    assert "r2.md" in client.get(path + "/brief").headers["Content-Disposition"]
    response = client.post(path + "/evidence", json={
        "volume": 500, "source": "Synthetic single-clinic count", "verified": True,
    })
    assert response.json()["assessment"]["value"]["monthly_hours"]["base"] == 10.5
    resumed = TestClient(create_app(Store(db))).get(path).json()
    assert resumed["revision"] == 3


def test_other_scenarios_and_invalid_updates(tmp_path):
    client = TestClient(create_app(Store(tmp_path / "test.sqlite3")))
    for scenario, recommendation in [
        ("classification", "Pilot ai-assisted document classification."),
        ("discovery", "Gather more evidence."),
    ]:
        case = client.post("/api/cases", json={
            "request": "Reduce processing time", "owner": "Operations", "scenario": scenario,
        }).json()
        assert case["assessment"]["recommendation"].casefold() == recommendation.casefold()
        path = "/api/cases/" + case["id"]
        for payload in [{"eligible": 101}, {"volume": 7.5}, {"minutes": "NaN"}, {}]:
            response = client.post(path + "/evidence", json={"source": "Synthetic", **payload})
            assert response.status_code == 422
        assert client.get(path).json()["revision"] == 1
    assert client.get("/api/cases/missing").status_code == 404
    assert plain_markdown("<script>") == r"\<script\>"


def test_mcp_stdio(tmp_path):
    async def exercise():
        params = StdioServerParameters(
            command=sys.executable, args=["-m", "compass.mcp_server"],
            env={**os.environ, "CAREOPS_DB": str(tmp_path / "mcp.sqlite3")},
        )
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                tools = {tool.name for tool in (await session.list_tools()).tools}
                assert len(tools) == 8
                assert "retrieve_evidence" in tools
                created = await session.call_tool("create_assessment", {"intake": {
                    "request": "Reduce the referral backlog", "owner": "Patient Access", "scenario": "referral",
                }})
                assert not created.isError
                case_id = created.structuredContent["id"]
                from pydantic import AnyUrl

                context = await session.read_resource(AnyUrl(f"careops://cases/{case_id}/context"))
                assert "document_evidence" in context.contents[0].text
                assert "referral-policy" in context.contents[0].text
                readiness = await session.call_tool("check_readiness", {"case_id": case_id})
                assert "minutes saved" in readiness.structuredContent["next_question"]
                updated = await session.call_tool("record_evidence", {
                    "case_id": case_id, "evidence": {"minutes": 3, "source": "Synthetic time study"},
                })
                assert not updated.isError
                value = await session.call_tool("model_value", {"case_id": case_id})
                assert value.structuredContent["value"]["monthly_hours"]["base"] == 42
                brief = await session.call_tool("generate_decision_brief", {"case_id": case_id})
                assert not brief.isError
                assert "Pilot structured intake form." in brief.content[0].text

    asyncio.run(exercise())
