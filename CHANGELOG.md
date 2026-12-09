# Changelog

## Document evidence retrieval

- Added a synthetic referral document library, passage chunking, hybrid retrieval, reranking, and citation-grounded excerpts.
- Added a search branch to the web agent and a retrieval tool for MCP hosts. Research leaves the case and any pending human review intact.
- Added optional neural embeddings and tests for source citations, disagreement detection, abstention, and index reuse.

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
