"""Shared HTTP request handlers used by both local_server.py and Vercel /api/* endpoints."""

from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from lib.analytics import record_completion, record_submission, record_visit
from lib.cache import check_rate_limit
from lib.config import (
    MAX_AI_CALLS_PER_DAY,
    ROUND_SECONDS,
    TIERS,
    day_number_for,
    get_verdict,
    today_utc_str,
)
from lib.generator import get_puzzle_set
from lib.matcher import match_answer
from lib.tokens import make_receipt, verify_receipts


def _resets_at_iso(date_str: str) -> str:
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc) + timedelta(days=1)
        return dt.isoformat().replace("+00:00", "Z")
    except ValueError:
        return ""


def handle_get_puzzle(mode: str = "daily", client_ip: str = "", user_agent: str = "") -> tuple[int, dict]:
    date_str = today_utc_str()
    mode = "practice" if mode == "practice" else "daily"
    record_visit(mode, client_ip=client_ip, user_agent=user_agent)
    puzzle = get_puzzle_set(date_str, mode)

    prompts_public = [
        {
            "id": p["id"],
            "domain": p["domain"],
            "text": p["text"],
            "answerCount": len(p["answers"]),
        }
        for p in puzzle["prompts"]
    ]
    if mode == "practice":
        random.shuffle(prompts_public)

    return 200, {
        "date": date_str,
        "dayNumber": day_number_for(date_str),
        "mode": mode,
        "roundSeconds": ROUND_SECONDS,
        "resetsAt": _resets_at_iso(date_str),
        "source": "ai" if str(puzzle.get("source", "")).startswith("gemini") else "curated",
        "prompts": prompts_public,
    }


def handle_submit(body: dict, client_ip: str = "") -> tuple[int, dict]:
    if not isinstance(body, dict):
        return 400, {"error": "Invalid JSON body"}

    if client_ip and not check_rate_limit(f"submit:{client_ip}", limit=90, window_seconds=60):
        return 429, {"error": "Rate limit exceeded. Slow down."}

    # Pin strictly to today's UTC puzzle so callers cannot trigger AI generation for arbitrary dates
    date_str = today_utc_str()
    req_date = str(body.get("date") or date_str)
    if req_date != date_str:
        return 400, {"error": "Puzzle rolled over to a new UTC day. Refresh to load today's prompts."}

    mode = "practice" if body.get("mode") == "practice" else "daily"
    prompt_id = str(body.get("promptId") or "").strip()
    raw_answer = str(body.get("answer") or "").strip()[:120]

    puzzle = get_puzzle_set(date_str, mode)
    prompt = next((p for p in puzzle["prompts"] if p["id"] == prompt_id), None)
    if not prompt:
        return 404, {"error": "Prompt not found"}
    record_submission()

    if not raw_answer:
        tier_info = TIERS["blocked"]
        receipt = make_receipt(date_str, mode, prompt_id, 0, "blocked")
        return 200, {
            "matched": False,
            "tier": "blocked",
            "tierName": tier_info["name"],
            "tierCode": tier_info["code"],
            "score": 0,
            "displayAnswer": "(timeout / empty)",
            "quip": "No payload launched before the timer expired.",
            "receipt": receipt,
        }

    hit = match_answer(raw_answer, prompt["answers"])
    if not hit:
        tier_info = TIERS["blocked"]
        receipt = make_receipt(date_str, mode, prompt_id, 0, "blocked")
        return 200, {
            "matched": False,
            "tier": "blocked",
            "tierName": tier_info["name"],
            "tierCode": tier_info["code"],
            "score": 0,
            "displayAnswer": raw_answer,
            "quip": f"'{raw_answer}' bounced off the perimeter firewall.",
            "receipt": receipt,
        }

    tier_key = hit["tier"]
    tier_info = TIERS[tier_key]
    score = tier_info["score"]
    receipt = make_receipt(date_str, mode, prompt_id, score, tier_key)
    return 200, {
        "matched": True,
        "tier": tier_key,
        "tierName": tier_info["name"],
        "tierCode": tier_info["code"],
        "score": score,
        "displayAnswer": hit["canonical"],
        "quip": hit.get("quip") or tier_info["blurb"],
        "receipt": receipt,
    }


def handle_debrief(body: dict, client_ip: str = "") -> tuple[int, dict]:
    if not isinstance(body, dict):
        return 400, {"error": "Invalid JSON body"}

    if client_ip and not check_rate_limit(f"debrief:{client_ip}", limit=30, window_seconds=60):
        return 429, {"error": "Rate limit exceeded."}

    date_str = today_utc_str()
    mode = "practice" if body.get("mode") == "practice" else "daily"
    receipts = body.get("receipts") or []

    puzzle = get_puzzle_set(date_str, mode)
    expected_ids = [p["id"] for p in puzzle["prompts"]]
    ok, verified_score = verify_receipts(receipts, date_str, mode, expected_ids)
    if not ok:
        return 403, {"error": "Complete all 7 prompts to unlock the debrief."}

    debrief_prompts = {}
    for p in puzzle["prompts"]:
        grouped: dict[str, list[str]] = {
            "shellion": [],
            "kernel": [],
            "deepcut": [],
            "operator": [],
            "honeypot": [],
            "surface": [],
        }
        for a in p["answers"]:
            t = a["tier"]
            if t in grouped:
                grouped[t].append(a["canonical"])
        debrief_prompts[p["id"]] = {
            "id": p["id"],
            "domain": p["domain"],
            "text": p["text"],
            "totalAccepted": len(p["answers"]),
            "tiers": grouped,
        }

    record_completion(verified_score)
    verdict = get_verdict(verified_score)
    return 200, {
        "date": date_str,
        "mode": mode,
        "totalScore": verified_score,
        "verdict": verdict,
        "prompts": debrief_prompts,
    }


def handle_health() -> tuple[int, dict]:
    return 200, {"ok": True}
