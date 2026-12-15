"""Daily 2-call Gemini generator with strict daily call cap, anti-repeat history, and date-seeded fallback."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import random
import re
import urllib.error
import urllib.request
from datetime import datetime, timedelta

from lib.cache import cache_get, cache_set, get_daily_ai_calls, increment_daily_ai_calls, _upstash_creds
from lib.config import MAX_AI_CALLS_PER_DAY, PROMPTS_PER_ROUND, TIERS, today_utc_str
from lib.fallback_bank import DAILY_FALLBACK_PROMPTS, PRACTICE_FALLBACK_PROMPTS

VALID_TIERS = {"surface", "honeypot", "operator", "deepcut", "kernel", "shellion"}
MAX_AI_ATTEMPTS_PER_DAY = 6

_DAILY_DOMAINS = [
    "Web AppSec (OWASP, HTTP, APIs, Browser Security)",
    "Network & Recon (Protocols, Scanners, DNS, Packet Analysis)",
    "Linux & Privilege Escalation (GTFOBins, Kernel, Containers, Permissions)",
    "Windows & Active Directory (Kerberos, ADCS, Lateral Movement, Tools)",
    "Blue Team & DFIR (SIEM, EDR, Security Headers, Log Telemetry)",
    "Cryptography & Authentication (Ciphers, KDFs, OAuth/SAML/FIDO2)",
    "CVEs, Malware & Reverse Engineering (Named Bugs, RE Tools, C2)",
]

_PRACTICE_DOMAINS = [
    "TCP/UDP Ports & Network Protocols",
    "Reverse Engineering & Binary Analysis",
    "SIEM, Detection Engineering & Forensics",
    "Cloud Security & Kubernetes",
    "Authentication, SSO & Identity Security",
    "Wireshark Filters & Packet Fields",
    "Post-Exploitation & Red Team Tooling",
]


def _gemini_model() -> str:
    return (os.environ.get("GEMINI_MODEL") or "").strip() or "gemini-3.5-flash-lite"


def _redact_secrets(msg: str) -> str:
    return re.sub(r"key=[^&\s]+", "key=REDACTED", str(msg or ""))[:420]


def _yesterday_str(date_str: str) -> str:
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d").date() - timedelta(days=1)
        return dt.strftime("%Y-%m-%d")
    except ValueError:
        return ""


def _recent_prompt_texts(date_str: str, mode: str) -> list[str]:
    prev = _yesterday_str(date_str)
    if not prev:
        return []
    raw = cache_get(f"shellion:puzzle:{prev}:{mode}:v1")
    if not raw:
        return []
    try:
        data = json.loads(raw)
        return [str(p.get("text", "")).strip() for p in data.get("prompts", []) if p.get("text")]
    except Exception:
        return []


def _build_generation_prompt(date_str: str, mode: str, avoid_texts: list[str] | None = None) -> str:
    domains = _DAILY_DOMAINS if mode == "daily" else _PRACTICE_DOMAINS
    domain_lines = "\n".join(f"{i + 1}. {d}" for i, d in enumerate(domains))
    avoid_block = ""
    if avoid_texts:
        joined = "\n".join(f"- {t}" for t in avoid_texts[:14])
        avoid_block = f"\nDO NOT repeat or closely paraphrase these previous prompts:\n{joined}\n"

    return f"""You are generating the {date_str} ({mode.upper()}) puzzle set for SHELLION, a cybersecurity rarity-trivia game.

Generate exactly {PROMPTS_PER_ROUND} fresh open-ended cybersecurity prompts, one for each domain below:
{domain_lines}
{avoid_block}
CRITICAL DESIGN RULES:
1. Each prompt MUST be clearly scoped so its valid answer set is rich yet finite (e.g. "Name a binary on GTFOBins", "Name a Wireshark display filter or TCP flag", "Name a well-known C2 framework", "Name an ADCS or Kerberos attack"). Avoid vague prompts like "Name any security thing".
2. For EACH of the {PROMPTS_PER_ROUND} prompts, output 32 to 42 distinct valid answers distributed across all 6 rarity tiers:
   - "surface" (5-7 answers): Obvious textbook first pick everyone types.
   - "honeypot" (5-6 answers): Famous "obscure" picks everyone actually reaches for.
   - "operator" (8-10 answers): Solid practitioner tools/techniques.
   - "deepcut" (7-10 answers): Uncommon techniques, flags, protocols, or tools.
   - "kernel" (4-6 answers): Rare internals-level answers.
   - "shellion" (3-4 answers): True hidden gems at the bottom.
3. Include common abbreviations, alternate spellings, CVE IDs, or CLI names in "aliases" so legitimate player answers are never missed.
4. Keep "quip" very short (max 8 words, technical, witty, zero emojis).
5. Ensure EVERY answer is factually accurate in real-world cybersecurity.

