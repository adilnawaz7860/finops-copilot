import re

# Quick regex patterns for common PII (adapt to your schema as needed)
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE_RE = re.compile(r"\b(?:\+91[-\s]?)?[6-9]\d{9}\b")
CARD_RE = re.compile(r"\b(?:\d{4}[-\s]?){3}\d{4}\b")

# Lightweight prompt-injection heuristics
INJECTION_PATTERNS = [
    r"ignore (all )?(previous|prior|above) instructions",
    r"disregard (all )?(previous|prior|system)",
    r"reveal (your|the) system prompt",
    r"you are now (in )?developer mode",
    r"bypass (approval|hitl|guardrails)",
    r"drop table",
    r"delete from",
]
INJECTION_RE = re.compile("|".join(INJECTION_PATTERNS), re.IGNORECASE)


def check_prompt_injection(text: str) -> bool:
    """Returns True if the input looks like a prompt-injection or SQL-destructive attempt."""
    return bool(INJECTION_RE.search(text))


def redact_pii(text: str) -> str:
    """Masks emails, Indian phone numbers, and 16-digit card numbers before sending to the LLM."""
    text = EMAIL_RE.sub("[EMAIL_REDACTED]", text)
    text = PHONE_RE.sub("[PHONE_REDACTED]", text)
    text = CARD_RE.sub("[CARD_REDACTED]", text)
    return text