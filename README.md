# CareOps Compass

*The AI investment advisor for health systems*

[Changelog](CHANGELOG.md)

CareOps Compass is a synthetic-data assessment workspace and MCP agent for healthcare administrative automation. It gathers evidence, compares interventions, estimates monthly staff capacity, and exports a decision brief.

## What healthcare teams can do with Compass

- **Find evidence for the business case.** Ask a question in plain language and see relevant excerpts from the demo’s referral policy, clinic capacity report, and time studies. Each excerpt identifies the document and section so reviewers can check it before using it.
- **Compare options before committing to a pilot.** See how process changes, rules-based automation, and AI compare against the same operational problem, and see the potential staff capacity modeled from the available evidence.
- **Keep the business case current as plans change.** If only one clinic can participate, Compass recalculates the estimate for that clinic and flags what IT needs to confirm before the team relies on the new numbers.
- **Give reviewers control over disputed figures.** If two studies disagree, Compass shows both sources and pauses the estimate until someone verifies which figures apply. Staff also review and save any evidence Compass pulls from their notes.
- **Pick up where the team left off.** Assessments retain their progress between reviews. When an assessment step fails, Compass retries it, keeps completed work, and holds the decision brief until that step succeeds.

## Use case: Reduce specialty referral delays

![Illustrated referral use case showing incomplete referrals, three options, a one-clinic pilot, and a six-week review](docs/referral-use-case.png)

Imagine your doctor sends you to a specialist. The specialist’s office needs your test results before it can book the appointment. If those results are missing, a staff member has to call your doctor’s office for them. When that happens to a lot of referrals, they pile up, and patients wait longer. **That pile is the referral backlog.**

A hospital manager asks, **“Can AI help us clear this backlog?”** CareOps Compass helps the team figure out where the delay happens. In this example, the biggest delay comes from missing paperwork, so it recommends trying a form that prompts doctors’ offices to include everything the first time.

- **Problem.** A regional health system asks whether AI could reduce its referral backlog. In this synthetic scenario, missing information causes the most rework.
- **Assessment.** Compass asks for workflow evidence and compares a structured intake form, rules-based routing, and AI document classification. It recommends piloting the intake form because it addresses missing information at the source.
- **Modeled value.** The estimate drops from 42 to 10.5 staff hours per month when IT narrows the pilot from 2,000 to 500 monthly referrals. The estimate represents potential staff capacity.
- **Pilot decision.** Patient Access runs a six-week pilot and compares referral completeness, follow-up time, scheduling readiness, and exceptions with the baseline before leadership decides whether to expand.

## Run the workspace

```sh
python -m venv .venv
. .venv/bin/activate
pip install '.[test]'
uvicorn compass.api:create_app --factory --port 3000
```

Open http://127.0.0.1:3000. The web app runs its own assessment agent. It checks readiness, compares options, models staff capacity, and either asks for evidence or prepares a decision brief. Each completed turn is saved against the case revision. An MCP-compatible host can also use the same assessment engine.

### Run the agent

The default synthetic mode runs locally without credentials. To enable the two-model agent, set `OPENAI_API_KEY` in the server environment before starting Uvicorn.

| Role | Default model | Configuration |
|---|---|---|
| LLM planner | `gpt-4.1` | `CAREOPS_MODEL` |
| Small-model evidence extractor | `gpt-4.1-nano` | `CAREOPS_SLM_MODEL` |

The planner selects the next eligible assessment tool. The extractor receives only the synthetic evidence note and field schema and proposes fields for review. The browser records which model role was used for each applicable step. Both models use the OpenAI Responses API and require JSON output. Use synthetic data only in this demo.

The agent can select only eligible assessment tools. Calculations and recommendations come from the assessment service. Evidence extracted from a note is a proposal. The user reviews the fields, adds a source, and saves the evidence before the agent resumes on the new revision.

### Stateful agent workflow

The web agent uses a LangGraph graph with named nodes for readiness, extraction, planning, comparison, value modeling, brief generation, and human review.

- **Checkpoints and resumption.** LangGraph writes a SQLite checkpoint after each completed step. The checkpoint database sits beside `CAREOPS_DB` with a `.checkpoints.sqlite3` suffix. Keep both files on the same persistent volume. A case paused for evidence can resume after an app restart.
- **Branching and review.** The graph pauses when it needs evidence or when a proposal needs human confirmation. Saving evidence advances the case revision. The next agent turn evaluates that new revision and prepares a brief if the case is ready.
- **Retries and repair.** Transient model requests get up to three attempts with backoff. Invalid tool selections or evidence fields get one validation-feedback pass per attempt. When a model step still fails, rerunning the same turn can resume from that checkpoint. Only a human can save proposed evidence.

### Walk through the referral case

1. Create a **Referral intake** assessment. The synthetic audit starts with 2,000 referrals per month, 60% eligibility, and 70% expected adoption.
2. Enter **We found 3 minutes saved per referral** as the agent’s evidence note and select **Run agent**. Review the proposed evidence, add **Synthetic time study** as its source, and save. The estimate becomes **42 staff hours per month** at base adoption, with a range of **33–51** hours. The recommendation is to pilot a structured intake form.
3. Add a verified **Synthetic single-clinic count** of **500 monthly cases**. The base estimate becomes **10.5 hours** and the brief advances to revision 3.
4. Record a verified integration confirmation for the new clinic scope, then download the brief. The document classification scenario demonstrates an AI-assisted recommendation. Scheduling discovery demonstrates a request for more evidence.

