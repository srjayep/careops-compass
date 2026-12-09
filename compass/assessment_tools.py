"""Read-only assessment tools with revision-scoped results."""

from collections.abc import Callable


class ToolUnavailable(Exception):
    """An assessment tool returned incomplete results or was temporarily unavailable."""


def compare_options(case):
    return {"revision": case["revision"], "options": case["assessment"]["options"]}


def model_value(case):
    return {"revision": case["revision"], "value": case["assessment"]["value"]}


DEFAULT_TOOLS = {"compare_options": compare_options, "model_value": model_value}


class AssessmentTools:
    def __init__(self, overrides: dict[str, Callable] | None = None):
        self.adapters = {**DEFAULT_TOOLS, **(overrides or {})}

    def run(self, name, case):
        # An adapter may read from an integration. Outputs must agree with the
        # authoritative assessment for this revision before they reach a brief.
        expected = DEFAULT_TOOLS[name](case)
        adapter = self.adapters[name]
        try:
            result = expected if adapter is DEFAULT_TOOLS[name] else adapter(case)
        except (TimeoutError, ConnectionError) as error:
            raise ToolUnavailable(f"{name} is temporarily unavailable.") from error
        if result != expected:
            raise ToolUnavailable(f"{name} returned incomplete, stale, or conflicting results.")
        return {key: value for key, value in result.items() if key != "revision"}
