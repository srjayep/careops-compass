const byId = (id) => document.getElementById(id);
const createForm = byId("create");
const evidenceForm = byId("record");
const agentForm = byId("agent-form");
const agentRuns = new Map();
const researchRuns = new Map();
const runningAgents = new Set();
const stepNames = {
  check_readiness: "Checked readiness", extract_evidence: "Read evidence note",
  compare_options: "Compared options", model_value: "Evaluated capacity",
  generate_brief: "Generated brief",
};
const defaults = {
  referral: ["Reduce the referral backlog", "Patient Access"],
  classification: ["Reduce manual document sorting", "Central Intake"],
  discovery: ["Reduce scheduling handoffs", "Scheduling Operations"],
  "": ["", ""],
};
const metricNames = {
  volume: "Monthly cases", eligible: "Eligible share (%)", adoption: "Adoption (%)",
  minutes: "Minutes saved", sample_reviewed: "Document sample reviewed",
  integration_confirmed: "Integration confirmed", bottleneck: "Bottleneck",
};
let cases = [];
let selected = null;

async function api(path, body) {
  const response = await fetch("/api/cases" + path, body === undefined ? {} : {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body),
  });
  const result = await response.json();
  if (!response.ok) {
    const detail = Array.isArray(result.detail)
      ? result.detail.map((item) => item.loc.at(-1) + " · " + item.msg).join(" ")
      : result.detail;
    throw new Error(detail || "The assessment could not be loaded.");
  }
  return result;
}

async function action(operation, button) {
  byId("error").hidden = true;
  if (button) button.disabled = true;
  try {
    await operation();
  } catch (error) {
    byId("error").textContent = error.message;
    byId("error").hidden = false;
  } finally {
    if (button) button.disabled = false;
  }
}

function element(tag, value, className) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = value;
  if (className) node.className = className;
  return node;
}

function render() {
  byId("cases").replaceChildren(...cases.map((item) => {
    const button = element("button", item.request);
    if (item.id === selected) button.setAttribute("aria-current", "true");
    button.addEventListener("click", () => action(async () => {
      selected = item.id;
      agentForm.reset();
      evidenceForm.reset();
      byId("evidence-details").open = false;
      render();
      await loadAgent(item.id);
    }));
    return button;
  }));
  const item = cases.find((entry) => entry.id === selected);
  byId("empty").hidden = Boolean(item);
  byId("active").hidden = !item;
  if (!item) return;
  renderAgent(item);
  const assessment = item.assessment;
  byId("status").textContent = assessment.status;
  byId("request").textContent = item.request;
  byId("meta").textContent = item.owner + " · Revision " + item.revision;
  byId("brief").href = "/api/cases/" + item.id + "/brief";
  byId("recommendation").textContent = assessment.recommendation;
  byId("question").textContent = assessment.next_question;
  byId("gaps").replaceChildren(...assessment.gaps.slice(1).map((gap) => element("li", gap)));
  const value = assessment.value;
  byId("hours").replaceChildren(...(value ? Object.entries(value.monthly_hours).map(([label, hours]) => {
    const card = element("div", undefined, "card");
    card.append(element("span", label[0].toUpperCase() + label.slice(1)),
      element("strong", hours.toLocaleString() + " h"));
    return card;
  }) : [element("p", "Add a baseline and assumptions to calculate staff capacity.")]));
  byId("formula").textContent = value ? (value.provisional ? "Provisional estimate. " : "") + value.formula + ". Cash savings require separate evidence." : "";
  byId("options").replaceChildren(...assessment.options.map((option) => {
    const card = element("article", undefined, "card");
    card.append(element("strong", option.name), element("p", option.fit + " · " + option.reason),
      element("p", option.dependency));
    return card;
  }));
  byId("evidence").replaceChildren(...Object.entries(assessment.sources).map(([key, source]) =>
    element("li", metricNames[key] + " · " +
      item.evidence.find((record) => record.id === source.id).data[key] + " · " +
      source.source + (source.verified ? " (verified)" : " (unverified)"))
  ));
  for (const [key, records] of Object.entries(assessment.conflicts || {})) {
    const candidates = records.map((record) => record.value + " from " + record.source);
    byId("evidence").append(element("li", "Conflict · " + metricNames[key] + " · " + candidates.join(" / ")));
  }
}

