# Changelog

## Case memory, oversight, and evaluation

- The planner uses recent case outcomes and short, cited evidence excerpts within a bounded context. MCP clients can read that context directly.
- Case audit and telemetry records show completed steps, failures, latency, and citation counts without duplicating notes or source excerpts. The app identifies who should review a blocked assessment.
- Added an automated synthetic evaluation gate and screening for common identifier patterns. Production PHI handling and compliance validation remain outside the demo.

## Search and verify pilot evidence

[Commit `a3fd643`](https://github.com/srjayep/careops-compass/commit/a3fd64362ce57863eadb0e2e1899dafa367fc6f2)

- Ask plain-language questions about pilot requirements, clinic capacity, and expected staff time savings. Compass returns relevant excerpts from synthetic policies and reports with the document and section cited.
- See when sources disagree. In the referral demo, Compass surfaces both the network’s 3-minute estimate and the clinic’s 5-minute estimate so a reviewer can choose the figure that applies.
- Research a question while an assessment is awaiting review. Search leaves the saved case and pending review intact, and a person decides what to record as evidence.
- The library is available in the web app and through MCP. The demo runs offline, with optional neural search. All 16 tests passed, including citations, conflicting estimates, and searches with no supporting evidence. Neural search was tested with mocked responses.

## Assessment recovery and replanning

[Commit `693ff94`](https://github.com/srjayep/careops-compass/commit/693ff944658fe482929c750e7b37c724e7605b93)

- A change in referral volume invalidates the previous integration confirmation. Compass recalculates staff capacity and marks the estimate provisional until integration is confirmed for the new scope.
- Conflicting evidence appears with both values and their sources. Compass withholds estimates that depend on disputed inputs until a reviewer confirms which verified evidence applies.
- Assessment tools retry timeouts and incomplete or stale responses. If a tool still fails, Compass preserves completed steps, blocks decision-brief export, and resumes from the failed step on the same case revision.
- The README documents the synthetic recovery scenario. Tests cover a late scope change, conflicting time studies, a partial tool failure, and successful resumption. All 13 tests passed. Live health-system integrations were outside the test scope.

## Durable LangGraph workflow

[Commit `cd97f25`](https://github.com/srjayep/careops-compass/commit/cd97f257f7e5ec4f22766da93a636fddaa85b9c2)

- Separated readiness checks, evidence extraction, planning, comparison, value calculation, and brief generation into LangGraph steps.
- Added SQLite checkpoints and human review pauses. The agent can resume after an app restart and reevaluate the case after a reviewer saves evidence.
- Added up to three attempts with backoff for transient model failures and a bounded repair pass for invalid tool choices or evidence fields.
- All 11 tests passed, including restart recovery and repair of invalid model responses. Tests used simulated model responses.
