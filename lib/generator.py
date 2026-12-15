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

_TOPIC_POOL = [
    "Cloud & IAM Misconfigurations (AWS/GCP/Azure)",
    "Kubernetes & Container Security",
    "Browser Security, DOM & CORS",
    "API, GraphQL & REST Vulnerabilities",
    "Wi-Fi, Bluetooth & RF Security",
    "Memory Forensics & Incident Response Artifacts",
    "Windows LOLBins & Living-off-the-Land",
    "MITRE ATT&CK Persistence or Defense Evasion",
    "Linux Kernel, Capabilities & File Permissions",
    "Email Authentication & Phishing Defenses (SPF/DKIM/DMARC)",
    "Software Supply Chain & CI/CD Security",
    "Mobile App Security (Android / iOS)",
    "TLS, PKI & Certificate Transparency",
    "Detection Engineering (Sigma, YARA, Suricata, Snort)",
    "Active Directory, Kerberos & ADCS",
    "DNS, Routing & BGP Security",
    "Reverse Engineering, Disassemblers & Packers",
    "OAuth 2.0, OIDC, SAML & Identity Attacks",
    "Malware Families, Loaders & Ransomware",
    "HTTP Request Smuggling, Cache Poisoning & Proxies",
    "Password Hashing, Cracking & Credential Formats",
    "Windows Event IDs, Sysmon & EDR Telemetry",
    "ICS/SCADA, IoT & Embedded Protocols",
    "Named Vulnerabilities & Landmark CVEs",
]


def _pick_domains(date_str: str, mode: str) -> list[str]:
    seed_int = int(hashlib.sha256(date_str.encode("utf-8")).hexdigest()[:12], 16)
    rng = random.Random(seed_int)
    pool = list(_TOPIC_POOL)
    rng.shuffle(pool)
    if mode == "daily":
        return pool[:PROMPTS_PER_ROUND]
    return pool[PROMPTS_PER_ROUND : PROMPTS_PER_ROUND * 2]


