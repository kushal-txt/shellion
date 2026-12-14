"""Privacy-safe server-side visit and gameplay analytics (Upstash Redis + local fallback)."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone

from lib.cache import cache_get, cache_set
from lib.config import today_utc_str


def _stats_key(date_str: str) -> str:
    return f"shellion:stats:{date_str}"


def _default_day_stats(date_str: str) -> dict:
    return {
        "date": date_str,
        "visits": 0,
        "dailyLoads": 0,
        "practiceLoads": 0,
        "submissions": 0,
        "completions": 0,
        "totalScoreSum": 0,
        "bestScore": 0,
        "hourlyVisits": [0] * 24,
        "visitorHashes": [],
    }


def _load_day(date_str: str) -> dict:
    raw = cache_get(_stats_key(date_str))
    if raw:
        try:
            obj = json.loads(raw)
            if isinstance(obj, dict):
                base = _default_day_stats(date_str)
                base.update(obj)
                if not isinstance(base.get("hourlyVisits"), list) or len(base["hourlyVisits"]) != 24:
                    base["hourlyVisits"] = [0] * 24
                if not isinstance(base.get("visitorHashes"), list):
                    base["visitorHashes"] = []
                return base
        except Exception:
            pass
    return _default_day_stats(date_str)


def _save_day(date_str: str, data: dict) -> None:
    # Keep 14 days of rolling analytics
    cache_set(_stats_key(date_str), json.dumps(data), ttl_seconds=86400 * 14)


def _hash_visitor(ip: str, user_agent: str, date_str: str) -> str:
    digest = hashlib.sha256(f"{date_str}|{ip}|{user_agent}".encode("utf-8")).hexdigest()
    return digest[:16]


def record_visit(mode: str, client_ip: str = "", user_agent: str = "") -> None:
    now = datetime.now(timezone.utc)
    date_str = now.strftime("%Y-%m-%d")
    hour = now.hour
    st = _load_day(date_str)
    st["visits"] = int(st.get("visits", 0)) + 1
    if mode == "practice":
        st["practiceLoads"] = int(st.get("practiceLoads", 0)) + 1
    else:
        st["dailyLoads"] = int(st.get("dailyLoads", 0)) + 1

    hourly = st["hourlyVisits"]
    hourly[hour] = int(hourly[hour]) + 1

    if client_ip or user_agent:
        vh = _hash_visitor(client_ip, user_agent, date_str)
        hashes = st["visitorHashes"]
        if vh not in hashes and len(hashes) < 5000:
            hashes.append(vh)

    _save_day(date_str, st)


def record_submission() -> None:
    date_str = today_utc_str()
    st = _load_day(date_str)
    st["submissions"] = int(st.get("submissions", 0)) + 1
    _save_day(date_str, st)


def record_completion(score: int) -> None:
    date_str = today_utc_str()
    st = _load_day(date_str)
    st["completions"] = int(st.get("completions", 0)) + 1
    st["totalScoreSum"] = int(st.get("totalScoreSum", 0)) + int(score)
    st["bestScore"] = max(int(st.get("bestScore", 0)), int(score))
    _save_day(date_str, st)


def get_analytics_summary(days: int = 7) -> dict:
    now = datetime.now(timezone.utc).date()
    today_str = now.strftime("%Y-%m-%d")
    today_st = _load_day(today_str)

    series = []
    total_7d_visits = 0
    total_7d_completions = 0
    for offset in range(days - 1, -1, -1):
        d_str = (now - timedelta(days=offset)).strftime("%Y-%m-%d")
        st = _load_day(d_str)
        v = int(st.get("visits", 0))
        c = int(st.get("completions", 0))
        total_7d_visits += v
        total_7d_completions += c
        series.append({
            "date": d_str,
            "label": d_str[5:],
            "visits": v,
            "uniqueVisitors": len(st.get("visitorHashes") or []),
            "completions": c,
            "submissions": int(st.get("submissions", 0)),
        })

    comp = int(today_st.get("completions", 0))
    avg_score = round(int(today_st.get("totalScoreSum", 0)) / comp) if comp > 0 else 0

    return {
        "today": {
            "date": today_str,
            "visits": int(today_st.get("visits", 0)),
            "uniqueVisitors": len(today_st.get("visitorHashes") or []),
            "dailyLoads": int(today_st.get("dailyLoads", 0)),
            "practiceLoads": int(today_st.get("practiceLoads", 0)),
            "submissions": int(today_st.get("submissions", 0)),
            "completions": comp,
            "avgScore": avg_score,
            "bestScore": int(today_st.get("bestScore", 0)),
            "hourlyVisits": today_st.get("hourlyVisits", [0] * 24),
        },
        "sevenDay": {
            "visits": total_7d_visits,
            "completions": total_7d_completions,
            "days": series,
        },
    }
