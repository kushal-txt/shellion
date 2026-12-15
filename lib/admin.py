"""Hidden /ADMIN authentication, analytics, question inspector, and API key manager."""

from __future__ import annotations

import hmac
import html
import json
import os
import time
from http.cookies import SimpleCookie

from lib.analytics import get_analytics_summary
from lib.cache import cache_get, cache_set, get_daily_ai_calls, _upstash_creds
from lib.config import MAX_AI_CALLS_PER_DAY, mask_secret, today_utc_str
from lib.generator import get_gemini_api_key, get_last_ai_error, get_puzzle_set, set_gemini_api_key
from lib.tokens import sign_payload, verify_payload

COOKIE_NAME = "shellion_admin"
SESSION_TTL = 43200  # 12 hours
MAX_LOGIN_FAILS = 8
LOCKOUT_SECONDS = 300


def _admin_creds() -> tuple[str, str]:
    user = os.environ.get("ADMIN_USERNAME", "").strip()
    pw = os.environ.get("ADMIN_PASSWORD", "")
    return user, pw


def _creds_configured() -> bool:
    u, p = _admin_creds()
    return bool(u and p)


def _check_creds(username: str, password: str) -> bool:
    exp_user, exp_pw = _admin_creds()
    if not exp_user or not exp_pw:
        return False
    ok_u = hmac.compare_digest(username.encode("utf-8"), exp_user.encode("utf-8"))
    ok_p = hmac.compare_digest(password.encode("utf-8"), exp_pw.encode("utf-8"))
    return ok_u and ok_p


def _is_locked_out(client_ip: str) -> bool:
    raw = cache_get(f"shellion:admin_fail:{client_ip or 'local'}")
    if not raw:
        return False
    try:
        data = json.loads(raw)
        return data.get("count", 0) >= MAX_LOGIN_FAILS and time.time() < data.get("until", 0)
    except Exception:
        return False


def _record_login_fail(client_ip: str) -> None:
    key = f"shellion:admin_fail:{client_ip or 'local'}"
    count = 1
    raw = cache_get(key)
    if raw:
        try:
            count = int(json.loads(raw).get("count", 0)) + 1
        except Exception:
            count = 1
    cache_set(key, json.dumps({"count": count, "until": time.time() + LOCKOUT_SECONDS}), ttl_seconds=LOCKOUT_SECONDS)


def _clear_login_fails(client_ip: str) -> None:
    cache_set(f"shellion:admin_fail:{client_ip or 'local'}", json.dumps({"count": 0, "until": 0}), ttl_seconds=1)


def _extract_session_token(cookie_header: str) -> str | None:
    if not cookie_header or not _creds_configured():
        return None
    c = SimpleCookie()
    try:
        c.load(cookie_header)
    except Exception:
        return None
    morsel = c.get(COOKIE_NAME)
    if not morsel:
        return None
    data = verify_payload(morsel.value, max_age_seconds=SESSION_TTL)
    if not data or data.get("role") != "admin":
        return None
    return morsel.value


def is_authenticated(cookie_header: str) -> bool:
    return _extract_session_token(cookie_header) is not None


def _make_csrf_token(session_token: str) -> str:
    return sign_payload({"purpose": "admin_csrf", "st": session_token[:24], "iat": int(time.time())})


def _verify_csrf_token(csrf_token: str, session_token: str) -> bool:
    data = verify_payload(csrf_token, max_age_seconds=SESSION_TTL)
    return bool(data and data.get("purpose") == "admin_csrf" and data.get("st") == session_token[:24])


def _same_origin_ok(origin: str, referer: str, host: str) -> bool:
    from urllib.parse import urlparse
    if not host:
        return True
    for hdr in (origin, referer):
        if hdr:
            try:
                parsed = urlparse(hdr)
                if parsed.netloc and parsed.netloc.lower() != host.lower():
                    return False
            except Exception:
                return False
    return True


def _sec_headers(content_type: str) -> dict:
    return {
        "Content-Type": content_type,
        "Cache-Control": "no-store",
        "X-Frame-Options": "DENY",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        "Content-Security-Policy": (
            "default-src 'self'; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com; "
            "script-src 'self' 'unsafe-inline'; "
            "connect-src 'self'; "
            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        ),
    }


