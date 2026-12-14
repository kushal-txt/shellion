"""Stateless HMAC-signed run and completion tokens so answers stay server-side."""

import base64
import hashlib
import hmac
import json
import os
import secrets
import time

_EPHEMERAL_SECRET = secrets.token_hex(32)


def _secret() -> bytes:
    val = os.environ.get("SHELLION_SIGNING_SECRET") or os.environ.get("GEMINI_API_KEY") or _EPHEMERAL_SECRET
    return hashlib.sha256(f"shellion-hmac:{val}".encode("utf-8")).digest()


def _b64_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64_decode(token: str) -> bytes:
    pad = "=" * (-len(token) % 4)
    return base64.urlsafe_b64decode(token + pad)


def sign_payload(payload: dict) -> str:
    body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    sig = hmac.new(_secret(), body, hashlib.sha256).digest()
    return f"{_b64_encode(body)}.{_b64_encode(sig)}"


def verify_payload(token: str, max_age_seconds: int = 86400 * 2) -> dict | None:
    if not token or "." not in token:
        return None
    try:
        raw_body, raw_sig = token.split(".", 1)
        body = _b64_decode(raw_body)
        sig = _b64_decode(raw_sig)
        expected = hmac.new(_secret(), body, hashlib.sha256).digest()
        if not hmac.compare_digest(sig, expected):
            return None
        data = json.loads(body.decode("utf-8"))
        ts = data.get("iat", 0)
        if time.time() - ts > max_age_seconds:
            return None
        return data
    except Exception:
        return None


def make_receipt(date_str: str, mode: str, prompt_id: str, score: int, tier: str) -> str:
    return sign_payload({
        "d": date_str,
        "m": mode,
        "p": prompt_id,
        "s": score,
        "t": tier,
        "iat": int(time.time()),
    })


def verify_receipts(receipts: list[str], date_str: str, mode: str, expected_prompt_ids: list[str]) -> tuple[bool, int]:
    if not isinstance(receipts, list) or len(receipts) != len(expected_prompt_ids):
        return False, 0
    seen = set()
    verified_total = 0
    for token in receipts:
        if not isinstance(token, str):
            return False, 0
        data = verify_payload(token)
        if not data:
            return False, 0
        if data.get("d") != date_str or data.get("m") != mode:
            return False, 0
        pid = data.get("p")
        if pid not in expected_prompt_ids or pid in seen:
            return False, 0
        score = data.get("s", 0)
        if not isinstance(score, int) or score < 0 or score > 100:
            return False, 0
        verified_total += score
        seen.add(pid)
    if len(seen) != len(expected_prompt_ids):
        return False, 0
    return True, verified_total
