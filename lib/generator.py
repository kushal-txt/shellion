"""Daily 2-call Gemini generator with strict daily call cap and fallback bank."""

from __future__ import annotations

import copy
import json
import os
import urllib.error
import urllib.request

from lib.cache import cache_get, cache_set, get_daily_ai_calls, increment_daily_ai_calls, _upstash_creds
from lib.config import MAX_AI_CALLS_PER_DAY, PROMPTS_PER_ROUND, TIERS, today_utc_str
from lib.fallback_bank import DAILY_FALLBACK_PROMPTS, PRACTICE_FALLBACK_PROMPTS

VALID_TIERS = {"surface", "honeypot", "operator", "deepcut", "kernel", "shellion"}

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
    return os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")


def _build_generation_prompt(date_str: str, mode: str) -> str:
    domains = _DAILY_DOMAINS if mode == "daily" else _PRACTICE_DOMAINS
    domain_lines = "\n".join(f"{i + 1}. {d}" for i, d in enumerate(domains))
    return f"""You are generating the {date_str} ({mode.upper()}) puzzle set for SHELLION, a cybersecurity rarity-trivia game modeled on Krillion.

Generate exactly {PROMPTS_PER_ROUND} open-ended cybersecurity prompts, one for each domain below:
{domain_lines}

CRITICAL DESIGN RULES:
1. Each prompt MUST be clearly scoped so its valid answer set is rich yet well-defined (e.g. "Name a binary on GTFOBins", "Name a Wireshark display filter or TCP flag", "Name a well-known C2 framework", "Name an ADCS or Kerberos attack"). Avoid overly vague prompts like "Name any security thing".
2. For EACH of the {PROMPTS_PER_ROUND} prompts, output AT LEAST 50 distinct valid answers (aim for 55-70) distributed across all 6 rarity tiers:
   - "surface" (8-12 answers): The obvious textbook first thing everyone types.
   - "honeypot" (8-10 answers): Famous "obscure" picks everyone actually reaches for.
   - "operator" (12-16 answers): Solid practitioner tools/techniques.
   - "deepcut" (12-16 answers): Genuinely uncommon techniques, flags, protocols, or tools.
   - "kernel" (8-12 answers): Rare internals-level answers.
   - "shellion" (4-6 answers): True hidden gems at the bottom of the cyber trench.
3. For EVERY answer, include common abbreviations, alternate spellings, CVE IDs, or CLI names in "aliases" so legitimate player answers are NEVER missed!
4. Keep "quip" concise (max 10 words, technical, witty, zero emojis).
5. Ensure EVERY answer is factually accurate in real-world cybersecurity.

Return STRICT JSON matching this exact shape (no markdown fences, no commentary):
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
          "aliases": ["abbrev", "alt spelling"],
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

    # Best-effort local .env.local persistence when filesystem is writable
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


def _call_gemini(prompt_text: str) -> dict | None:
    api_key = get_gemini_api_key()
    if not api_key:
        return None

    model = _gemini_model()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = {
        "contents": [{"parts": [{"text": prompt_text}]}],
        "generationConfig": {
            "temperature": 0.7,
            "responseMimeType": "application/json",
            "maxOutputTokens": 65536,
        },
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=55) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        text = raw["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(text)
    except Exception:
        return None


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
        if not text or not isinstance(raw_answers, list) or len(raw_answers) < 20:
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

        if len(answers) < 20:
            return None
        cleaned.append({
            "id": f"{prefix}{idx + 1}",
            "domain": domain[:40],
            "text": text[:220],
            "answers": answers,
        })
    return cleaned


def get_puzzle_set(date_str: str | None = None, mode: str = "daily", force_refresh: bool = False) -> dict:
    """
    Return the full server-side puzzle set for (date_str, mode).
    Guarantees at most MAX_AI_CALLS_PER_DAY (2) Gemini API calls per UTC day across ALL traffic
    unless an admin explicitly triggers force_refresh.
    """
    date_str = date_str or today_utc_str()
    mode = "practice" if mode == "practice" else "daily"
    cache_key = f"shellion:puzzle:{date_str}:{mode}:v1"

    if not force_refresh:
        cached = cache_get(cache_key)
        if cached:
            try:
                data = json.loads(cached)
                if isinstance(data, dict) and data.get("prompts"):
                    return data
            except Exception:
                pass

    # Check if Gemini API key exists and daily AI call budget remains
    prompts: list[dict] | None = None
    source = "curated"

    api_key = get_gemini_api_key()
    if api_key and (force_refresh or get_daily_ai_calls(date_str) < MAX_AI_CALLS_PER_DAY):
        call_num = increment_daily_ai_calls(date_str)
        if force_refresh or call_num <= MAX_AI_CALLS_PER_DAY:
            raw = _call_gemini(_build_generation_prompt(date_str, mode))
            prompts = _sanitize_prompts(raw, mode)
            if prompts:
                source = f"gemini:{_gemini_model()}"

    if not prompts:
        base = DAILY_FALLBACK_PROMPTS if mode == "daily" else PRACTICE_FALLBACK_PROMPTS
        prompts = copy.deepcopy(base)
        source = "curated-bank"

    result = {
        "date": date_str,
        "mode": mode,
        "source": source,
        "prompts": prompts,
    }
    cache_set(cache_key, json.dumps(result), ttl_seconds=93600)
    return result
