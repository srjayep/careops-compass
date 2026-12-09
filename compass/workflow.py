"""Durable orchestration for the assessment agent."""

import json
from threading import Lock
from typing import Any, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, RetryPolicy, interrupt

from .agent import ModelUnavailable, RetryableModelError, TOOLS
from .assessment_tools import AssessmentTools, ToolUnavailable
from .brief import make_brief
from .context import MAX_CONTEXT_BYTES, planning_context
from .telemetry import Trace

MODEL_RETRY = RetryPolicy(
    initial_interval=0.1, max_attempts=3, retry_on=RetryableModelError,
)


TOOL_RETRY = RetryPolicy(initial_interval=0.1, max_attempts=3, retry_on=ToolUnavailable)


class AssessmentState(TypedDict):
    case: dict[str, Any]
    result: dict[str, Any]
    first_tool: str


def update_result(state, *, step=None, **changes):
    result = state["result"]
    steps = [*result["steps"], step] if step else result["steps"]
    return {"result": {**result, **changes, "steps": steps}}


def build_graph(agent, checkpointer, tools, library, memory, trace):
    def check_readiness(state):
        assessment = state["case"]["assessment"]
        if assessment["conflicts"]:
            objective = "Resolve conflicting evidence before recalculating value."
        elif assessment["gaps"]:
            objective = "Check the available evidence and identify the next missing input."
        else:
            objective = "Compare options and calculate value for the current pilot scope."
        return update_result(state, step="check_readiness", objective=objective,
                             conflicts=assessment["conflicts"])

    def retrieve_evidence(state):
        result = state["result"]
        findings = library.answer(result["note"])
        return update_result(state, step="retrieve_evidence", research=findings,
                             status="research_ready", message=findings["message"],
                             objective="Find supporting evidence and surface disagreements for review.")

    def extract_evidence(state):
        note = state["result"]["note"]
        fields = trace.call("evidence_extraction_model", agent.extract_fields, note,
                            metadata={"prompt_template": "evidence-v1", "input_bytes": len(note.encode())})
        proposal = agent.validate_proposal(fields)
        # A valid empty object means the note contained no supported facts.
        if agent.extractor and fields != {} and not proposal:
            fields = trace.call("evidence_extraction_repair", agent.extract_fields, note, (
                "The prior evidence object failed validation. Return supported fields with valid "
                "types and ranges, or an empty evidence object if the note is unclear."
            ))
            proposal = agent.validate_proposal(fields)
        roles = {"extract_evidence": "extractor"} if agent.extractor else {}
        return update_result(state, step="extract_evidence", proposal=proposal, model_roles=roles)

    def review_evidence(state):
        if state["result"]["proposal"]:
            status = "review_evidence"
            message = "Review the proposed evidence, add its source, and save it to continue."
        else:
            status = "awaiting_evidence"
            message = "I couldn’t identify a specific measurement. " + state["case"]["assessment"]["next_question"]
        return update_result(state, status=status, message=message,
                             escalation={"role": "assessment reviewer", "reason": status})

    def plan(state):
        if not agent.planner:
            return {"first_tool": "compare_options"}
        permitted = {name: TOOLS[name] for name in ("compare_options", "model_value")}
        def context_with(sources):
            return planning_context(state["case"], sources, memory, allowed=permitted,
                                    steps=state["result"]["steps"])

        try:
            context = trace.call("assemble_context", context_with, library)
        except ToolUnavailable:
            context = context_with(None)

        def choose(context):
            return trace.call("planner_model", agent.planner, context, metadata={
                "prompt_template": "assessment-planner-v2",
                "input_bytes": len(json.dumps(context).encode()),
                "citation_count": len(context["document_evidence"]),
            })

        decision = choose(context)
        tool = decision.get("tool")
        if tool not in tuple(permitted):
            feedback = "Choose an exact allowed tool name. The previous selection was unavailable."
            repair = {**context, "validation_feedback": feedback}
            while len(json.dumps(repair).encode()) > MAX_CONTEXT_BYTES and repair["document_evidence"]:
                repair["document_evidence"] = repair["document_evidence"][:-1]
            decision = choose(repair)
            tool = decision.get("tool")
        if tool not in tuple(permitted):
            raise ModelUnavailable("The model requested a step outside the assessment workflow.")
        return {"first_tool": tool, **update_result(state, model_roles={tool: "planner"})}

    def compare_options(state):
        return update_result(state, step="compare_options", **tools.run("compare_options", state["case"]))

    def model_value(state):
        return update_result(state, step="model_value", **tools.run("model_value", state["case"]))

    def request_evidence(state):
        return update_result(state, status="awaiting_evidence",
                             escalation={"role": "assessment reviewer", "reason": "evidence_required"},
                             message=state["case"]["assessment"]["next_question"])

    def generate_brief(state):
        return update_result(state, step="generate_brief", status="brief_ready",
                             brief=make_brief(state["case"]),
                             message=state["case"]["assessment"]["recommendation"])

    def next_after_analysis(state, remaining_tool):
        if remaining_tool not in state["result"]["steps"]:
            return remaining_tool
        return "request_evidence" if state["case"]["assessment"]["gaps"] else "generate_brief"

    def wait_for_human(state):
        result = state["result"]
        return interrupt({"status": result["status"], "message": result["message"]})

    graph = StateGraph(AssessmentState)
    graph.add_node("check_readiness", trace.wrap(check_readiness))
    graph.add_node("retrieve_evidence", trace.wrap(retrieve_evidence), retry_policy=TOOL_RETRY)
    graph.add_node("extract_evidence", trace.wrap(extract_evidence), retry_policy=MODEL_RETRY)
    graph.add_node("review_evidence", trace.wrap(review_evidence))
    graph.add_node("plan", trace.wrap(plan), retry_policy=MODEL_RETRY)
    graph.add_node("compare_options", trace.wrap(compare_options), retry_policy=TOOL_RETRY)
    graph.add_node("model_value", trace.wrap(model_value), retry_policy=TOOL_RETRY)
    graph.add_node("request_evidence", trace.wrap(request_evidence))
    graph.add_node("generate_brief", trace.wrap(generate_brief))
    graph.add_node("wait_for_human", trace.wrap(wait_for_human))
    graph.add_edge(START, "check_readiness")
    def next_after_readiness(state):
        if state["result"].get("research_requested"):
            return "retrieve_evidence"
        if state["result"]["note"]:
            return "extract_evidence"
        return "request_evidence" if state["result"]["conflicts"] else "plan"

    graph.add_conditional_edges("check_readiness", next_after_readiness,
                                ["retrieve_evidence", "extract_evidence", "request_evidence", "plan"])
    graph.add_edge("retrieve_evidence", END)
    graph.add_edge("extract_evidence", "review_evidence")
    graph.add_edge("review_evidence", "wait_for_human")
    graph.add_conditional_edges("plan", lambda s: s["first_tool"], ["compare_options", "model_value"])
    graph.add_conditional_edges("compare_options", lambda s: next_after_analysis(s, "model_value"),
                                ["model_value", "request_evidence", "generate_brief"])
    graph.add_conditional_edges("model_value", lambda s: next_after_analysis(s, "compare_options"),
                                ["compare_options", "request_evidence", "generate_brief"])
    graph.add_edge("request_evidence", "wait_for_human")
    graph.add_edge("generate_brief", END)
    graph.add_edge("wait_for_human", "check_readiness")
    return graph.compile(checkpointer=checkpointer)


