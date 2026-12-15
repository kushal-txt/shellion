"""Cache layer supporting Upstash Redis REST (Vercel) and local disk/memory fallback."""

import json
import os
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

_MEM_CACHE: dict[str, tuple[float | None, str]] = {}


def _upstash_creds() -> tuple[str, str] | None:
    url = os.environ.get("UPSTASH_REDIS_REST_URL") or os.environ.get("KV_REST_API_URL")
    token = os.environ.get("UPSTASH_REDIS_REST_TOKEN") or os.environ.get("KV_REST_API_TOKEN")
    if url and token:
        return url.rstrip("/"), token
    # Also support custom Vercel Marketplace storage prefixes (e.g. SHELLION_KV_REST_API_URL)
    for k, v in os.environ.items():
        if not v:
            continue
        if k.endswith("_KV_REST_API_URL") or k.endswith("_UPSTASH_REDIS_REST_URL"):
            tok_key = k[:-4] + "_TOKEN"
            tok = os.environ.get(tok_key)
            if tok:
                return v.rstrip("/"), tok
    return None


def _upstash_cmd(*args: str | int) -> object:
    creds = _upstash_creds()
    if not creds:
        return None
    url, token = creds
    req = urllib.request.Request(
        url,
        data=json.dumps(list(args)).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=8) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
        return payload.get("result")


def _local_cache_dir() -> str:
    # /tmp is writable on both local Linux and Vercel serverless
    base = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".cache")
    try:
        os.makedirs(base, exist_ok=True)
        return base
    except OSError:
        fallback = os.path.join(tempfile.gettempdir(), "shellion_cache")
        os.makedirs(fallback, exist_ok=True)
        return fallback


def _local_path(key: str) -> str:
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in key)
    return os.path.join(_local_cache_dir(), f"{safe}.json")


def cache_get(key: str) -> str | None:
    if _upstash_creds():
        try:
            res = _upstash_cmd("GET", key)
            return res if isinstance(res, str) else None
        except Exception:
            pass

    entry = _MEM_CACHE.get(key)
    if entry:
        exp, val = entry
        if exp is None or time.time() < exp:
            return val
        _MEM_CACHE.pop(key, None)

    path = _local_path(key)
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                blob = json.load(fh)
            exp = blob.get("exp")
            if exp is None or time.time() < exp:
                val = blob.get("val")
                if isinstance(val, str):
                    _MEM_CACHE[key] = (exp, val)
                    return val
        except Exception:
            pass
    return None


def cache_set(key: str, value: str, ttl_seconds: int = 86400) -> None:
    if _upstash_creds():
        try:
            if ttl_seconds > 0:
                _upstash_cmd("SET", key, value, "EX", int(ttl_seconds))
            else:
                _upstash_cmd("SET", key, value)
        except Exception:
            pass

    exp = time.time() + ttl_seconds if ttl_seconds > 0 else None
    _MEM_CACHE[key] = (exp, value)
    try:
        with open(_local_path(key), "w", encoding="utf-8") as fh:
            json.dump({"exp": exp, "val": value}, fh)
    except OSError:
        pass


def check_rate_limit(bucket: str, limit: int, window_seconds: int = 60) -> bool:
    """Return True if under rate limit, False if exceeded."""
    slot = int(time.time() // max(1, window_seconds))
    key = f"shellion:rl:{bucket}:{slot}"
    if _upstash_creds():
        try:
            cnt = _upstash_cmd("INCR", key)
            if isinstance(cnt, int):
                if cnt == 1:
                    _upstash_cmd("EXPIRE", key, int(window_seconds) + 5)
                return cnt <= limit
        except Exception:
            pass

    raw = cache_get(key)
    cur = int(raw) if (raw and str(raw).isdigit()) else 0
    nxt = cur + 1
    cache_set(key, str(nxt), ttl_seconds=int(window_seconds) + 5)
    return nxt <= limit


def extract_client_ip(headers, fallback: str = "") -> str:
    """Prefer edge-verified headers over spoofable X-Forwarded-For."""
    for h in ("X-Vercel-Forwarded-For", "X-Real-IP"):
        val = headers.get(h, "") if headers else ""
        if val:
            return val.split(",")[0].strip()
    xff = headers.get("X-Forwarded-For", "") if headers else ""
    if xff:
        # Rightmost proxy hop is appended by edge when present
        return xff.split(",")[-1].strip()
    return fallback


def increment_daily_ai_calls(date_str: str) -> int:
    """Increment and return today's AI call count (26h TTL)."""
    key = f"shellion:ai_calls:{date_str}"
    if _upstash_creds():
        try:
            count = _upstash_cmd("INCR", key)
            if isinstance(count, int):
                if count == 1:
                    _upstash_cmd("EXPIRE", key, 93600)
                return count
        except Exception:
            pass

    cur_raw = cache_get(key)
    cur = int(cur_raw) if (cur_raw and cur_raw.isdigit()) else 0
    nxt = cur + 1
    cache_set(key, str(nxt), ttl_seconds=93600)
    return nxt


def get_daily_ai_calls(date_str: str) -> int:
    key = f"shellion:ai_calls:{date_str}"
    raw = cache_get(key)
    if raw and str(raw).isdigit():
        return int(raw)
    return 0
