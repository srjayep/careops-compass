"""Bounded, retrieval-aware context for planning and MCP clients."""

import json

MAX_CONTEXT_BYTES = 4096
MAX_CITATIONS = 3
RESEARCH_QUESTIONS = {
    "referral": "referral pilot integration requirements clinic volume",
    "classification": "referral document intake requirements",
    "discovery": "scheduling appointment reminders",
}


def planning_context(case, library, memory=(), *, allowed=None, steps=()):
    assessment = case["assessment"]
    context = {
        "allowed": allowed or {},
        "request": case["request"][:160],
        "revision": case["revision"],
        "readiness": {
            "gaps": assessment["gaps"][:5],
            "conflict_fields": list(assessment["conflicts"]),
            "modeled_capacity": (assessment["value"] or {}).get("monthly_hours"),
        },
        "steps": list(steps),
        "prior_turns": [],
        "document_evidence": [],
    }
    for key, items in (
        ("prior_turns", list(memory)[:3]),
        ("document_evidence", library.search(
            RESEARCH_QUESTIONS.get(case["scenario"], case["request"]), limit=MAX_CITATIONS
        ) if library else []),
    ):
        for item in items:
            context[key].append(item)
            if len(json.dumps(context).encode()) > MAX_CONTEXT_BYTES:
                context[key].pop()
    return context
