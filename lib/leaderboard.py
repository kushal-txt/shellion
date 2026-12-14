"""Verified daily leaderboard backed by Upstash Redis / local cache."""

from __future__ import annotations

import hashlib
import json
import re
import time

from lib.cache import cache_get, cache_set, check_rate_limit
from lib.config import TIERS, day_number_for, get_verdict, today_utc_str
from lib.generator import get_puzzle_set
from lib.tokens import verify_receipts

_HANDLE_RE = re.compile(r"^[A-Za-z0-9_.\-]{2,18}$")
MAX_ENTRIES_STORED = 50
MAX_ENTRIES_PUBLIC = 25


def _lb_key(date_str: str) -> str:
    return f"shellion:lb:{date_str}"


def _load_entries(date_str: str) -> list[dict]:
    raw = cache_get(_lb_key(date_str))
    if not raw:
        return []
    try:
        data = json.loads(raw)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_entries(date_str: str, entries: list[dict]) -> None:
    cache_set(_lb_key(date_str), json.dumps(entries[:MAX_ENTRIES_STORED]), ttl_seconds=86400 * 2)


def _format_public(entries: list[dict]) -> list[dict]:
    out = []
    for idx, e in enumerate(entries[:MAX_ENTRIES_PUBLIC], start=1):
        tier_id = e.get("tier") or "surface"
        t_info = TIERS.get(tier_id, TIERS["surface"])
        out.append({
            "rank": idx,
            "handle": e.get("handle", "anon"),
            "score": int(e.get("score", 0)),
            "tier": tier_id,
            "tierName": t_info["name"],
        })
    return out


def handle_get_leaderboard() -> tuple[int, dict]:
    date_str = today_utc_str()
    entries = _load_entries(date_str)
    entries.sort(key=lambda x: (-int(x.get("score", 0)), int(x.get("ts", 0))))
    return 200, {
        "date": date_str,
        "dayNumber": day_number_for(date_str),
        "entries": _format_public(entries),
    }


def handle_post_leaderboard(body: dict, client_ip: str = "") -> tuple[int, dict]:
    if not isinstance(body, dict):
        return 400, {"error": "Invalid JSON body"}

    if client_ip and not check_rate_limit(f"lb:{client_ip}", limit=12, window_seconds=3600):
        return 429, {"error": "Too many leaderboard submissions. Try again later."}

    handle = str(body.get("handle") or "").strip()
    if not _HANDLE_RE.match(handle):
        return 400, {"error": "Handle must be 2-18 characters (letters, numbers, _, -, .)."}

    receipts = body.get("receipts") or []
    date_str = today_utc_str()
    puzzle = get_puzzle_set(date_str, "daily")
    expected_ids = [p["id"] for p in puzzle["prompts"]]

    ok, verified_score = verify_receipts(receipts, date_str, "daily", expected_ids)
    if not ok:
        return 403, {"error": "Complete today's 7 Daily Breach prompts to post a verified score."}

    # Prevent replaying the exact same 7 receipts multiple times
    claim_hash = hashlib.sha256("|".join(sorted(receipts)).encode("utf-8")).hexdigest()[:24]
    claim_key = f"shellion:lb_claim:{date_str}:{claim_hash}"
    if cache_get(claim_key):
        return 409, {"error": "This run was already submitted to today's leaderboard."}
    cache_set(claim_key, "1", ttl_seconds=86400 * 2)

    verdict = get_verdict(verified_score)
    now_ms = int(time.time() * 1000)
    entries = _load_entries(date_str)
    new_entry = {
        "handle": handle,
        "score": verified_score,
        "tier": verdict["tier"],
        "ts": now_ms,
        "id": claim_hash,
    }
    entries.append(new_entry)
    entries.sort(key=lambda x: (-int(x.get("score", 0)), int(x.get("ts", 0))))
    entries = entries[:MAX_ENTRIES_STORED]
    _save_entries(date_str, entries)

    rank = next((i + 1 for i, e in enumerate(entries) if e.get("id") == claim_hash), None)
    return 200, {
        "ok": True,
        "date": date_str,
        "dayNumber": day_number_for(date_str),
        "rank": rank,
        "score": verified_score,
        "entries": _format_public(entries),
    }
