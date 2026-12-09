import re

from .domain import METRICS


def plain_markdown(value):
    return re.sub(r"([\\`*_{}\[\]<>()#!|~])", r"\\\1", " ".join(str(value).split()))


def make_brief(case):
    assessment = case["assessment"]
    lines = [
        "# CareOps Compass " + ("assessment draft" if assessment["gaps"] else "decision brief"),
        "",
        f"Assessment {case['id']} · Revision {case['revision']}",
        "",
        f"**Request** {plain_markdown(case['request'])}",
        "",
        f"**Owner** {plain_markdown(case['owner'])}",
        "",
        f"**Recommendation** {assessment['recommendation']}",
        "",
        "## Options",
        "",
    ]
    for option in assessment["options"]:
        lines.append(f"- **{option['name']}** · {option['fit']}. {option['reason']} Dependency: {option['dependency']}.")
    lines += ["", "## Value estimate", ""]
    value = assessment["value"]
    if value:
        if value.get("provisional"):
            lines += ["Provisional estimate pending the checks below.", ""]
        lines += [value["formula"], ""]
        for name, hours in value["monthly_hours"].items():
            lines.append(f"- {name.title()} scenario: {hours:g} staff hours per month")
        for key, amount in value["inputs"].items():
            lines.append(f"- {METRICS[key]}: {amount}")
        lines += ["", "Cash savings require separate evidence."]
    else:
        lines.append("Awaiting baseline and assumptions.")
    lines += ["", "## Evidence", ""]
    for key, record in assessment["sources"].items():
        status = "verified" if record["verified"] else "unverified"
        lines.append(f"- {METRICS.get(key, key.replace('_', ' ').title())}: "
                     f"{plain_markdown(record['source'])} ({status}, {record['id']})")
    if not assessment["sources"]:
        lines.append("Evidence collection is pending.")
    for key, records in assessment.get("conflicts", {}).items():
        lines.append(f"- Conflicting {METRICS.get(key, key)}:")
        for record in records:
            lines.append(f"  - {plain_markdown(record['value'])} from {plain_markdown(record['source'])} ({record['id']})")
    lines += ["", "## Next steps", ""]
    lines.extend(f"- {gap}" for gap in assessment["gaps"])
    if not assessment["gaps"]:
        lines.extend([
            "- Assign a pilot owner and agree target thresholds before starting.",
            "- Compare staff handling time, throughput and exception rate with the baseline.",
            "- Have operations and finance review the results before scaling.",
        ])
    return "\n".join(lines) + "\n"
