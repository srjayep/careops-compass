# CareOps Compass

*The AI investment advisor for health systems*

CareOps Compass is a synthetic-data assessment workspace and MCP agent for healthcare administrative automation. It gathers evidence, compares interventions, estimates monthly staff capacity, and exports a decision brief.

## Run the workspace

```sh
python -m venv .venv
. .venv/bin/activate
pip install '.[test]'
uvicorn compass.api:create_app --factory --port 3000
```

Open http://127.0.0.1:3000. The web app uses guided intake and a deterministic assessment engine. An MCP-compatible model host supplies conversational AI through the same engine.

### Walk through the referral case

1. Create a **Referral intake** assessment. The synthetic audit starts with 2,000 referrals per month, 60% eligibility, and 70% expected adoption.
2. Add evidence from a **Synthetic time study** with **3 minutes saved**. The estimate becomes **42 staff hours per month** at base adoption, with a range of **33–51** hours. The recommendation is to pilot a structured intake form.
3. Add a verified **Synthetic single-clinic count** of **500 monthly cases**. The base estimate becomes **10.5 hours** and the brief advances to revision 3.
4. Download the brief. The document classification scenario demonstrates an AI-assisted recommendation. Scheduling discovery demonstrates a request for more evidence.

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