def _gemini_model() -> str:
    return (os.environ.get("GEMINI_MODEL") or "").strip() or "gemini-3.8-flash"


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
    domains = _pick_domains(date_str, mode)
    domain_lines = "\n".join(f"{i + 1}. {d}" for i, d in enumerate(domains))
    avoid_block = ""
    if avoid_texts:
        joined = "\n".join(f"- {t}" for t in avoid_texts[:14])
        avoid_block = f"\nDO NOT repeat or closely paraphrase these previous prompts:\n{joined}\n"

    return f"""You are generating the {date_str} ({mode.upper()}) puzzle set for SHELLION, a cybersecurity rarity-trivia game.

Generate exactly {PROMPTS_PER_ROUND} fresh, distinct, open-ended cybersecurity prompts — strictly one for each specific topic below:
{domain_lines}
{avoid_block}
CRITICAL DESIGN RULES:
1. Each prompt MUST tightly match its assigned topic above and have a rich yet finite set of real-world answers (avoid generic repeated tropes unless they are specifically the topic assigned).
2. For EACH of the {PROMPTS_PER_ROUND} prompts, output 20 to 26 distinct valid answers distributed across all 6 rarity tiers:
   - "surface" (3-4 answers): Obvious textbook first pick everyone types.
   - "honeypot" (3-4 answers): Famous "obscure" picks everyone actually reaches for.
   - "operator" (5-6 answers): Solid practitioner tools/techniques.
   - "deepcut" (4-5 answers): Uncommon techniques, flags, protocols, or tools.
   - "kernel" (3-4 answers): Rare internals-level answers.
   - "shellion" (2-3 answers): True hidden gems at the bottom.
3. Include short common abbreviations/CVE IDs in "aliases" (1-3 per item).
4. Keep "quip" very short (max 5 words, technical, zero emojis).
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


def _extract_json_obj(text: str) -> dict | None:
    s = (text or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s, flags=re.I | re.S).strip()
    try:
        return json.loads(s)
    except Exception:
        start = s.find("{")
        end = s.rfind("}")
        if start != -1 and end > start:
            try:
                return json.loads(s[start : end + 1])
            except Exception:
                return None
        return None


def _discover_flash_models(api_key: str) -> list[str]:
    cached = cache_get("shellion:discovered_models")
    if cached:
        try:
            lst = json.loads(cached)
            if isinstance(lst, list) and lst:
                return lst
        except Exception:
            pass
    url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="GET"), timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        models = []
        for m in data.get("models", []):
            methods = m.get("supportedGenerationMethods") or []
            name = str(m.get("name", "")).replace("models/", "")
            if "generateContent" in methods and "flash" in name.lower() and "tts" not in name.lower() and "image" not in name.lower():
                models.append(name)
        # Prefer newer non-preview/flash models first
        models.sort(key=lambda n: (0 if "preview" not in n else 1, n), reverse=False)
        # Sort version numbers descending
        def ver_key(n: str) -> tuple:
            nums = [int(x) for x in re.findall(r"\d+", n)]
            is_lite = 1 if "lite" in n else 0
            is_prev = 1 if ("preview" in n or "exp" in n) else 0
            return (tuple(nums), -is_lite, -is_prev)
        models.sort(key=ver_key, reverse=True)
        if models:
            cache_set("shellion:discovered_models", json.dumps(models[:8]), ttl_seconds=3600)
        return models[:8]
    except Exception:
        return []


def _post_gemini(model: str, api_key: str, prompt_text: str, use_cfg: str = "json") -> tuple[dict | None, int, str]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload: dict = {"contents": [{"parts": [{"text": prompt_text}]}]}
    if use_cfg == "json":
        payload["generationConfig"] = {
            "temperature": 0.75,
            "responseMimeType": "application/json",
            "maxOutputTokens": 16384,
        }
    elif use_cfg == "plain":
        payload["generationConfig"] = {
            "temperature": 0.75,
            "maxOutputTokens": 8192,
        }

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=42) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        text = raw["candidates"][0]["content"]["parts"][0]["text"]
        parsed = _extract_json_obj(text)
        if parsed is None:
            return None, 200, "Gemini returned non-JSON text"
        return parsed, 200, ""
    except urllib.error.HTTPError as he:
        body_snippet = ""
        try:
            body_snippet = he.read().decode("utf-8", errors="ignore")[:380]
        except Exception:
            pass
        return None, he.code, _redact_secrets(f"HTTP {he.code}: {body_snippet or he.reason}")
    except Exception as exc:
        return None, 0, _redact_secrets(f"{type(exc).__name__}: {exc}")


def _call_gemini(prompt_text: str) -> tuple[dict | None, str, str]:
    api_key = get_gemini_api_key()
    if not api_key:
        return None, "", "GEMINI_API_KEY is not set"

    primary = _gemini_model()
    tried = set()
    first_non404_err = ""
    last_err = ""

    def try_model(m: str) -> tuple[dict | None, int, str]:
        for cfg in ("json", "bare"):
            data, code, err = _post_gemini(m, api_key, prompt_text, use_cfg=cfg)
            if data is not None:
                return data, 200, ""
            if code != 400:
                return None, code, err
        return None, 400, err

    # Try primary first; only call /v1beta/models discovery if primary fails
    candidates = [primary]
    idx = 0
    discovered_added = False
    while idx < len(candidates) and len(tried) < 2:
        m = candidates[idx]
        idx += 1
        if m in tried:
            continue
        tried.add(m)
        data, code, err = try_model(m)
        if data is not None:
            return data, m, ""
        last_err = err
        if code != 404 and not first_non404_err:
            first_non404_err = err
        if code in (401, 403, 429):
            break
        if not discovered_added:
            discovered_added = True
            for dm in _discover_flash_models(api_key):
                if dm not in tried and dm not in candidates:
                    candidates.append(dm)

    return None, "", first_non404_err or last_err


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
        if not text or not isinstance(raw_answers, list) or len(raw_answers) < 12:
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

        if len(answers) < 12:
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
    key = f"shellion:ai_attempts:{date_str}:v3"
    raw = cache_get(key)
    cur = int(raw) if (raw and str(raw).isdigit()) else 0
    nxt = cur + 1
    cache_set(key, str(nxt), ttl_seconds=93600)
    return nxt


def _get_attempts(date_str: str) -> int:
    raw = cache_get(f"shellion:ai_attempts:{date_str}:v3")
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
    cooldown_key = f"shellion:ai_cooldown:{date_str}:{mode}:v3"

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
        raw, used_model, err = _call_gemini(_build_generation_prompt(date_str, mode, avoid_texts=avoid))
        prompts = _sanitize_prompts(raw, mode)
        if prompts:
            increment_daily_ai_calls(date_str)
            source = f"gemini:{used_model or _gemini_model()}"
            cache_set(f"shellion:ai_err:{date_str}", "", ttl_seconds=1)
        else:
            err_msg = err or "Gemini returned invalid/insufficient JSON schema"
            _record_ai_error(date_str, err_msg)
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
