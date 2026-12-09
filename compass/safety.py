"""Input guardrails for the synthetic demo."""

import re

IDENTIFIERS = re.compile(
    r"\b\d{3}-\d{2}-\d{4}\b|"
    r"\b(?:\+?1[-. ]?)?(?:\(\d{3}\)|\d{3}[-. ])\s*\d{3}[-. ]\d{4}\b|"
    r"\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b|"
    r"\b(?:mrn|ssn|dob|patient id|date of birth|medical record number)"
    r"\s*[:=#-]?\s*[a-z]*\d+",
    re.IGNORECASE,
)


def synthetic_text(value: str) -> str:
    if IDENTIFIERS.search(value):
        raise ValueError("Use synthetic operational data without patient identifiers.")
    return value
