"""Multi-stage zero-token answer normalizer and fuzzy matcher."""

import re

_NOISE_SUFFIXES = {
    "attack", "attacks", "vulnerability", "vulnerabilities", "vuln",
    "exploit", "exploits", "protocol", "protocols", "tool", "tools",
    "framework", "frameworks", "header", "headers", "technique", "techniques",
    "command", "commands", "binary", "binaries", "file", "files",
    "service", "services", "port", "ports", "utility", "utilities",
}

_NOISE_ARTICLES = {"a", "an", "the"}


def normalize_text(raw: str) -> str:
    if not raw:
        return ""
    s = raw.strip().lower()
    # Normalize common cyber glyphs/separators
    s = s.replace("&", " and ")
    s = re.sub(r"[`'\"]", "", s)
    s = re.sub(r"[/\\._\-:,()+]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def compact_text(raw: str) -> str:
    return re.sub(r"[^a-z0-9]", "", raw.lower())


def strip_noise_words(norm: str) -> str:
    words = [w for w in norm.split() if w not in _NOISE_ARTICLES]
    while len(words) > 1 and words[-1] in _NOISE_SUFFIXES:
        words.pop()
    return " ".join(words)


def acronym_of(norm: str) -> str:
    words = [w for w in norm.split() if w not in _NOISE_ARTICLES]
    if len(words) < 2:
        return ""
    return "".join(w[0] for w in words if w)


def damerau_levenshtein(a: str, b: str) -> int:
    la, lb = len(a), len(b)
    if abs(la - lb) > 2:
        return 3
    d = [[0] * (lb + 1) for _ in range(la + 1)]
    for i in range(la + 1):
        d[i][0] = i
    for j in range(lb + 1):
        d[0][j] = j
    for i in range(1, la + 1):
        for j in range(1, lb + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            d[i][j] = min(
                d[i - 1][j] + 1,
                d[i][j - 1] + 1,
                d[i - 1][j - 1] + cost,
            )
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + cost)
    return d[la][lb]


def _candidate_forms(text: str) -> list[str]:
    norm = normalize_text(text)
    stripped = strip_noise_words(norm)
    forms = [norm, stripped, compact_text(norm), compact_text(stripped)]
    # Also handle "cve 2021 44228" vs "2021 44228"
    if norm.startswith("cve "):
        tail = norm[4:].strip()
        forms.append(tail)
        forms.append(compact_text(tail))
    return [f for f in dict.fromkeys(forms) if f]


def match_answer(user_raw: str, answers: list[dict]) -> dict | None:
    """
    Match user input against a prompt's answer bank.
    Each entry in `answers` has:
      {"canonical": str, "tier": str, "aliases": [str], "quip": str (optional)}
    Returns the matched entry or None.
    """
    user_norm = normalize_text(user_raw)
    if not user_norm:
        return None
    user_forms = _candidate_forms(user_raw)
    user_compact = compact_text(strip_noise_words(user_norm))
    user_acronym = acronym_of(user_norm)

    # Pass 1: Exact normalized / stripped / compact / CVE / acronym match
    best_exact = None
    for entry in answers:
        variants = [entry["canonical"]] + list(entry.get("aliases") or [])
        for v in variants:
            v_forms = _candidate_forms(v)
            if any(uf in v_forms for uf in user_forms):
                return entry
            v_norm = normalize_text(v)
            v_acr = acronym_of(v_norm)
            if user_acronym and len(user_acronym) >= 3 and user_acronym == compact_text(v_norm):
                best_exact = best_exact or entry
            if v_acr and len(v_acr) >= 3 and user_compact == v_acr:
                best_exact = best_exact or entry
    if best_exact:
        return best_exact

    # Pass 2: Safe typo tolerance on non-short terms (>= 5 chars)
    # Keep short acronyms (<= 4 chars like xss, smb, ssh, cve) strict.
    if len(user_compact) < 5:
        return None

    # Do not fuzzy-match pure numbers or CVE numbers (avoid matching wrong CVE year/ID!)
    if sum(c.isdigit() for c in user_compact) >= 4:
        return None

    best_match = None
    best_dist = 99
    for entry in answers:
        variants = [entry["canonical"]] + list(entry.get("aliases") or [])
        for v in variants:
            vc = compact_text(strip_noise_words(normalize_text(v)))
            if len(vc) < 5 or sum(c.isdigit() for c in vc) >= 4:
                continue
            max_allowed = 1 if len(vc) < 8 else 2
            dist = damerau_levenshtein(user_compact, vc)
            if dist <= max_allowed and dist < best_dist:
                best_dist = dist
                best_match = entry
    return best_match