Return STRICT JSON matching this shape (no markdown fences):
{{
  "prompts": [
    {{
      "id": "{mode[0]}1",
      "domain": "Short Domain Label",
      "text": "Name a ...",
      "answers": [
        {{
          "canonical": "Display Name",
          "tier": "surface|honeypot|operator|deepcut|kernel|shellion",
          "aliases": ["abbrev", "alt"],
          "quip": "Short technical remark."
        }}
      ]
    }}
  ]
}}"""


def get_gemini_api_key() -> str:
    override = cache_get("shellion:config:gemini_api_key")
    if override and override.strip():
        return override.strip()
    return os.environ.get("GEMINI_API_KEY", "").strip()


def set_gemini_api_key(new_key: str) -> dict:
    clean = (new_key or "").strip()
    os.environ["GEMINI_API_KEY"] = clean
    if clean:
        cache_set("shellion:config:gemini_api_key", clean, ttl_seconds=0)
    else:
        cache_set("shellion:config:gemini_api_key", "", ttl_seconds=1)

    persisted_to = []
    if _upstash_creds():
        persisted_to.append("Upstash Redis")

    env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env.local")
    try:
        lines = []
        found = False
        if os.path.isfile(env_path):
            with open(env_path, "r", encoding="utf-8") as fh:
                for raw in fh:
                    if raw.strip().startswith("GEMINI_API_KEY="):
                        lines.append(f"GEMINI_API_KEY={clean}\n")
                        found = True
                    else:
                        lines.append(raw)
        if not found:
            lines.append(f"GEMINI_API_KEY={clean}\n")
        with open(env_path, "w", encoding="utf-8") as fh:
            fh.writelines(lines)
        persisted_to.append(".env.local")
    except OSError:
        pass

    if not persisted_to:
        persisted_to.append("ephemeral memory (link Upstash Redis or set Vercel Env Var for persistence)")

    return {
        "configured": bool(clean),
        "persistedTo": persisted_to,
    }


def _post_gemini(model: str, api_key: str, prompt_text: str, max_output_tokens: int = 16384, use_json_mime: bool = True) -> tuple[dict | None, int, str]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    gen_cfg: dict = {
        "temperature": 0.75,
        "maxOutputTokens": max_output_tokens,
    }
    if use_json_mime:
        gen_cfg["responseMimeType"] = "application/json"

    payload = {
        "contents": [{"parts": [{"text": prompt_text}]}],
        "generationConfig": gen_cfg,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        text = raw["candidates"][0]["content"]["parts"][0]["text"].strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.I | re.S).strip()
        return json.loads(text), 200, ""
    except urllib.error.HTTPError as he:
        body_snippet = ""
        try:
            body_snippet = he.read().decode("utf-8", errors="ignore")[:380]
        except Exception:
            pass
        return None, he.code, _redact_secrets(f"HTTP {he.code}: {body_snippet or he.reason}")
    except Exception as exc:
        return None, 0, _redact_secrets(f"{type(exc).__name__}: {exc}")


def _call_gemini(prompt_text: str) -> tuple[dict | None, str]:
    api_key = get_gemini_api_key()
    if not api_key:
        return None, "GEMINI_API_KEY is not set"

    primary = _gemini_model()
    candidates = [primary] + [m for m in ("gemini-2.5-flash-lite", "gemini-2.0-flash") if m != primary]
    last_err = ""
    for m in candidates:
        data, code, err = _post_gemini(m, api_key, prompt_text, max_output_tokens=16384, use_json_mime=True)
        if data is not None:
            return data, ""
        last_err = err
        # If HTTP 400 (e.g. token limit or mime config), retry cleanly with conservative 8192 cap
        if code == 400:
            data, code, err = _post_gemini(m, api_key, prompt_text, max_output_tokens=8192, use_json_mime=True)
            if data is not None:
                return data, ""
            last_err = err
            if code == 400:
                data, code, err = _post_gemini(m, api_key, prompt_text, max_output_tokens=8192, use_json_mime=False)
                if data is not None:
                    return data, ""
                last_err = err
        # Only fall back to next model if model not found (404); stop on auth/quota errors (401/403/429)
        if code in (401, 403, 429):
            break
    return None, last_err


def _sanitize_prompts(raw_obj: dict | None, mode: str) -> list[dict] | None:
    if not isinstance(raw_obj, dict):
        return None
    prompts = raw_obj.get("prompts")
    if not isinstance(prompts, list) or len(prompts) < PROMPTS_PER_ROUND:
        return None

    cleaned: list[dict] = []
    prefix = "d" if mode == "daily" else "p"
    for idx, p in enumerate(prompts[:PROMPTS_PER_ROUND]):
        if not isinstance(p, dict):
            return None
        text = str(p.get("text", "")).strip()
        domain = str(p.get("domain", "Cybersecurity")).strip()
        raw_answers = p.get("answers")
        if not text or not isinstance(raw_answers, list) or len(raw_answers) < 15:
            return None

        answers: list[dict] = []
        seen_canon = set()
        for a in raw_answers:
            if not isinstance(a, dict):
                continue
            canon = str(a.get("canonical", "")).strip()[:100]
            tier = str(a.get("tier", "")).strip().lower()
            if not canon or tier not in VALID_TIERS:
                continue
            key = canon.lower()
            if key in seen_canon:
                continue
            seen_canon.add(key)
            aliases = [str(x).strip()[:100] for x in (a.get("aliases") or [])[:20] if str(x).strip()]
            quip = str(a.get("quip", "")).strip()[:140] or TIERS[tier]["blurb"]
            answers.append({
                "canonical": canon,
                "tier": tier,
                "aliases": aliases,
                "quip": quip,
            })

        if len(answers) < 15:
            return None
        cleaned.append({
            "id": f"{prefix}{idx + 1}",
            "domain": domain[:40],
            "text": text[:220],
            "answers": answers,
        })
    return cleaned


def _curated_for_date(date_str: str, mode: str) -> list[dict]:
    """Deterministically vary prompt selection/order by UTC date so fallback never freezes on Day 1."""
    pool = copy.deepcopy(DAILY_FALLBACK_PROMPTS + PRACTICE_FALLBACK_PROMPTS)
    seed_int = int(hashlib.sha256(date_str.encode("utf-8")).hexdigest()[:12], 16)
    rng = random.Random(seed_int)
    rng.shuffle(pool)
    chosen = pool[:PROMPTS_PER_ROUND] if mode == "daily" else pool[PROMPTS_PER_ROUND:PROMPTS_PER_ROUND * 2]
    prefix = "d" if mode == "daily" else "p"
    for i, item in enumerate(chosen):
        item["id"] = f"{prefix}{i + 1}"
    return chosen


def get_last_ai_error(date_str: str | None = None) -> str:
    date_str = date_str or today_utc_str()
    return cache_get(f"shellion:ai_err:{date_str}") or ""


def _record_ai_error(date_str: str, err: str) -> None:
    if err:
        cache_set(f"shellion:ai_err:{date_str}", _redact_secrets(err), ttl_seconds=86400)


def _increment_attempts(date_str: str) -> int:
    key = f"shellion:ai_attempts:{date_str}"
    raw = cache_get(key)
    cur = int(raw) if (raw and str(raw).isdigit()) else 0
    nxt = cur + 1
    cache_set(key, str(nxt), ttl_seconds=93600)
    return nxt


def _get_attempts(date_str: str) -> int:
    raw = cache_get(f"shellion:ai_attempts:{date_str}")
    return int(raw) if (raw and str(raw).isdigit()) else 0


def get_puzzle_set(date_str: str | None = None, mode: str = "daily", force_refresh: bool = False) -> dict:
    """
    Return the server-side puzzle set for (date_str, mode).
    - AI-generated sets are cached for 26 hours (at most MAX_AI_CALLS_PER_DAY=2 successful calls/day).
    - Fallback curated sets are NEVER long-term cached so fixing/configuring Gemini takes effect immediately.
    """
    date_str = date_str or today_utc_str()
    mode = "practice" if mode == "practice" else "daily"
    cache_key = f"shellion:puzzle:{date_str}:{mode}:v1"
    cooldown_key = f"shellion:ai_cooldown:{date_str}:{mode}"

    if not force_refresh:
        cached = cache_get(cache_key)
        if cached:
            try:
                data = json.loads(cached)
                if isinstance(data, dict) and data.get("prompts") and str(data.get("source", "")).startswith("gemini:"):
                    return data
            except Exception:
                pass

    prompts: list[dict] | None = None
    source = "curated-bank"
    api_key = get_gemini_api_key()

    on_cooldown = bool(cache_get(cooldown_key)) if not force_refresh else False
    under_success_cap = get_daily_ai_calls(date_str) < MAX_AI_CALLS_PER_DAY
    under_attempt_cap = _get_attempts(date_str) < MAX_AI_ATTEMPTS_PER_DAY

    if api_key and not on_cooldown and (force_refresh or (under_success_cap and under_attempt_cap)):
        _increment_attempts(date_str)
        avoid = _recent_prompt_texts(date_str, mode)
        raw, err = _call_gemini(_build_generation_prompt(date_str, mode, avoid_texts=avoid))
        prompts = _sanitize_prompts(raw, mode)
        if prompts:
            increment_daily_ai_calls(date_str)
            source = f"gemini:{_gemini_model()}"
            cache_set(f"shellion:ai_err:{date_str}", "", ttl_seconds=1)
        else:
            err_msg = err or "Gemini returned invalid/insufficient JSON schema"
            _record_ai_error(date_str, err_msg)
            # Short 60s cooldown on transient failure instead of poisoning the whole day
            cache_set(cooldown_key, "1", ttl_seconds=60)

    if prompts:
        result = {
            "date": date_str,
            "mode": mode,
            "source": source,
            "prompts": prompts,
        }
        cache_set(cache_key, json.dumps(result), ttl_seconds=93600)
        return result

    return {
        "date": date_str,
        "mode": mode,
        "source": "curated-bank",
        "prompts": _curated_for_date(date_str, mode),
    }