function renderAgent(item) {
  const saved = agentRuns.get(item.id);
  const run = saved?.revision === item.revision ? saved : null;
  const running = runningAgents.has(item.id);
  for (const button of agentForm.querySelectorAll("button[type=submit]")) button.disabled = running;
  const searched = researchRuns.get(item.id);
  const research = searched?.revision === item.revision ? searched : null;
  byId("research-result").hidden = !research;
  byId("research-message").textContent = research?.message || "";
  byId("research-citations").replaceChildren(...(research?.research?.citations || []).map((citation) => {
    const entry = element("li");
    entry.append(element("strong", citation.title + " · " + citation.section + " [" + citation.id + "]"),
      element("p", citation.excerpt));
    return entry;
  }));
  byId("agent-mode").textContent = run ? (run.mode === "model" ? "Model-assisted" : "Synthetic demo mode") : "";
  byId("agent-message").textContent = running ? "Assessing the case…" : run?.message || "";
  byId("agent-steps").textContent = run?.steps.map((step) => {
    const role = run.model_roles?.[step];
    const model = {planner: "LLM planner", extractor: "small-model extractor"}[role];
    return stepNames[step] + (model ? " (" + model + ")" : "");
  }).join(" · ") || "";
  const plan = [
    run?.replanned_from_revision ? "Replanned after revision " + run.replanned_from_revision + "." : null,
    run?.objective,
    run?.escalation ? "Review needed from the " + run.escalation.role + "." : null,
  ].filter(Boolean);
  byId("agent-plan").textContent = plan.join(" ");
  byId("review-proposal").hidden = running || !run?.proposal;
}

async function loadAgent(caseId) {
  const run = await api("/" + caseId + "/agent");
  if (!runningAgents.has(caseId) && run) agentRuns.set(caseId, run);
  render();
}

async function runAgent(caseId, message = null, research = false) {
  if (runningAgents.has(caseId)) return;
  runningAgents.add(caseId);
  render();
  try {
    const run = await api("/" + caseId + "/agent", {message, research});
    (research ? researchRuns : agentRuns).set(caseId, run);
  } finally {
    runningAgents.delete(caseId);
    render();
  }
}

agentForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const note = agentForm.elements.message.value.trim();
  action(() => runAgent(selected, note || null, event.submitter?.id === "search-library"));
});

byId("review-proposal").addEventListener("click", () => {
  const proposal = agentRuns.get(selected)?.proposal;
  if (!proposal) return;
  evidenceForm.reset();
  for (const [field, value] of Object.entries(proposal)) {
    evidenceForm.elements.namedItem(field).value = String(value);
  }
  byId("evidence-details").open = true;
  evidenceForm.elements.source.focus();
});

function applyDefaults() {
  const [request, owner] = defaults[createForm.elements.scenario.value];
  createForm.elements.request.value = request;
  createForm.elements.owner.value = owner;
}

createForm.elements.scenario.addEventListener("change", applyDefaults);
createForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const payload = Object.fromEntries(new FormData(createForm));
  payload.scenario ||= null;
  action(async () => {
    const item = await api("", payload);
    cases.unshift(item);
    selected = item.id;
    byId("intake").open = false;
    agentForm.reset();
    evidenceForm.reset();
    byId("evidence-details").open = false;
    await runAgent(item.id);
  }, event.submitter);
});
evidenceForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const caseId = selected;
  const payload = {};
  for (const [key, value] of new FormData(evidenceForm)) {
    if (value === "" || ["verified", "resolve_conflicts"].includes(key)) continue;
    payload[key] = value;
    if (["sample_reviewed", "integration_confirmed"].includes(key)) payload[key] = value === "true";
    if (key === "volume") payload[key] = Number(value);
  }
  payload.verified = evidenceForm.elements.verified.checked;
  payload.resolve_conflicts = evidenceForm.elements.resolve_conflicts.checked;
  action(async () => {
    const item = await api("/" + caseId + "/evidence", payload);
    cases = cases.map((entry) => entry.id === item.id ? item : entry);
    if (selected === caseId) {
      evidenceForm.reset();
      agentForm.reset();
      byId("evidence-details").open = false;
    }
    await runAgent(caseId);
  }, event.submitter);
});

applyDefaults();
action(async () => {
  cases = await api("");
  selected = cases[0]?.id ?? null;
  byId("intake").open = !selected;
  render();
  if (selected) await loadAgent(selected);
});
