"""Metadata-only agent traces. Prompts, excerpts, and tool payloads stay out of traces."""

from functools import wraps
from time import perf_counter

from langgraph.errors import GraphInterrupt


class Trace:
    def __init__(self):
        self.events = []

    def call(self, name, function, *args, metadata=None):
        started = perf_counter()
        status = "ok"
        details = dict(metadata or {})
        try:
            result = function(*args)
            if name == "retrieve_evidence":
                findings = result["result"]["research"]
                details["citation_count"] = len(findings["citations"])
                details["conflict"] = bool(findings["conflicting_estimates"])
            return result
        except GraphInterrupt:
            status = "paused"
            raise
        except Exception as error:
            status = "failed"
            details["error_type"] = type(error).__name__
            raise
        finally:
            self.events.append({"step": name, "status": status,
                                "latency_ms": round((perf_counter() - started) * 1000, 2), **details})

    def wrap(self, function):
        @wraps(function)
        def observed(state):
            return self.call(function.__name__, function, state)
        return observed


def summarize_events(history):
    """Compare two recent windows without treating sampling noise as a drift alert."""
    runs = [event for event in history if event["action"] in {"agent_turn", "evidence_search"}]

    def summarize(window):
        steps = [step for event in window for step in event["detail"]["trace"]]
        searches = [step for step in steps if step["step"] == "retrieve_evidence"
                    and "citation_count" in step]
        return {
            "runs": len(window),
            "failed_steps": sum(step["status"] == "failed" for step in steps),
            "mean_step_ms": round(sum(step["latency_ms"] for step in steps) / len(steps), 2) if steps else None,
            "searches": len(searches),
            "searches_with_citations": sum(step["citation_count"] > 0 for step in searches),
        }

    return {"recent": summarize(runs[:10]), "previous": summarize(runs[10:20])}
