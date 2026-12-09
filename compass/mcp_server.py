import json
from typing import Any

from mcp.server.fastmcp import FastMCP

from .brief import make_brief
from .context import planning_context
from .domain import Evidence, Intake, Label
from .retrieval import EvidenceLibrary
from .store import Store


def create_server(store):
    library = EvidenceLibrary(store.path.with_suffix(".retrieval.sqlite3"))
    server = FastMCP(
        "CareOps Compass",
        instructions=(
            "Use synthetic administrative workflow data. Start or resume an assessment, "
            "then ask the requester for evidence indicated by check_readiness. "
            "Record the evidence with its source and verification status. "
            "Use tool results for calculations, option comparisons and decision briefs."
        ),
    )

    @server.resource("careops://cases/{case_id}/context")
    def assessment_context(case_id: str) -> str:
        """Read bounded case context, recent outcomes, and relevant synthetic citations."""
        return json.dumps(planning_context(store.get(case_id), library, store.case_memory(case_id)))

    @server.tool()
    def create_assessment(intake: Intake) -> dict[str, Any]:
        """Start an assessment. Pick a synthetic scenario or provide an original request."""
        return store.create(intake)

    @server.tool()
    def list_assessments() -> list[dict[str, Any]]:
        """Find saved assessments by request and owner."""
        return [{key: case[key] for key in ("id", "request", "owner", "revision")} for case in store.list()]

    @server.tool()
    def record_evidence(case_id: str, evidence: Evidence) -> dict[str, Any]:
        """Save facts or assumptions supplied by the requester and return the revised assessment."""
        return store.add(case_id, evidence)

    @server.tool()
    def check_readiness(case_id: str) -> dict[str, Any]:
        """Get the assessment status, missing evidence, sources and next question."""
        assessment = store.get(case_id)["assessment"]
        return {key: assessment[key] for key in ("status", "gaps", "sources", "next_question", "conflicts")}

    @server.tool()
    def compare_options(case_id: str) -> dict[str, Any]:
        """Compare interventions and identify the next action justified by the evidence."""
        assessment = store.get(case_id)["assessment"]
        return {key: assessment[key] for key in ("options", "recommendation", "gaps")}

    @server.tool()
    def model_value(case_id: str) -> dict[str, Any]:
        """Calculate low, base and high monthly staff capacity using saved inputs."""
        assessment = store.get(case_id)["assessment"]
        return {"value": assessment["value"], "sources": assessment["sources"]}

    @server.tool()
    def retrieve_evidence(question: Label) -> dict[str, Any]:
        """Find cited excerpts and conflicting estimates in the synthetic referral document library."""
        return library.answer(question)

    @server.tool()
    def generate_decision_brief(case_id: str) -> str:
        """Generate a Markdown brief tied to the current assessment revision."""
        return make_brief(store.get(case_id))

    return server


def main():
    create_server(Store()).run(transport="stdio")


if __name__ == "__main__":
    main()
