/* Main client state machine for SHELLION (Box-free floating text + curving trench) */
(() => {
  const UNIT = 'KB';

  const TIER_META = [
    { id: 'blocked', name: 'Blocked', pts: 0, cls: 't-blocked', bg: 'bg-blocked', desc: 'Miss or timeout at the perimeter.' },
    { id: 'surface', name: 'Surface', pts: 10, cls: 't-surface', bg: 'bg-surface', desc: 'First textbook pick everyone types.' },
    { id: 'honeypot', name: 'Honeypot', pts: 15, cls: 't-honeypot', bg: 'bg-honeypot', desc: 'Famous "obscure" answer everyone reaches for.' },
    { id: 'operator', name: 'Operator', pts: 30, cls: 't-operator', bg: 'bg-operator', desc: 'Solid practitioner knowledge.' },
    { id: 'deepcut', name: 'Deep Cut', pts: 60, cls: 't-deepcut', bg: 'bg-deepcut', desc: 'Uncommon tool, technique, or flag.' },
    { id: 'kernel', name: 'Kernel', pts: 85, cls: 't-kernel', bg: 'bg-kernel', desc: 'Deep internals knowledge.' },
    { id: 'shellion', name: 'One in a Shellion', pts: 100, cls: 't-shellion', bg: 'bg-shellion', desc: 'Hidden gem at the trench floor.' },
  ];
  const TIER_MAP = Object.fromEntries(TIER_META.map((t) => [t.id, t]));

  const mascotBtn = document.getElementById('mascotBtn');
  const mascotSlot = document.getElementById('mascotSlot');
  const headerMeta = document.getElementById('headerMeta');
  const modeDailyBtn = document.getElementById('modeDailyBtn');
  const modePracticeBtn = document.getElementById('modePracticeBtn');
  const ranksBtn = document.getElementById('ranksBtn');
  const helpBtn = document.getElementById('helpBtn');
  const closeHelpBtn = document.getElementById('closeHelpBtn');
  const helpModal = document.getElementById('helpModal');
  const ranksModal = document.getElementById('ranksModal');
  const closeRanksBtn = document.getElementById('closeRanksBtn');
  const ranksSubtitle = document.getElementById('ranksSubtitle');
  const ranksBody = document.getElementById('ranksBody');
  const muteBtn = document.getElementById('muteBtn');

  const viewIntro = document.getElementById('viewIntro');
  const viewPrompt = document.getElementById('viewPrompt');
  const viewLanded = document.getElementById('viewLanded');
  const viewDebrief = document.getElementById('viewDebrief');
  const bottomDock = document.getElementById('bottomDock');

  const introDayLabel = document.getElementById('introDayLabel');
  const modalTiers = document.getElementById('modalTiers');
  const streakVal = document.getElementById('streakVal');
  const bestVal = document.getElementById('bestVal');
  const startBtn = document.getElementById('startBtn');

  const roundCounter = document.getElementById('roundCounter');
  const roundDomain = document.getElementById('roundDomain');
  const promptText = document.getElementById('promptText');
  const radarWrap = document.getElementById('radarWrap');
  const timerText = document.getElementById('timerText');
  const answerForm = document.getElementById('answerForm');
  const answerInput = document.getElementById('answerInput');
  const submitBtn = document.getElementById('submitBtn');

  const fbIcon = document.getElementById('fbIcon');
  const fbTier = document.getElementById('fbTier');
  const fbAnswer = document.getElementById('fbAnswer');
  const fbQuip = document.getElementById('fbQuip');
  const nextBtn = document.getElementById('nextBtn');
  const historyDots = document.getElementById('historyDots');

  const depthReadout = document.getElementById('depthReadout');
  const lastTierReadout = document.getElementById('lastTierReadout');

  const debriefKicker = document.getElementById('debriefKicker');
  const debriefTotal = document.getElementById('debriefTotal');
  const debriefVerdict = document.getElementById('debriefVerdict');
  const debriefList = document.getElementById('debriefList');
  const shareBtn = document.getElementById('shareBtn');
  const playPracticeBtn = document.getElementById('playPracticeBtn');
  const shareConfirm = document.getElementById('shareConfirm');
  const lbSubmitBox = document.getElementById('lbSubmitBox');
  const lbForm = document.getElementById('lbForm');
  const lbHandleInput = document.getElementById('lbHandleInput');
  const lbSubmitBtn = document.getElementById('lbSubmitBtn');
  const lbStatusMsg = document.getElementById('lbStatusMsg');

  const trench = new window.ShellionTrench.TrenchEngine(document.getElementById('trenchCanvas'));

  let mode = 'daily';
  let puzzle = null;
  let phase = 'intro'; // intro | round | plunging | landed | debrief
  let currentIndex = 0;
  let totalScore = 0;
  let results = [];
  let receipts = [];
  let timerHandle = null;
  let roundDeadline = 0;
  let submitting = false;

  let mascotFrame = false;
  function renderMascot() {
    const grid = mascotFrame
      ? window.ShellionSprites.TERMINAL_MASCOT_A
      : window.ShellionSprites.TERMINAL_MASCOT_B;
    mascotSlot.innerHTML = window.ShellionSprites.gridToSvg(grid, 24);
  }
  renderMascot();
  setInterval(() => {
    mascotFrame = !mascotFrame;
    renderMascot();
  }, 600);

  mascotBtn.addEventListener('click', () => {
    window.ShellionAudio.chirp();
    mascotBtn.classList.add('hop');
    setTimeout(() => mascotBtn.classList.remove('hop'), 170);
  });

  modalTiers.innerHTML = TIER_META.map((t) => `
    <div class="modal-tier-row">
      ${window.ShellionSprites.tierSvg(t.id, 26)}
      <strong class="${t.cls}" style="min-width:168px">${t.name} (+${t.pts} ${UNIT})</strong>
      <span>${t.desc}</span>
    </div>
  `).join('');

  function syncMuteUI() {
    const m = window.ShellionAudio.isMuted();
    muteBtn.textContent = m ? 'MUTE' : 'SFX';
    muteBtn.classList.toggle('muted', m);
  }
  syncMuteUI();
  muteBtn.addEventListener('click', () => {
    window.ShellionAudio.toggleMute();
    syncMuteUI();
  });

  helpBtn.addEventListener('click', () => helpModal.classList.remove('hidden'));
  closeHelpBtn.addEventListener('click', () => helpModal.classList.add('hidden'));
  helpModal.addEventListener('click', (e) => {
    if (e.target === helpModal) helpModal.classList.add('hidden');
  });

  async function openLeaderboard() {
    ranksModal.classList.remove('hidden');
    ranksBody.innerHTML = '<div class="ranks-empty">Loading today\'s leaderboard...</div>';
    try {
      const res = await fetch('/api/leaderboard', { cache: 'no-store' });
      const data = await res.json();
      ranksSubtitle.textContent = `DAILY #${data.dayNumber || 1} · ${data.date || ''}`;
      renderRanksList(data.entries || []);
    } catch {
      ranksBody.innerHTML = '<div class="ranks-empty">Could not load leaderboard.</div>';
    }
  }

  function renderRanksList(entries) {
    if (!entries.length) {
      ranksBody.innerHTML = '<div class="ranks-empty">No scores posted yet today. Finish the Daily Breach to claim #1!</div>';
      return;
    }
    ranksBody.innerHTML = entries.map((e) => {
      const topCls = e.rank === 1 ? 'top1' : e.rank === 2 ? 'top2' : e.rank === 3 ? 'top3' : '';
      const tMeta = TIER_MAP[e.tier] || TIER_MAP.surface;
      return `
        <div class="rank-row">
          <div class="rank-left">
            <span class="rank-num ${topCls}">#${Number(e.rank)}</span>
            ${window.ShellionSprites.tierSvg(e.tier, 24)}
            <div style="min-width:0">
              <div class="rank-handle">${escapeHtml(e.handle)}</div>
              <div class="rank-tier ${tMeta.cls}">${escapeHtml(e.tierName)}</div>
            </div>
          </div>
          <div class="rank-score">${Number(e.score)} ${UNIT}</div>
        </div>
      `;
    }).join('');
  }

  ranksBtn.addEventListener('click', openLeaderboard);
  closeRanksBtn.addEventListener('click', () => ranksModal.classList.add('hidden'));
  ranksModal.addEventListener('click', (e) => {
    if (e.target === ranksModal) ranksModal.classList.add('hidden');
  });

  function loadStats() {
    try {
      return JSON.parse(localStorage.getItem('shellion:stats') || '{}');
    } catch {
      return {};
    }
  }

  function saveDailyCompletion(dateStr, score, savedResults, savedDebrief, savedReceipts) {
    const stats = loadStats();
    const prevDate = stats.lastDailyDate;
    let streak = stats.streak || 0;
    if (prevDate !== dateStr) {
      const yesterday = new Date(Date.parse(dateStr + 'T00:00:00Z') - 86400000).toISOString().slice(0, 10);
      streak = prevDate === yesterday ? streak + 1 : 1;
    }
    const best = Math.max(stats.best || 0, score);
    const nextStats = {
      ...stats,
      streak,
      best,
      lastDailyDate: dateStr,
      savedDaily: {
        date: dateStr,
        score,
        results: savedResults,
        debrief: savedDebrief,
        receipts: savedReceipts,
      },
    };
    localStorage.setItem('shellion:stats', JSON.stringify(nextStats));
    renderStats(nextStats);
  }

  function renderStats(stats = loadStats()) {
    streakVal.textContent = String(stats.streak || 0);
    bestVal.textContent = `${stats.best || 0} ${UNIT}`;
  }
  renderStats();

  function setStage(nextPhase) {
    phase = nextPhase;
    trench.setMode(phase === 'intro');
    viewIntro.classList.toggle('hidden', phase !== 'intro');
    viewPrompt.classList.toggle('hidden', phase !== 'round');
    viewLanded.classList.toggle('hidden', phase !== 'landed');
    viewDebrief.classList.toggle('hidden', phase !== 'debrief');
    bottomDock.classList.toggle('hidden', phase !== 'round');
  }

  async function loadMode(targetMode) {
    mode = targetMode;
    modeDailyBtn.classList.toggle('active', mode === 'daily');
    modePracticeBtn.classList.toggle('active', mode === 'practice');
    clearInterval(timerHandle);
    trench.reset(true);
    depthReadout.textContent = `0 ${UNIT}`;
    lastTierReadout.textContent = 'READY';
    lastTierReadout.className = 'hud-tier';

    const endpoint = mode === 'daily' ? '/api/today' : '/api/practice';
    headerMeta.textContent = 'SYNCING...';
    const resp = await fetch(endpoint, { cache: 'no-store' });
    puzzle = await resp.json();

    headerMeta.textContent = mode === 'daily' ? `DAILY #${puzzle.dayNumber}` : 'PRACTICE';
    introDayLabel.textContent = mode === 'daily' ? `DAILY BREACH #${puzzle.dayNumber}` : 'PRACTICE TRENCH';

    if (mode === 'daily') {
      const stats = loadStats();
      if (stats.savedDaily && stats.savedDaily.date === puzzle.date) {
        results = stats.savedDaily.results;
        receipts = stats.savedDaily.receipts || [];
        totalScore = stats.savedDaily.score;
        depthReadout.textContent = `${totalScore} ${UNIT}`;
        lastTierReadout.textContent = 'COMPLETE';
        renderDots();
        trench.dropTo(totalScore, 'shellion', `${totalScore} ${UNIT}`, () => {});
        renderDebrief(stats.savedDaily.debrief);
        return;
      }
    }

    results = [];
    currentIndex = 0;
    renderDots();
    setStage('intro');
  }

  modeDailyBtn.addEventListener('click', () => loadMode('daily'));
  modePracticeBtn.addEventListener('click', () => loadMode('practice'));

  function startRun() {
    if (!puzzle || !puzzle.prompts || !puzzle.prompts.length) return;
    currentIndex = 0;
    totalScore = 0;
    results = [];
    receipts = [];
    trench.reset(false);
    depthReadout.textContent = `0 ${UNIT}`;
    lastTierReadout.textContent = 'ACTIVE';
    lastTierReadout.className = 'hud-tier';
    showPrompt();
  }

  function renderDots() {
    historyDots.innerHTML = '';
    const count = puzzle?.prompts?.length || 7;
    for (let i = 0; i < count; i++) {
      const dot = document.createElement('div');
      dot.className = 'h-dot';
      if (results[i]) {
        dot.classList.add(TIER_MAP[results[i].tier]?.bg || 'bg-blocked');
      } else if (phase === 'round' && i === currentIndex) {
        dot.classList.add('active');
      }
      historyDots.appendChild(dot);
    }
  }

  function showPrompt() {
    setStage('round');
    submitting = false;
    answerInput.disabled = false;
    submitBtn.disabled = false;
    answerInput.value = '';

    const p = puzzle.prompts[currentIndex];
    roundCounter.textContent = `PROMPT ${currentIndex + 1} / ${puzzle.prompts.length}`;
    roundDomain.textContent = p.domain.toUpperCase();
    promptText.textContent = p.text;
    renderDots();

    const seconds = puzzle.roundSeconds || 25;
    const durationMs = seconds * 1000;
    roundDeadline = performance.now() + durationMs;
    radarWrap.classList.remove('urgent');
    timerText.textContent = String(seconds);

    let lastWhole = seconds;
    clearInterval(timerHandle);
    timerHandle = setInterval(() => {
      const rem = Math.max(0, roundDeadline - performance.now());
      const whole = Math.ceil(rem / 1000);
      timerText.textContent = String(whole);

      if (whole <= 5 && whole !== lastWhole && whole > 0) {
        radarWrap.classList.add('urgent');
        window.ShellionAudio.tick();
      }
      lastWhole = whole;

      if (rem <= 0) {
        clearInterval(timerHandle);
        submitAnswer('');
      }
    }, 60);

    setTimeout(() => answerInput.focus(), 20);
  }

  async function submitAnswer(raw) {
    if (submitting || phase !== 'round') return;
    submitting = true;
    clearInterval(timerHandle);
    answerInput.disabled = true;
    submitBtn.disabled = true;

    const p = puzzle.prompts[currentIndex];
    let data;
    try {
      const res = await fetch('/api/submit', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          date: puzzle.date,
          mode,
          promptId: p.id,
          answer: raw,
        }),
      });
      data = await res.json();
    } catch {
      data = {
        matched: false,
        tier: 'blocked',
        tierName: 'Blocked',
        score: 0,
        displayAnswer: raw || '(error)',
        quip: 'Connection error while grading payload.',
        receipt: '',
      };
    }

    totalScore += data.score || 0;
    results.push({
      promptId: p.id,
      domain: p.domain,
      promptText: p.text,
      rawAnswer: raw,
      ...data,
    });
    if (data.receipt) receipts.push(data.receipt);

    const tMeta = TIER_MAP[data.tier] || TIER_MAP.blocked;
    renderDots();
    depthReadout.textContent = `${totalScore} ${UNIT}`;
    lastTierReadout.textContent = tMeta.name.toUpperCase();
    lastTierReadout.className = `hud-tier ${tMeta.cls}`;

    setStage('plunging');

    const dropLabel = data.score > 0 ? `+${data.score} ${UNIT} · ${tMeta.name.toUpperCase()}` : 'BLOCKED';
    trench.dropTo(totalScore, data.tier, dropLabel, () => {
      fbIcon.innerHTML = window.ShellionSprites.tierSvg(data.tier, 36);
      fbTier.textContent = `${tMeta.name.toUpperCase()} · +${data.score} ${UNIT}`;
      fbTier.className = `fb-tier ${tMeta.cls}`;
      fbAnswer.textContent = data.matched
        ? `Matched: ${data.displayAnswer}`
        : `Dropped: ${data.displayAnswer}`;
      fbQuip.textContent = data.quip || '';

      nextBtn.textContent = currentIndex + 1 >= puzzle.prompts.length
        ? 'DEBRIEF [ENTER]'
        : 'NEXT [ENTER]';
      setStage('landed');
    });
  }

  answerForm.addEventListener('submit', (e) => {
    e.preventDefault();
    submitAnswer(answerInput.value.trim());
  });

  async function advanceRound() {
    if (phase !== 'landed') return;
    currentIndex += 1;
    if (currentIndex < puzzle.prompts.length) {
      showPrompt();
      return;
    }

    let debrief = null;
    try {
      const res = await fetch('/api/debrief', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          date: puzzle.date,
          mode,
          receipts,
          totalScore,
        }),
      });
      if (res.ok) {
        debrief = await res.json();
      }
    } catch {
      debrief = null;
    }

    if (mode === 'daily') {
      saveDailyCompletion(puzzle.date, totalScore, results, debrief, receipts);
    }
    renderDebrief(debrief);
  }

  nextBtn.addEventListener('click', advanceRound);
  startBtn.addEventListener('click', startRun);
  playPracticeBtn.addEventListener('click', () => loadMode('practice').then(startRun));

  document.addEventListener('keydown', (e) => {
    if (!ranksModal.classList.contains('hidden')) {
      if (e.key === 'Escape') ranksModal.classList.add('hidden');
      return;
    }
    if (!helpModal.classList.contains('hidden')) {
      if (e.key === 'Escape') helpModal.classList.add('hidden');
      return;
    }
    if (e.key === 'Enter') {
      if (phase === 'intro') {
        e.preventDefault();
        startRun();
      } else if (phase === 'landed') {
        e.preventDefault();
        advanceRound();
      }
    }
  });

  function renderDebrief(debrief) {
    setStage('debrief');
    shareConfirm.classList.add('hidden');
    debriefKicker.textContent = mode === 'daily'
      ? `DAILY BREACH #${puzzle.dayNumber} COMPLETE`
      : 'PRACTICE BREACH COMPLETE';
    debriefTotal.textContent = String(totalScore);

    const verdictText = debrief?.verdict?.verdict || (
      totalScore >= 450 ? 'One in a Shellion. Ring-0 trench dweller.' :
      totalScore >= 351 ? 'Kernel depth. Seriously deep clearance.' :
      totalScore >= 251 ? 'Deep Cut. Past the encrypted layer.' :
      totalScore >= 151 ? 'Operator. Solid field execution.' :
      'Surface. Plenty of trench left below.'
    );
    debriefVerdict.textContent = verdictText;

    // Leaderboard submission bar (Daily Breach only, when verified receipts exist)
    if (mode === 'daily' && receipts.length === 7) {
      lbSubmitBox.classList.remove('hidden');
      const stats = loadStats();
      if (stats.lbSubmittedDate === puzzle.date) {
        lbForm.classList.add('hidden');
        lbStatusMsg.classList.remove('hidden', 'err');
        lbStatusMsg.innerHTML = `<span>Posted as <strong>${escapeHtml(stats.lbHandle || 'player')}</strong> (Rank #${Number(stats.lbRank) || '?'})</span>`;
      } else {
        lbForm.classList.remove('hidden');
        lbStatusMsg.classList.add('hidden');
        lbHandleInput.value = stats.lbHandle || '';
        lbSubmitBtn.disabled = false;
      }
    } else {
      lbSubmitBox.classList.add('hidden');
    }

    debriefList.innerHTML = '';
    results.forEach((r, idx) => {
      const tMeta = TIER_MAP[r.tier] || TIER_MAP.blocked;
      const pDebrief = debrief?.prompts?.[r.promptId];

      const card = document.createElement('div');
      card.className = 'debrief-item';
      card.innerHTML = `
        <div class="debrief-item-top">
          <div class="debrief-item-left">
            ${window.ShellionSprites.tierSvg(r.tier, 28)}
            <div style="min-width:0">
              <div class="debrief-q">${idx + 1}. ${escapeHtml(r.promptText)}</div>
              <div class="debrief-a">
                <span class="${tMeta.cls}">${tMeta.name}</span> · ${escapeHtml(r.displayAnswer)}
                ${pDebrief ? ` · <span style="opacity:0.75">[view ${Number(pDebrief.totalAccepted) || 0} accepted]</span>` : ''}
              </div>
            </div>
          </div>
          <div class="debrief-pts ${tMeta.cls}">+${r.score} ${UNIT}</div>
        </div>
      `;

      if (pDebrief && pDebrief.tiers) {
        const drawer = document.createElement('div');
        drawer.className = 'debrief-drawer hidden';
        const order = ['shellion', 'kernel', 'deepcut', 'operator', 'honeypot', 'surface'];
        drawer.innerHTML = order
          .filter((tk) => (pDebrief.tiers[tk] || []).length > 0)
          .map((tk) => {
            const tm = TIER_MAP[tk];
            const vals = pDebrief.tiers[tk].slice(0, 12).map(escapeHtml).join(', ');
            return `
              <div class="tier-row-list">
                <span class="tier-row-tag ${tm.cls}">${tm.name} (${tm.pts})</span>
                <span class="tier-row-vals">${vals}</span>
              </div>
            `;
          })
          .join('');
        card.appendChild(drawer);
        card.querySelector('.debrief-item-top').addEventListener('click', () => {
          drawer.classList.toggle('hidden');
        });
      }

      debriefList.appendChild(card);
    });
  }

  lbForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const handle = lbHandleInput.value.trim();
    if (!/^[A-Za-z0-9_.\-]{2,18}$/.test(handle)) {
      lbStatusMsg.textContent = 'Handle must be 2-18 chars (letters, numbers, _, -, .).';
      lbStatusMsg.classList.remove('hidden');
      lbStatusMsg.classList.add('err');
      return;
    }
    lbSubmitBtn.disabled = true;
    lbStatusMsg.classList.add('hidden');
    try {
      const res = await fetch('/api/leaderboard', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ handle, receipts }),
      });
      const out = await res.json();
      if (!res.ok) {
        lbStatusMsg.textContent = out.error || 'Could not post score.';
        lbStatusMsg.classList.remove('hidden');
        lbStatusMsg.classList.add('err');
        lbSubmitBtn.disabled = false;
        return;
      }
      const stats = loadStats();
      localStorage.setItem('shellion:stats', JSON.stringify({
        ...stats,
        lbHandle: handle,
        lbSubmittedDate: puzzle.date,
        lbRank: out.rank,
      }));
      lbForm.classList.add('hidden');
      lbStatusMsg.classList.remove('hidden', 'err');
      lbStatusMsg.innerHTML = `<span>Posted! Today's Rank: <strong>#${Number(out.rank) || '?'}</strong></span>`;
    } catch {
      lbStatusMsg.textContent = 'Network error posting score.';
      lbStatusMsg.classList.remove('hidden');
      lbStatusMsg.classList.add('err');
      lbSubmitBtn.disabled = false;
    }
  });

  shareBtn.addEventListener('click', async () => {
    const blocks = {
      blocked: '░',
      surface: '▒',
      honeypot: '▒',
      operator: '▓',
      deepcut: '▓',
      kernel: '█',
      shellion: '◆',
    };
    const row = results.map((r) => `${blocks[r.tier] || '░'} +${r.score} ${UNIT}`).join(' | ');
    const header = mode === 'daily'
      ? `SHELLION #${puzzle.dayNumber} · ${totalScore} ${UNIT} / 700 ${UNIT}`
      : `SHELLION PRACTICE · ${totalScore} ${UNIT} / 700 ${UNIT}`;
    const bar = results.map((r) => blocks[r.tier] || '░').join('');
    const text = `${header}\n[${bar}]\n${row}`;
    try {
      await navigator.clipboard.writeText(text);
      shareConfirm.classList.remove('hidden');
    } catch {
      shareConfirm.textContent = text;
      shareConfirm.classList.remove('hidden');
    }
  });

  function escapeHtml(s) {
    return String(s || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  loadMode('daily');
})();
