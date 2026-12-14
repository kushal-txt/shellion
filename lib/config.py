"""Configuration, tier definitions, and environment helpers for Shellion."""

import os
from datetime import datetime, timezone

MAX_AI_CALLS_PER_DAY = 2
ROUND_SECONDS = 25
PROMPTS_PER_ROUND = 7

TIERS = {
    "blocked": {
        "id": "blocked",
        "name": "Blocked",
        "score": 0,
        "code": "0x00",
        "blurb": "Dropped at the perimeter grate.",
    },
    "surface": {
        "id": "surface",
        "name": "Surface",
        "score": 10,
        "code": "0x0A",
        "blurb": "First thing everyone types.",
    },
    "honeypot": {
        "id": "honeypot",
        "name": "Honeypot",
        "score": 15,
        "code": "0x0F",
        "blurb": "The famous 'obscure' pick everyone reaches for.",
    },
    "operator": {
        "id": "operator",
        "name": "Operator",
        "score": 30,
        "code": "0x1E",
        "blurb": "Solid practitioner pull.",
    },
    "deepcut": {
        "id": "deepcut",
        "name": "Deep Cut",
        "score": 60,
        "code": "0x3C",
        "blurb": "Genuinely uncommon knowledge.",
    },
    "kernel": {
        "id": "kernel",
        "name": "Kernel",
        "score": 85,
        "code": "0x55",
        "blurb": "Deep internals. Few make it here.",
    },
    "shellion": {
        "id": "shellion",
        "name": "One in a Shellion",
        "score": 100,
        "code": "0x64",
        "blurb": "Trench floor. Designated gem.",
    },
}

VERDICTS = [
    {"min": 450, "tier": "shellion", "range": "450+", "verdict": "One in a Shellion. Ring-0 trench dweller."},
    {"min": 351, "tier": "kernel", "range": "351-449", "verdict": "Kernel depth. Seriously deep clearance."},
    {"min": 251, "tier": "deepcut", "range": "251-350", "verdict": "Deep Cut. Past the encrypted layer."},
    {"min": 151, "tier": "operator", "range": "151-250", "verdict": "Operator. Solid field execution."},
    {"min": 0, "tier": "surface", "range": "0-150", "verdict": "Surface. Plenty of trench left below."},
]

# Day 1 epoch for numbering daily puzzles
EPOCH_DATE = datetime(2026, 12, 14, tzinfo=timezone.utc).date()


def today_utc_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def day_number_for(date_str: str) -> int:
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d").date()
        return max(1, (dt - EPOCH_DATE).days + 1)
    except ValueError:
        return 1


def get_verdict(total_score: int) -> dict:
    for v in VERDICTS:
        if total_score >= v["min"]:
            return v
    return VERDICTS[-1]


def load_dotenv(path: str = ".env.local") -> None:
    """Load simple KEY=VALUE lines from .env.local for local runs."""
    for candidate in (path, ".env"):
        if not os.path.isfile(candidate):
            continue
        with open(candidate, "r", encoding="utf-8") as fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                key = key.strip()
                val = val.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = val


def mask_secret(val: str) -> str:
    s = (val or "").strip()
    if not s:
        return ""
    if len(s) <= 8:
        return "*" * len(s)
    return f"{s[:4]}...{s[-4:]}"

