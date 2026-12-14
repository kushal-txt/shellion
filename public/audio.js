/* Zero-dependency Web Audio synth SFX for Shellion */
window.ShellionAudio = (() => {
  let ctx = null;
  let muted = localStorage.getItem('shellion:muted') === '1';

  function ensureCtx() {
    if (muted) return null;
    if (!ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return null;
      ctx = new AC();
    }
    if (ctx.state === 'suspended') {
      ctx.resume().catch(() => {});
    }
    return ctx;
  }

  function tone(freq0, freq1, dur = 0.08, type = 'square', peak = 0.06) {
    const c = ensureCtx();
    if (!c) return;
    const now = c.currentTime;
    const osc = c.createOscillator();
    const gain = c.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq0, now);
    if (freq1 !== freq0) {
      osc.frequency.exponentialRampToValueAtTime(Math.max(30, freq1), now + dur);
    }
    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.linearRampToValueAtTime(peak, now + 0.006);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + dur);
    osc.connect(gain);
    gain.connect(c.destination);
    osc.start(now);
    osc.stop(now + dur + 0.01);
  }

  const TIER_NOTES = [261.6, 311.1, 392.0, 466.2, 587.3, 784.0];

  return {
    isMuted: () => muted,
    toggleMute() {
      muted = !muted;
      localStorage.setItem('shellion:muted', muted ? '1' : '0');
      if (!muted) tone(520, 680, 0.06, 'triangle', 0.05);
      return muted;
    },
    chirp() {
      tone(520, 760, 0.07, 'square', 0.04);
    },
    launch() {
      tone(340, 180, 0.14, 'triangle', 0.06);
    },
    wallHit(speedRatio = 1) {
      const f = 140 + Math.min(180, speedRatio * 85);
      tone(f, 70, 0.055, 'square', 0.045);
    },
    tierPass(idx = 0) {
      const f = TIER_NOTES[Math.min(TIER_NOTES.length - 1, Math.max(0, idx))];
      tone(f, f * 1.12, 0.08, 'triangle', 0.045);
    },
    land(tier) {
      if (tier === 'blocked') {
        tone(160, 70, 0.22, 'sawtooth', 0.055);
      } else if (tier === 'shellion') {
        tone(523, 523, 0.09, 'triangle', 0.06);
        setTimeout(() => tone(659, 659, 0.09, 'triangle', 0.06), 80);
        setTimeout(() => tone(784, 1046, 0.22, 'triangle', 0.07), 160);
      } else if (tier === 'kernel' || tier === 'deepcut') {
        tone(392, 587, 0.14, 'triangle', 0.06);
      } else {
        tone(300, 420, 0.11, 'triangle', 0.05);
      }
    },
    tick() {
      tone(880, 880, 0.025, 'square', 0.02);
    },
  };
})();
