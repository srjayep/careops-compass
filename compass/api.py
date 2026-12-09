from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from .agent import Agent, AgentInput
from .brief import make_brief
from .domain import Evidence, Intake
from .store import Store
from .retrieval import EvidenceLibrary
from .workflow import AssessmentWorkflow


def create_app(store=None, agent=None, tools=None):
    store = store if store is not None else Store()
    agent = agent if agent is not None else Agent.from_environment()
    library = EvidenceLibrary(store.path.with_suffix(".retrieval.sqlite3"))
    workflow = AssessmentWorkflow(agent, store.path.with_suffix(".checkpoints.sqlite3"),
                                  tools=tools, library=library)
    app = FastAPI(title="CareOps Compass")

    @app.exception_handler(KeyError)
    async def missing_case(request: Request, error: KeyError):
        return JSONResponse({"detail": "Assessment not found."}, status_code=404)

    @app.get("/healthz")
    def health():
        return {"status": "ok"}

    @app.get("/api/cases")
    def list_cases():
        return store.list()

    @app.post("/api/cases", status_code=201)
    def create_case(intake: Intake):
        return store.create(intake)

    @app.get("/api/cases/{case_id}")
    def get_case(case_id: str):
        return store.get(case_id)

    @app.post("/api/cases/{case_id}/evidence", status_code=201)
    def record_evidence(case_id: str, evidence: Evidence):
        try:
            return store.add(case_id, evidence)
        except ValueError as error:
            raise HTTPException(422, detail=str(error)) from error

    @app.get("/api/cases/{case_id}/agent")
    def get_agent_run(case_id: str):
        return store.latest_run(case_id)

    @app.post("/api/cases/{case_id}/agent")
    def run_agent(case_id: str, turn: AgentInput):
        if turn.research and not turn.message:
            raise HTTPException(422, detail="Enter a question to search the evidence library.")
        result = workflow.run(store.get(case_id), turn.message, research=turn.research)
        if turn.research:
            return result
        if not store.save_run(case_id, result):
            raise HTTPException(409, detail="Evidence changed during this run. Run the agent again.")
        return result

    @app.get("/api/cases/{case_id}/brief", response_class=PlainTextResponse)
    def brief(case_id: str):
        case = store.get(case_id)
        run = store.latest_run(case_id)
        if run and run["revision"] == case["revision"] and run["status"] == "tool_error":
            raise HTTPException(409, detail="Retry the failed assessment step before exporting the brief.")
        return PlainTextResponse(make_brief(case), headers={
            "Content-Disposition": f'attachment; filename="careops-{case_id}-r{case["revision"]}.md"'
        })

    app.mount("/", StaticFiles(directory=Path(__file__).with_name("web"), html=True), name="web")
    return app