class AssessmentWorkflow:
    def __init__(self, agent, checkpoint_path, tools=None, library=None):
        self.agent = agent
        self.library = library
        self.tools = tools if tools is not None else AssessmentTools()
        self.checkpoint_path = checkpoint_path
        self.locks = [Lock() for _ in range(32)]

    def run(self, case, note=None, research=False, *, memory=(), trace=None):
        trace = trace if trace is not None else Trace()
        thread_id = case["id"] + (":research" if research else "")
        config = {"configurable": {"thread_id": thread_id}}
        initial = {
            "case": case, "first_tool": "",
            "result": {
                "revision": case["revision"], "mode": "model" if self.agent.planner or self.agent.extractor else "demo",
                "steps": [], "model_roles": {}, "proposal": None, "brief": None, "note": note,
                "research_requested": research,
            },
        }
        with self.locks[hash(thread_id) % len(self.locks)], SqliteSaver.from_conn_string(
            str(self.checkpoint_path)
        ) as saver:
            graph = build_graph(self.agent, saver, self.tools, self.library, memory, trace)
            checkpoint = graph.get_state(config)
            previous = checkpoint.values.get("result", {})
            previous_revision = previous.get("revision")
            if previous_revision is not None and previous_revision != case["revision"]:
                initial["result"]["replanned_from_revision"] = previous_revision
            same_assessment = (
                previous_revision == case["revision"]
                and checkpoint.values.get("case", {}).get("assessment") == case["assessment"]
            )
            same_input = same_assessment and previous.get("note") == note
            if checkpoint.interrupts:
                if same_assessment and (note is None or same_input):
                    return previous
                incoming = Command(resume=initial)
            else:
                incoming = None if checkpoint.next and same_input else initial
            try:
                return graph.invoke(incoming, config, durability="sync")["result"]
            except (ModelUnavailable, ToolUnavailable) as error:
                # The checkpoint stays at the failing node so a rerun can retry that node.
                pending = graph.get_state(config)
                saved = pending.values.get("result", initial["result"])
                status = "tool_error" if isinstance(error, ToolUnavailable) else "model_error"
                return {**saved, "status": status, "message": str(error),
                        "retry_from": pending.next[0] if pending.next else None,
                        "escalation": {"role": "workflow operator", "reason": status}}