def make_session_cookie(is_https: bool = False) -> str:
    tok = sign_payload({"role": "admin", "iat": int(time.time())})
    attrs = [f"{COOKIE_NAME}={tok}", "Path=/ADMIN", "HttpOnly", "SameSite=Strict", f"Max-Age={SESSION_TTL}"]
    if is_https:
        attrs.append("Secure")
    return "; ".join(attrs)


def clear_session_cookie() -> str:
    return f"{COOKIE_NAME}=; Path=/ADMIN; HttpOnly; SameSite=Strict; Max-Age=0"


def _login_html(error_msg: str = "") -> str:
    err = f'<div class="err">{html.escape(error_msg)}</div>' if error_msg else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>SHELLION · OPS GATE</title>
  <link rel="icon" href="/favicon.svg" type="image/svg+xml" />
  <link href="https://fonts.googleapis.com/css2?family=VT323&display=swap" rel="stylesheet" />
  <style>
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; min-height: 100vh; display: grid; place-items: center;
      background: #050a14; color: #e8eef7; font-family: ui-monospace, monospace; padding: 18px;
    }}
    .box {{
      width: 100%; max-width: 360px; background: #0b1220; border: 1px solid #1d2c44;
      border-radius: 8px; padding: 24px;
    }}
    h1 {{ margin: 0 0 6px; font-family: 'VT323', monospace; font-size: 36px; font-weight: 400; color: #56d4e0; letter-spacing: 2px; }}
    p {{ margin: 0 0 18px; font-size: 12px; color: #7a8ba6; }}
    label {{ display: block; font-family: 'VT323', monospace; font-size: 18px; color: #8c9db8; margin-bottom: 4px; }}
    input {{
      width: 100%; padding: 10px 12px; margin-bottom: 14px; background: #05080f;
      border: 1px solid #1d2c44; border-radius: 5px; color: #e8eef7; font-family: inherit; font-size: 14px; outline: none;
    }}
    input:focus {{ border-color: #56d4e0; }}
    button {{
      width: 100%; padding: 10px; background: #56d4e0; color: #051014; border: 0; border-radius: 5px;
      font-family: 'VT323', monospace; font-size: 24px; letter-spacing: 1px; cursor: pointer;
    }}
    button:hover {{ background: #7ae2ec; }}
    .err {{
      margin-bottom: 14px; padding: 8px 10px; background: rgba(214,90,90,0.14);
      border: 1px solid #d65a5a; border-radius: 5px; color: #ff9c9c; font-size: 12px;
    }}
  </style>
</head>
<body>
  <form class="box" method="POST" action="/ADMIN">
    <input type="hidden" name="action" value="login" />
    <h1>&gt;_ OPS AUTH</h1>
    <p>Restricted telemetry &amp; puzzle console.</p>
    {err}
    <label for="u">USERNAME</label>
    <input id="u" name="username" type="text" autocomplete="username" required autofocus />
    <label for="p">PASSWORD</label>
    <input id="p" name="password" type="password" autocomplete="current-password" required />
    <button type="submit">AUTHENTICATE</button>
  </form>
</body>
</html>"""


def _build_dashboard_payload() -> dict:
    date_str = today_utc_str()
    daily = get_puzzle_set(date_str, "daily")
    practice = get_puzzle_set(date_str, "practice")
    analytics = get_analytics_summary(7)
    key = get_gemini_api_key()

    def summarize_set(pset: dict) -> list[dict]:
        out = []
        for p in pset.get("prompts", []):
            by_tier: dict[str, list[str]] = {
                "shellion": [], "kernel": [], "deepcut": [],
                "operator": [], "honeypot": [], "surface": [],
            }
            for a in p.get("answers", []):
                t = a.get("tier", "surface")
                if t in by_tier:
                    by_tier[t].append(a.get("canonical", ""))
            out.append({
                "id": p["id"],
                "domain": p.get("domain", ""),
                "text": p.get("text", ""),
                "totalAccepted": len(p.get("answers", [])),
                "bestAnswers": by_tier["shellion"] + by_tier["kernel"][:5],
                "tiers": by_tier,
            })
        return out

    return {
        "date": date_str,
        "redisConnected": bool(_upstash_creds()),
        "lastAiError": get_last_ai_error(date_str),
        "aiCallsUsedToday": get_daily_ai_calls(date_str),
        "aiCallsCapPerDay": MAX_AI_CALLS_PER_DAY,
        "apiKeyMasked": mask_secret(key) or "Not configured (using curated bank)",
        "apiKeySet": bool(key),
        "dailySource": daily.get("source", "curated"),
        "practiceSource": practice.get("source", "curated"),
        "analytics": analytics,
        "dailyPrompts": summarize_set(daily),
        "practicePrompts": summarize_set(practice),
    }


def _dashboard_html(session_token: str) -> str:
    payload_json = json.dumps(_build_dashboard_payload()).replace("</", "<\\/")
    csrf_tok = html.escape(_make_csrf_token(session_token), quote=True)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>SHELLION · ADMIN</title>
  <link rel="icon" href="/favicon.svg" type="image/svg+xml" />
  <link href="https://fonts.googleapis.com/css2?family=VT323&display=swap" rel="stylesheet" />
  <style>
    :root {{
      --bg: #050a14; --surface: #0b1322; --surface-2: #111c30; --border: #1d2c44;
      --ink: #e8eef7; --muted: #7f92b0; --cyan: #56d4e0; --gold: #e5b84b; --indigo: #8fa6ff; --red: #d65a5a;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; background: var(--bg); color: var(--ink);
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace; padding: 20px;
    }}
    .wrap {{ max-width: 1120px; margin: 0 auto; }}
    .topbar {{
      display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px;
      padding-bottom: 14px; border-bottom: 1px solid var(--border); margin-bottom: 18px;
    }}
    h1 {{ margin: 0; font-family: 'VT323', monospace; font-size: 38px; font-weight: 400; color: var(--cyan); letter-spacing: 2px; }}
    .sub {{ font-size: 12px; color: var(--muted); }}
    .btn {{
      font-family: 'VT323', monospace; font-size: 20px; letter-spacing: 1px;
      padding: 6px 14px; border-radius: 5px; border: 1px solid var(--border);
      background: var(--surface-2); color: var(--ink); cursor: pointer;
    }}
    .btn.primary {{ background: var(--cyan); color: #051014; border-color: var(--cyan); }}
    .btn.danger {{ color: var(--red); }}
    .grid-stats {{
      display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr)); gap: 12px; margin-bottom: 18px;
    }}
    .card {{
      background: var(--surface); border: 1px solid var(--border); border-radius: 8px; padding: 14px 16px;
    }}
    .lbl {{ font-family: 'VT323', monospace; font-size: 16px; letter-spacing: 1.2px; color: var(--muted); }}
    .val {{ font-family: 'VT323', monospace; font-size: 36px; line-height: 1; margin-top: 4px; color: var(--ink); }}
    .val.cyan {{ color: var(--cyan); }}
    .val.gold {{ color: var(--gold); }}
    .two-col {{
      display: grid; grid-template-columns: 1.35fr 1fr; gap: 16px; margin-bottom: 18px;
    }}
    @media (max-width: 860px) {{ .two-col {{ grid-template-columns: 1fr; }} }}
    .card-head {{
      display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 12px;
    }}
    .card-title {{ font-family: 'VT323', monospace; font-size: 24px; margin: 0; font-weight: 400; }}
    canvas {{ width: 100%; height: 220px; display: block; background: #070d19; border: 1px solid var(--border); border-radius: 6px; }}
    .row {{ display: flex; gap: 8px; margin-top: 10px; }}
    input[type="password"], input[type="text"] {{
      flex: 1; padding: 9px 11px; background: #05080f; border: 1px solid var(--border);
      border-radius: 5px; color: var(--ink); font-family: inherit; font-size: 13px;
    }}
    .msg {{ margin-top: 10px; font-size: 12px; color: var(--cyan); min-height: 18px; }}
    .tabs {{ display: flex; gap: 8px; }}
    .tab.active {{ border-color: var(--cyan); color: var(--cyan); }}
    .q-list {{ display: grid; gap: 10px; margin-top: 12px; }}
    .q-item {{
      background: var(--surface-2); border: 1px solid var(--border); border-radius: 6px; padding: 12px 14px;
    }}
    .q-top {{ display: flex; justify-content: space-between; gap: 10px; align-items: baseline; }}
    .q-title {{ font-family: 'VT323', monospace; font-size: 23px; line-height: 1.1; }}
    .q-meta {{ font-size: 12px; color: var(--muted); white-space: nowrap; }}
    .best-box {{ margin-top: 8px; font-size: 12px; line-height: 1.5; }}
    .best-tag {{ color: var(--gold); font-family: 'VT323', monospace; font-size: 18px; margin-right: 6px; }}
    .tier-grid {{
      margin-top: 10px; padding-top: 8px; border-top: 1px solid var(--border);
      display: grid; gap: 5px; font-size: 12px; color: var(--muted);
    }}
    .tier-line strong {{ font-family: 'VT323', monospace; font-size: 17px; font-weight: 400; margin-right: 6px; }}
  </style>
</head>
<body>
  <div class="wrap">
    <header class="topbar">
      <div>
        <h1>&gt;_ SHELLION // ADMIN</h1>
        <div class="sub" id="metaLine">Loading...</div>
      </div>
      <div style="display:flex;gap:8px;align-items:center">
        <a class="btn" href="/" style="text-decoration:none">PLAY GAME</a>
        <form method="POST" action="/ADMIN" style="margin:0">
          <input type="hidden" name="action" value="logout" />
          <input type="hidden" name="csrf" value="{csrf_tok}" />
          <button class="btn danger" type="submit">LOGOUT</button>
        </form>
      </div>
    </header>

    <section class="grid-stats">
      <div class="card"><div class="lbl">VISITS TODAY</div><div class="val cyan" id="stVisits">0</div></div>
      <div class="card"><div class="lbl">UNIQUE VISITORS</div><div class="val" id="stUnique">0</div></div>
      <div class="card"><div class="lbl">GAMES COMPLETED</div><div class="val" id="stComp">0</div></div>
      <div class="card"><div class="lbl">AVG / BEST KB</div><div class="val gold" id="stScores">0 / 0</div></div>
      <div class="card"><div class="lbl">AI CALLS TODAY</div><div class="val" id="stAi">0 / 2</div></div>
    </section>

    <section class="two-col">
      <div class="card">
        <div class="card-head">
          <h2 class="card-title">VISITOR TRAFFIC</h2>
          <div class="tabs">
            <button id="chartHourlyBtn" class="btn tab active" type="button">24H HOURLY</button>
            <button id="chart7dBtn" class="btn tab" type="button">7-DAY TREND</button>
          </div>
        </div>
        <canvas id="visitChart" width="600" height="220"></canvas>
      </div>

      <div class="card">
        <div class="card-head">
          <h2 class="card-title">GEMINI API KEY</h2>
        </div>
        <div class="sub">Current key: <strong id="keyMasked" style="color:var(--ink)">-</strong></div>
        <div class="row">
          <input id="apiKeyInput" type="password" placeholder="Paste Gemini API key (AIza...)" autocomplete="off" />
          <button id="saveKeyBtn" class="btn primary" type="button">SAVE KEY</button>
        </div>
        <div class="row" style="margin-top:12px">
          <button id="regenBtn" class="btn" type="button" style="width:100%">REGENERATE TODAY'S 14 QUESTIONS (2 AI CALLS)</button>
        </div>
        <div class="msg" id="adminMsg"></div>
        <div class="sub" style="margin-top:8px;line-height:1.5">
          Key saves locally to <code>.env.local</code> and persistently to Upstash Redis when linked on Vercel. Never sent back to public players.
        </div>
      </div>
    </section>

    <section class="card">
      <div class="card-head">
        <h2 class="card-title">TODAY'S QUESTIONS &amp; BEST ANSWERS</h2>
        <div class="tabs">
          <button id="tabDailyBtn" class="btn tab active" type="button">DAILY (7)</button>
          <button id="tabPracticeBtn" class="btn tab" type="button">PRACTICE (7)</button>
        </div>
      </div>
      <div id="questionList" class="q-list"></div>
    </section>
  </div>

  <script>
    const CSRF_TOKEN = "{csrf_tok}";
    let DATA = {payload_json};
    let chartMode = 'hourly';
    let qTab = 'daily';

    function renderStats() {{
      const t = DATA.analytics.today;
      const storeTxt = DATA.redisConnected ? 'REDIS: OK' : 'REDIS: NOT LINKED';
      const errTxt = DATA.lastAiError ? ` · LAST AI ERR: ${{DATA.lastAiError}}` : '';
      document.getElementById('metaLine').textContent =
        `DATE ${{DATA.date}} · DAILY: ${{DATA.dailySource}} · PRACTICE: ${{DATA.practiceSource}} · ${{storeTxt}}${{errTxt}}`;
      document.getElementById('stVisits').textContent = t.visits;
      document.getElementById('stUnique').textContent = t.uniqueVisitors;
      document.getElementById('stComp').textContent = t.completions;
      document.getElementById('stScores').textContent = `${{t.avgScore}} / ${{t.bestScore}}`;
      document.getElementById('stAi').textContent = `${{DATA.aiCallsUsedToday}} / ${{DATA.aiCallsCapPerDay}}`;
      document.getElementById('keyMasked').textContent = DATA.apiKeyMasked;
      if (DATA.lastAiError && !document.getElementById('adminMsg').textContent) {{
        document.getElementById('adminMsg').textContent = 'Last AI error: ' + DATA.lastAiError;
      }}
    }}

    function drawChart() {{
      const c = document.getElementById('visitChart');
      const ctx = c.getContext('2d');
      const w = c.width, h = c.height;
      ctx.clearRect(0, 0, w, h);

      const items = chartMode === 'hourly'
        ? DATA.analytics.today.hourlyVisits.map((v, i) => ({{ label: String(i).padStart(2,'0'), v, c: 0 }}))
        : DATA.analytics.sevenDay.days.map((d) => ({{ label: d.label, v: d.visits, c: d.completions }}));

      const maxV = Math.max(4, ...items.map((x) => x.v));
      const padL = 36, padR = 14, padT = 18, padB = 28;
      const plotW = w - padL - padR;
      const plotH = h - padT - padB;

      // Grid lines
      ctx.font = '12px monospace';
      ctx.strokeStyle = '#162235';
      ctx.fillStyle = '#6f82a0';
      for (let g = 0; g <= 4; g++) {{
        const y = padT + (plotH * g) / 4;
        ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(w - padR, y); ctx.stroke();
        const val = Math.round(maxV * (1 - g / 4));
        ctx.fillText(String(val), 6, y + 4);
      }}

      const slot = plotW / items.length;
      const bw = Math.max(6, slot * 0.62);
      items.forEach((it, idx) => {{
        const x = padL + idx * slot + (slot - bw) / 2;
        const bh = (it.v / maxV) * plotH;
        ctx.fillStyle = '#56d4e0';
        ctx.fillRect(x, padT + plotH - bh, bw, bh);

        if (it.c > 0) {{
          const ch = (it.c / maxV) * plotH;
          ctx.fillStyle = '#e5b84b';
          ctx.fillRect(x + bw * 0.25, padT + plotH - ch, bw * 0.5, ch);
        }}

        if (chartMode === '7d' || idx % 3 === 0) {{
          ctx.fillStyle = '#7f92b0';
          ctx.fillText(it.label, x, h - 8);
        }}
      }});
    }}

    function esc(s) {{
      return String(s || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
    }}

    function renderQuestions() {{
      const list = qTab === 'daily' ? DATA.dailyPrompts : DATA.practicePrompts;
      const el = document.getElementById('questionList');
      el.innerHTML = list.map((q, idx) => {{
        const tierOrder = [
          ['shellion', 'One in a Shellion (100)', '#e5b84b'],
          ['kernel', 'Kernel (85)', '#8fa6ff'],
          ['deepcut', 'Deep Cut (60)', '#8ef0f7'],
          ['operator', 'Operator (30)', '#56d4e0'],
          ['honeypot', 'Honeypot (15)', '#b5c3d9'],
          ['surface', 'Surface (10)', '#8c9db8'],
        ];
        const tiersHtml = tierOrder.map(([k, lbl, col]) => {{
          const vals = q.tiers[k] || [];
          if (!vals.length) return '';
          return `<div class="tier-line"><strong style="color:${{col}}">${{lbl}}:</strong> ${{vals.map(esc).join(', ')}}</div>`;
        }}).join('');
        return `
          <div class="q-item">
            <div class="q-top">
              <div class="q-title">${{idx + 1}}. [${{esc(q.domain)}}] ${{esc(q.text)}}</div>
              <div class="q-meta">${{q.totalAccepted}} accepted answers</div>
            </div>
            <div class="best-box">
              <span class="best-tag">BEST ANSWERS:</span>
              <span style="color:var(--ink)">${{(q.bestAnswers || []).map(esc).join(' · ')}}</span>
            </div>
            <details style="margin-top:8px">
              <summary style="cursor:pointer;font-size:12px;color:var(--cyan)">Show full answer bank</summary>
              <div class="tier-grid">${{tiersHtml}}</div>
            </details>
          </div>
        `;
      }}).join('');
    }}

    document.getElementById('chartHourlyBtn').onclick = () => {{
      chartMode = 'hourly';
      document.getElementById('chartHourlyBtn').classList.add('active');
      document.getElementById('chart7dBtn').classList.remove('active');
      drawChart();
    }};
    document.getElementById('chart7dBtn').onclick = () => {{
      chartMode = '7d';
      document.getElementById('chart7dBtn').classList.add('active');
      document.getElementById('chartHourlyBtn').classList.remove('active');
      drawChart();
    }};
    document.getElementById('tabDailyBtn').onclick = () => {{
      qTab = 'daily';
      document.getElementById('tabDailyBtn').classList.add('active');
      document.getElementById('tabPracticeBtn').classList.remove('active');
      renderQuestions();
    }};
    document.getElementById('tabPracticeBtn').onclick = () => {{
      qTab = 'practice';
      document.getElementById('tabPracticeBtn').classList.add('active');
      document.getElementById('tabDailyBtn').classList.remove('active');
      renderQuestions();
    }};

    async function postAdmin(payload) {{
      const res = await fetch('/ADMIN', {{
        method: 'POST',
        headers: {{ 'Content-Type': 'application/json', 'X-Admin-CSRF': CSRF_TOKEN }},
        body: JSON.stringify(payload),
      }});
      return res.json();
    }}

    document.getElementById('saveKeyBtn').onclick = async () => {{
      const val = document.getElementById('apiKeyInput').value.trim();
      const msg = document.getElementById('adminMsg');
      msg.textContent = 'Saving key...';
      const out = await postAdmin({{ action: 'save_key', apiKey: val }});
      if (out.ok) {{
        DATA = out.dashboard;
        document.getElementById('apiKeyInput').value = '';
        renderStats();
        msg.textContent = 'Saved to: ' + (out.persistedTo || []).join(', ');
      }} else {{
        msg.textContent = out.error || 'Failed to save key';
      }}
    }};

    document.getElementById('regenBtn').onclick = async () => {{
      const msg = document.getElementById('adminMsg');
      msg.textContent = 'Generating fresh 14 prompts via Gemini (takes ~15-30s)...';
      const out = await postAdmin({{ action: 'regenerate' }});
      if (out.ok) {{
        DATA = out.dashboard;
        renderStats();
        drawChart();
        renderQuestions();
        const errPart = DATA.lastAiError ? ` | Error: ${{DATA.lastAiError}}` : '';
        msg.textContent = `Regenerated! Daily: ${{DATA.dailySource}} · Practice: ${{DATA.practiceSource}}${{errPart}}`;
      }} else {{
        msg.textContent = out.error || 'Regeneration failed';
      }}
    }};

    renderStats();
    drawChart();
    renderQuestions();
  </script>
</body>
</html>"""


def handle_admin_get(cookie_header: str) -> tuple[int, str, dict]:
    headers = _sec_headers("text/html; charset=utf-8")
    if not _creds_configured():
        return 503, _login_html("Admin credentials are not configured in environment variables."), headers
    sess = _extract_session_token(cookie_header)
    if not sess:
        return 200, _login_html(), headers
    return 200, _dashboard_html(sess), headers


def handle_admin_post(
    raw_body: bytes,
    content_type: str,
    cookie_header: str,
    client_ip: str = "",
    is_https: bool = False,
    csrf_header: str = "",
    origin: str = "",
    referer: str = "",
    host: str = "",
) -> tuple[int, bytes, dict]:
    if not _same_origin_ok(origin, referer, host):
        return 403, json.dumps({"ok": False, "error": "Cross-origin request blocked"}).encode("utf-8"), _sec_headers("application/json; charset=utf-8")

    # Handle form POST (login / logout)
    if "application/x-www-form-urlencoded" in (content_type or "").lower():
        from urllib.parse import parse_qs
        params = parse_qs(raw_body.decode("utf-8", errors="ignore"))
        action = (params.get("action") or [""])[0]

        if action == "logout":
            sess = _extract_session_token(cookie_header)
            csrf_val = (params.get("csrf") or [""])[0]
            if not sess or not _verify_csrf_token(csrf_val, sess):
                return 403, _login_html("Invalid CSRF token.").encode("utf-8"), _sec_headers("text/html; charset=utf-8")
            hdrs = _sec_headers("text/html; charset=utf-8")
            hdrs["Location"] = "/ADMIN"
            hdrs["Set-Cookie"] = clear_session_cookie()
            return 303, b"", hdrs

        if action == "login":
            if not _creds_configured():
                return 503, _login_html("Admin credentials are not configured in environment variables.").encode("utf-8"), _sec_headers("text/html; charset=utf-8")
            if _is_locked_out(client_ip):
                return 429, _login_html("Too many failed attempts. Wait 5 minutes.").encode("utf-8"), _sec_headers("text/html; charset=utf-8")
            u = (params.get("username") or [""])[0]
            p = (params.get("password") or [""])[0]
            if _check_creds(u, p):
                _clear_login_fails(client_ip)
                hdrs = _sec_headers("text/html; charset=utf-8")
                hdrs["Location"] = "/ADMIN"
                hdrs["Set-Cookie"] = make_session_cookie(is_https=is_https)
                return 303, b"", hdrs
            _record_login_fail(client_ip)
            return 401, _login_html("Invalid username or password.").encode("utf-8"), _sec_headers("text/html; charset=utf-8")

    # Handle authenticated JSON API calls from dashboard (require session cookie + CSRF header)
    sess = _extract_session_token(cookie_header)
    if not sess:
        return 401, json.dumps({"ok": False, "error": "Unauthorized"}).encode("utf-8"), _sec_headers("application/json; charset=utf-8")
    if not _verify_csrf_token(csrf_header, sess):
        return 403, json.dumps({"ok": False, "error": "Invalid CSRF token"}).encode("utf-8"), _sec_headers("application/json; charset=utf-8")

    try:
        body = json.loads(raw_body.decode("utf-8"))
    except Exception:
        return 400, json.dumps({"ok": False, "error": "Invalid JSON"}).encode("utf-8"), _sec_headers("application/json; charset=utf-8")

    action = body.get("action")
    if action == "save_key":
        raw_key = str(body.get("apiKey") or "").strip()
        if len(raw_key) > 256 or any(ord(ch) < 33 or ord(ch) > 126 for ch in raw_key):
            return 400, json.dumps({"ok": False, "error": "Invalid API key format"}).encode("utf-8"), _sec_headers("application/json; charset=utf-8")
        res = set_gemini_api_key(raw_key)
        return 200, json.dumps({
            "ok": True,
            "persistedTo": res["persistedTo"],
            "dashboard": _build_dashboard_payload(),
        }).encode("utf-8"), _sec_headers("application/json; charset=utf-8")

    if action == "regenerate":
        if not get_gemini_api_key():
            return 400, json.dumps({"ok": False, "error": "Set GEMINI_API_KEY first before regenerating."}).encode("utf-8"), _sec_headers("application/json; charset=utf-8")
        date_str = today_utc_str()
        get_puzzle_set(date_str, "daily", force_refresh=True)
        get_puzzle_set(date_str, "practice", force_refresh=True)
        return 200, json.dumps({
            "ok": True,
            "dashboard": _build_dashboard_payload(),
        }).encode("utf-8"), _sec_headers("application/json; charset=utf-8")

    return 400, json.dumps({"ok": False, "error": "Unknown action"}).encode("utf-8"), _sec_headers("application/json; charset=utf-8")
