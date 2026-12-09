from decimal import Decimal, ROUND_HALF_UP
from typing import Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, model_validator
from typing_extensions import Annotated

from .safety import synthetic_text

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500),
                  AfterValidator(synthetic_text)]
Scenario = Literal["referral", "classification", "discovery"]
Bottleneck = Literal["missing documents", "document sorting", "manual routing"]
Metric = Literal["volume", "eligible", "adoption", "minutes"]
METRICS = {
    "volume": "Monthly cases in pilot scope",
    "eligible": "Eligible share (%)",
    "adoption": "Expected adoption (%)",
    "minutes": "Minutes saved per adopted case",
}
OPTIONS = {
    "missing documents": "structured intake form",
    "document sorting": "AI-assisted document classification",
    "manual routing": "rules-based routing",
}


class Intake(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request: Label
    owner: Label
    scenario: Scenario | None = None


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    source: Label
    verified: bool = False
    resolve_conflicts: bool = False
    bottleneck: Bottleneck | None = None
    volume: int | None = Field(default=None, gt=0, le=10_000_000)
    eligible: Decimal | None = Field(default=None, ge=0, le=100)
    adoption: Decimal | None = Field(default=None, ge=0, le=100)
    minutes: Decimal | None = Field(default=None, ge=0, le=1440)
    sample_reviewed: bool | None = None
    integration_confirmed: bool | None = None


    @model_validator(mode="after")
    def require_verified_resolution(self):
        if self.resolve_conflicts and not self.verified:
            raise ValueError("Verify the evidence before resolving a conflict.")
        return self


def seed(scenario):
    if scenario == "referral":
        return [Evidence(source="Synthetic referral intake audit", verified=True,
                         bottleneck="missing documents", volume=2000, eligible=60, adoption=70,
                         integration_confirmed=True)]
    if scenario == "classification":
        return [Evidence(source="Synthetic document handling study", verified=True,
                         bottleneck="document sorting", volume=3200, eligible=75, adoption=80,
                         minutes=2, sample_reviewed=True, integration_confirmed=True)]
    if scenario == "discovery":
        return [Evidence(source="Synthetic scheduling interview", bottleneck="manual routing")]
    return []


def reconcile_evidence(evidence):
    current, sources, conflicts = {}, {}, {}
    scope_changed = False
    for record in evidence:
        data = record["data"]
        if data.get("volume") is not None and "volume" in current and data["volume"] != current["volume"]:
            scope_changed = True
            current.pop("integration_confirmed", None)
            sources.pop("integration_confirmed", None)
        for key, value in data.items():
            if key in {"source", "verified", "resolve_conflicts"} or value is None:
                continue
            source = {"id": record["id"], "source": data["source"], "verified": data["verified"]}
            if key in {"bottleneck", "eligible", "adoption", "minutes"}:
                previous = current.get(key)
                differs = previous is not None and (
                    previous != value if key == "bottleneck" else Decimal(str(previous)) != Decimal(str(value))
                )
                if data.get("resolve_conflicts") and data["verified"]:
                    conflicts.pop(key, None)
                elif differs or key in conflicts:
                    if key not in conflicts:
                        conflicts[key] = [{"value": previous, **sources[key]}]
                    conflicts[key].append({"value": value, **source})
                    continue
            current[key] = value
            sources[key] = source
    return current, sources, conflicts, scope_changed


def assess(evidence):
    current, sources, conflicts, scope_changed = reconcile_evidence(evidence)
    gaps = [
        f"Resolve conflicting evidence for {METRICS.get(key, key).lower()}."
        for key in conflicts
    ]
    required = {"bottleneck": "Where does the most rework or delay occur?", **METRICS}
    for key, label in required.items():
        if key not in current:
            gaps.append(f"Collect evidence for {label.lower()}." if key != "bottleneck" else label)
        elif key in {"bottleneck", "volume"} and not sources[key]["verified"]:
            gaps.append(f"Ask the workflow owner to verify {label.lower()}.")
    bottleneck = current.get("bottleneck") if "bottleneck" not in conflicts else None
    if bottleneck == "document sorting" and (
        not current.get("sample_reviewed") or not sources["sample_reviewed"]["verified"]
    ):
        gaps.append("Verify representative document samples and agree on a human review process.")
    if bottleneck and (
        not current.get("integration_confirmed") or not sources["integration_confirmed"]["verified"]
    ):
        gaps.append(
            "Reconfirm integration for the revised pilot scope." if scope_changed
            else "Confirm the pilot can run within the proposed systems and clinic scope."
        )
    options = [
        {"name": name[0].upper() + name[1:], "fit": "Targeted fit" if key == bottleneck else "Secondary option",
         "reason": f"Addresses {key}.",
         "dependency": {
             "missing documents": "Intake form owner and completeness baseline",
             "document sorting": "Representative samples, integration and human review",
             "manual routing": "Approved routing rules and exception owner",
         }[key]}
        for key, name in OPTIONS.items()
    ]
    value = None
    if all(key in current and key not in conflicts for key in METRICS):
        volume, eligible, adoption, minutes = (Decimal(str(current[key])) for key in METRICS)
        case_minutes = volume * eligible / 100 * minutes
        adoption_range = [max(Decimal(0), adoption - 15), adoption, min(Decimal(100), adoption + 15)]
        value = {
            "formula": "Monthly cases × eligible share × adoption × minutes saved ÷ 60",
            "inputs": {key: current[key] for key in METRICS},
            "monthly_hours": {
                name: float((case_minutes * share / 6000).quantize(Decimal(".01"), rounding=ROUND_HALF_UP))
                for name, share in zip(("low", "base", "high"), adoption_range)
            },
            "adoption_percent": [float(share) for share in adoption_range],
            "cash_savings": None,
            "provisional": bool(gaps),
        }
    ready = not gaps and value is not None and value["monthly_hours"]["base"] > 0
    if not gaps and not ready:
        gaps.append("Check whether the intervention can create measurable staff capacity.")
    return {"gaps": gaps, "options": options, "value": value, "sources": sources,
            "conflicts": conflicts,
            "status": "Pilot candidate" if ready else "Evidence gathering",
            "recommendation": f"Pilot {OPTIONS[bottleneck]}." if ready else "Gather more evidence.",
            "next_question": gaps[0] if gaps else "Who will own the pilot and measure its results?"}
