# Customer pilot infrastructure

The demo implements CC-01 through CC-06. The container, health check and CI are starting points for the pilot infrastructure. This release uses a single shared SQLite database and has no customer authentication.

| Backlog | Build for the pilot | Release verification |
|---|---|---|
| CC-07–08 | Version-specific approvals, reviewer assignments and portfolio queue | Updating material evidence invalidates approval of the current version and preserves history. |
| CC-09 / INF-04 | Enterprise OIDC, roles, case membership, tenant-scoped Postgres and private object storage | Cross-tenant denial verified through API calls, tool calls, object retrieval and jobs. |
| CC-10 / INF-05 | Validated uploads, bounded extraction, evidence citations and retention controls | Adversarial file content cannot trigger tools or read records. Deletion covers original and derived data. |
| CC-11 | Customer-configurable intake and rubric | Five aggregate-data assessments complete one existing prioritization cycle. |
| INF-01–02 | Managed container API and workers, managed Postgres, queue, infrastructure as code | Upgrade, retry and recovery rehearsals preserve case revision and evidence. |
| INF-03 | Model gateway, versioned prompts, structured outputs and tenant limits | Model outage preserves in-progress work. Deterministic tools remain available. |
| INF-06–07 | Run telemetry, budget limits, regression evaluations, CI/CD and rollback | Staging verifies safety, calculation and citation behavior before release. |
| INF-08 | Independent API and worker scaling, backups and restore drills | Representative load, concurrency, outage and recovery tests meet the pilot's agreed targets. |

Run the API and workers independently. Persist the run and step before enqueueing work via a transactional outbox. Validate tool inputs and authorize each tool call using the server-side request identity. Process queued jobs with tenant context and idempotency keys. Store approvals against immutable brief versions. Use production CI credentials scoped to the deployment environment and keep customer payloads out of routine telemetry.

Start with aggregate operational data. Direct EHR connections and individually identifiable data require a separately scoped integration and customer review. Expand into realized-value tracking, portfolio prioritization, vendor assessment, and integrations after the pilot.