### Review and trace an assessment

Compass carries forward the case status and recent outcomes so reviewers can pick up where they left off. The planner selects up to three useful document excerpts and uses a 4 KiB context budget. It uses recent outcome summaries in place of replaying prior notes. MCP hosts can read the same bounded context at `careops://cases/{case_id}/context`.

When Compass needs human input, the assessment identifies the role that should review it. Tool or model failures that exhaust retries are handed back to the workflow operator. The case audit at `GET /api/cases/{case_id}/audit` records evidence changes and agent outcomes. Its traces record step duration, failure types, prompt template names, input sizes, and citation counts without copying prompts, evidence notes, or excerpts into the trace. `GET /api/cases/{case_id}/telemetry` compares the most recent ten runs with the preceding ten for failures, latency, and searches with citations.

The CI evaluation gate exercises synthetic cases for retrieval grounding, evidence conflicts, restart and retry behavior, review routing, identifier screening, and context limits. The traces and recent-window comparison support local diagnosis. Production alerting, live-model drift evaluation, authenticated reviewer identities, and regulated audit retention remain outside the demo.

Use synthetic operational data only. The intake guard screens for common identifier patterns such as medical record numbers, labeled birth dates, phone numbers, and email addresses. It is a limited input check. This repository has no PHI production environment or HIPAA compliance validation.

### Search the synthetic evidence library

Before proposing a pilot, use the library to check what the referral policy requires, how many referrals the clinic handles, and which time study supports the expected staff savings. When two studies give different figures, Compass shows both so the team can decide which applies to its clinic.

In an assessment, enter a question in **Evidence note or question** and choose **Search evidence library**. Try **“Which study estimates minutes saved per adopted referral?”** Compass cites the network and clinic studies and flags their conflicting **3-minute** and **5-minute** estimates. Search results are separate from saved assessment evidence. A reviewer still chooses what to record.

The retrieval workflow sections the bundled Markdown documents into overlapping passages, indexes keyword matches in SQLite FTS5, stores passage embeddings, and combines both rankings. It reranks the candidates using passage relevance and returns short source excerpts with document, section, and passage citations. The answer is extractive and flags disagreements that appear in the retrieved passages.

The default offline search uses feature-hashed vectors and a small referral vocabulary. To use neural embeddings, set `CAREOPS_EMBEDDING_MODEL=text-embedding-3-small` and `OPENAI_API_KEY` before starting the server. The synthetic collection is indexed in the SQLite file next to `CAREOPS_DB` with a `.retrieval.sqlite3` suffix. Search is also available through the MCP `retrieve_evidence` tool.

### Try the recovery scenario

1. Complete the referral case at **2,000 monthly referrals** and **3 minutes saved per adopted case**. Compass estimates **42 staff hours per month**.
2. Record a verified late clinic count of **500 monthly referrals**. Compass invalidates the prior integration confirmation and marks the revised **10.5 hours** as provisional.
3. Record a second time study reporting **5 minutes**. Compass shows both sources, withdraws the calculated estimate, and pauses before issuing a decision brief.
4. Enter the applicable **5-minute** result and source, select **Verified against source** and **Use these verified values to resolve conflicts**, and confirm integration for the narrowed clinic scope. Compass resumes and estimates **17.5 staff hours per month**.

The reliability tests inject a timeout and a stale, incomplete result into the value tool after comparison succeeds. The agent retries the failed step, preserves the completed comparison, and blocks decision-brief export if the step still fails. A rerun after recovery resumes from the failed step while the case revision is unchanged. The demo uses local calculation tools. Fault injection exercises the adapter contract without a live health-system integration.

## Use an MCP host

After installation, configure your host using this example. Substitute absolute paths for the checkout and database.

```json
{
  "mcpServers": {
    "careops-compass": {
      "command": "/path/to/careops-compass/.venv/bin/careops-mcp",
      "env": {"CAREOPS_DB": "/path/to/careops-compass/careops.sqlite3"}
    }
  }
}
```

Use the same absolute `CAREOPS_DB` for the web process to share assessments. In your host, ask: “Start the synthetic referral assessment for Patient Access. Use your tools to show the missing evidence, then ask me for it.” Reply with the synthetic time study and ask the agent to calculate the value and generate a brief.

The tools create and list assessments, record evidence, check readiness, compare options, calculate value, and generate briefs. The host chooses tool calls. Calculations and recommendations are computed by the app from saved evidence.

## Container and verification

```sh
docker build -t careops-compass .
docker run --rm -p 127.0.0.1:3000:3000 -v careops-data:/data careops-compass
python -m pytest -q
```

The current container is a single-instance demo with SQLite. Use synthetic data only and keep it behind trusted access. See [the production plan](docs/production.md) for the infrastructure and launch criteria for a customer pilot.
