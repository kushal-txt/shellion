/* Full-viewport deep-sea ocean renderer, glowing Kali tool icons & highlighted tier lines */
window.ShellionTrench = (() => {
  const MAX_DEPTH = 700;
  const PX_PER_UNIT = 11;
  const INTRO_Y = 148; // hovers above intro text
  const TOP_PAD = 335; // hovers in clear open water well below prompt text

  const TIER_LEVELS = [
    { id: 'surface', name: 'SURFACE', pts: 10, color: '#a8bddb' },
    { id: 'honeypot', name: 'HONEYPOT', pts: 15, color: '#d0dff5' },
    { id: 'operator', name: 'OPERATOR', pts: 30, color: '#5ce4f0' },
    { id: 'deepcut', name: 'DEEP CUT', pts: 60, color: '#a3f7ff' },
    { id: 'kernel', name: 'KERNEL', pts: 85, color: '#a6baff' },
    { id: 'shellion', name: 'ONE IN A SHELLION', pts: 100, color: '#f2c85b' },
  ];

  const TIER_COLOR = {
    blocked: '#e06363',
    surface: '#a8bddb',
    honeypot: '#d0dff5',
    operator: '#5ce4f0',
    deepcut: '#a3f7ff',
    kernel: '#a6baff',
    shellion: '#f2c85b',
  };

  // Prioritize Hydra, John, Hashcat, Medusa, MSFConsole, Wireshark, Nmap
  const OCEAN_TOOLS = [
    '/ores/hydra.svg',
    '/ores/john.svg',
    '/ores/hashcat.svg',
    '/ores/medusa.svg',
    '/ores/msfconsole.svg',
    '/ores/wireshark.svg',
    '/ores/nmap.svg',
  ];

  function depthToY(units) {
    return TOP_PAD + units * PX_PER_UNIT;
  }

  function hashNoise(n) {
    const x = Math.sin(n * 127.1 + 311.7) * 43758.5453;
    return x - Math.floor(x);
  }

  class TrenchEngine {
    constructor(canvas) {
      this.canvas = canvas;
      this.ctx = canvas.getContext('2d');

      this.terminalSprite = window.ShellionSprites.gridToCanvas(
        window.ShellionSprites.TERMINAL_DROP,
        2.5
      );

      this.tierSprites = {};
      for (const t of TIER_LEVELS) {
        this.tierSprites[t.id] = window.ShellionSprites.gridToCanvas(
          window.ShellionSprites.TIER_GRIDS[t.id],
          1.5
        );
      }

      this.toolImages = OCEAN_TOOLS.map((src) => {
        const img = new Image();
        img.src = src;
        return img;
      });

      this.depth = 0;
      this.inIntro = true;
      this.w = 1280;
      this.h = 720;

      this.shellX = 640;
      this.shellY = INTRO_Y;
      this.targetIdleY = INTRO_Y;
      this.shellAngle = 0;
      this.cameraY = 0;
      this.targetCameraY = 0;

      this.vy = 0;
      this.targetY = TOP_PAD;
      this.dropping = false;
      this.dropTier = 'surface';
      this.onLanded = null;
      this.blockedAnim = 0;

      this.bubbles = [];
      this.drifters = [];
      this.sparks = [];
      this.trail = [];
      this.tierLines = [];
      this.markers = [];
      this.shake = 0;

      this._resize = this._resize.bind(this);
      window.addEventListener('resize', this._resize);
      this._resize();

      this._loop = this._loop.bind(this);
      this._lastTs = performance.now();
      requestAnimationFrame(this._loop);
    }

    _resize() {
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      const cw = window.innerWidth;
      const ch = window.innerHeight;
      this.canvas.width = Math.round(cw * dpr);
      this.canvas.height = Math.round(ch * dpr);
      this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      this.w = cw;
      this.h = ch;
      this._buildOceanLife();
      if (!this.dropping) {
        this.shellX = this.w / 2;
      }
    }

    _buildOceanLife() {
      const totalY = depthToY(MAX_DEPTH + 140);

      this.bubbles = [];
      for (let i = 0; i < 95; i++) {
        this.bubbles.push({
          x: hashNoise(i * 13.7) * this.w,
          y: hashNoise(i * 29.3) * totalY,
          r: 1.5 + hashNoise(i * 5.1) * 3.0,
          speed: 14 + hashNoise(i * 7.9) * 22,
          sway: 0.6 + hashNoise(i * 17.3) * 1.3,
          phase: hashNoise(i * 3.7) * Math.PI * 2,
          alpha: 0.14 + hashNoise(i * 11.1) * 0.22,
        });
      }

      // Sparse, clearly visible Kali tool icons drifting gently (3-4 on screen at a time)
      this.drifters = [];
      const count = 20;
      for (let i = 0; i < count; i++) {
        const y = 160 + (i / count) * (totalY - 300);
        const sideLeft = i % 2 === 0;
        const laneW = Math.max(90, this.w * 0.28);
        const x = sideLeft
          ? 64 + hashNoise(i * 19.7) * laneW
          : this.w - 64 - hashNoise(i * 23.3) * laneW;
        const dir = sideLeft ? 1 : -1;
        this.drifters.push({
          imgIdx: i % this.toolImages.length,
          x,
          y,
          vx: dir * (7 + hashNoise(i * 9.3) * 7),
          size: 32,
          bobAmp: 5 + hashNoise(i * 7.1) * 5,
          phase: hashNoise(i * 11.9) * Math.PI * 2,
        });
      }
    }

    setMode(isIntro) {
      this.inIntro = isIntro;
      if (!this.dropping) {
        this.targetIdleY = isIntro ? INTRO_Y : depthToY(this.depth);
      }
    }

    reset(isIntro = true) {
      this.depth = 0;
      this.inIntro = isIntro;
      this.shellX = this.w / 2;
      this.targetIdleY = isIntro ? INTRO_Y : TOP_PAD;
      this.shellY = this.targetIdleY;
      this.shellAngle = 0;
      this.cameraY = 0;
      this.targetCameraY = 0;
      this.dropping = false;
      this.blockedAnim = 0;
      this.sparks = [];
      this.trail = [];
      this.tierLines = [];
      this.markers = [];
      this.shake = 0;
    }

    dropTo(newDepth, tier, labelText, onLanded) {
      this.inIntro = false;
      const prevDepth = this.depth;
      const clamped = Math.max(0, Math.min(MAX_DEPTH, newDepth));
      this.dropTier = tier;
      this.onLanded = onLanded || null;

      this.tierLines = TIER_LEVELS.map((tl, idx) => ({
        ...tl,
        idx,
        y: depthToY(prevDepth + tl.pts),
        passed: false,
        flash: 0,
      }));

      if (tier === 'blocked' || clamped <= prevDepth) {
        this.blockedAnim = 0.55;
        this.shake = 5;
        this._spawnSplash(this.shellX, this.shellY + 14, '#e06363', 18);
        window.ShellionAudio.land('blocked');
        this.markers.push({
          y: this.shellY,
          tier: 'blocked',
          text: labelText || 'BLOCKED',
        });
        setTimeout(() => {
          if (this.onLanded) {
            const cb = this.onLanded;
            this.onLanded = null;
            cb();
          }
        }, 650);
        return;
      }

      this.depth = clamped;
      this.targetY = depthToY(clamped);
      this.targetIdleY = this.targetY;
      this.dropping = true;

      const tierBoost = tier === 'shellion' ? 1.18 : tier === 'kernel' ? 1.12 : tier === 'deepcut' ? 1.06 : 1.0;
      this.vy = 115 * tierBoost;
      this.pendingMarker = {
        y: this.targetY,
        tier,
        text: labelText,
      };
      this._spawnSplash(this.shellX, this.shellY, TIER_COLOR[tier] || '#5ce4f0', 14);
      window.ShellionAudio.launch();
    }

    _spawnSplash(x, y, color, count = 12) {
      for (let i = 0; i < count; i++) {
        const angle = Math.random() * Math.PI * 2;
        const spd = 45 + Math.random() * 140;
        this.sparks.push({
          x,
          y,
          vx: Math.cos(angle) * spd,
          vy: Math.sin(angle) * spd - 45,
          life: 0.45 + Math.random() * 0.35,
          maxLife: 0.8,
          size: Math.random() < 0.5 ? 2 : 3,
          color,
        });
      }
    }

    _loop(ts) {
      const dt = Math.min(0.05, Math.max(0.001, (ts - this._lastTs) / 1000));
      this._lastTs = ts;
      this._update(dt, ts / 1000);
      this._render(ts / 1000);
      requestAnimationFrame(this._loop);
    }

    _update(dt, timeSec) {
      if (this.shake > 0) this.shake = Math.max(0, this.shake - dt * 18);
      if (this.blockedAnim > 0) this.blockedAnim = Math.max(0, this.blockedAnim - dt);

      const totalY = depthToY(MAX_DEPTH + 140);
      for (const b of this.bubbles) {
        b.y -= b.speed * dt;
        if (b.y < 20) b.y = totalY - 10;
      }

      for (const dr of this.drifters) {
        dr.x += dr.vx * dt;
        if (dr.vx > 0 && dr.x > this.w + 50) dr.x = -50;
        if (dr.vx < 0 && dr.x < -50) dr.x = this.w + 50;
      }

      if (this.dropping) {
        const remaining = this.targetY - this.shellY;
        const accel = this.dropTier === 'shellion' ? 125 : 95;
        const maxVy = this.dropTier === 'shellion' ? 290 : 245;
        this.vy = Math.min(maxVy, this.vy + accel * dt);

        // Smooth ease-out as the shell approaches its landing depth
        const decelFactor = remaining < 70 ? Math.max(0.28, remaining / 70) : 1.0;
        const stepY = Math.min(remaining, this.vy * decelFactor * dt);
        this.shellY += stepY;
        this.shellX = this.w / 2 + Math.sin(timeSec * 4.5) * 12;
        this.shellAngle = Math.sin(timeSec * 4.5) * 0.09;

        const trailColor = TIER_COLOR[this.dropTier] || '#5ce4f0';

        for (const tl of this.tierLines) {
          if (!tl.passed && this.shellY >= tl.y) {
            tl.passed = true;
            tl.flash = 0.65;
            this._spawnSplash(this.shellX, tl.y, tl.color, 12);
            window.ShellionAudio.tierPass(tl.idx);
          }
        }

        this.trail.push({
          x: this.shellX + (Math.random() - 0.5) * 12,
          y: this.shellY - 8,
          life: 0.75,
          color: trailColor,
        });

        if (this.shellY >= this.targetY - 0.5) {
          this.shellY = this.targetY;
          this.targetIdleY = this.targetY;
          this.shellX = this.w / 2;
          this.dropping = false;
          this.vy = 0;
          this.shellAngle = 0;
          this.shake = this.dropTier === 'shellion' ? 6 : 3;
          this._spawnSplash(this.shellX, this.shellY + 8, trailColor, 20);
          if (this.pendingMarker) {
            this.markers.push(this.pendingMarker);
            this.pendingMarker = null;
          }
          window.ShellionAudio.land(this.dropTier);
          if (this.onLanded) {
            const cb = this.onLanded;
            this.onLanded = null;
            cb();
          }
        }
      } else {
        this.shellX = this.w / 2;
        this.shellY += (this.targetIdleY - this.shellY) * Math.min(1, dt * 8);
      }

      // Keep camera placing the Terminal Shell cleanly in lower-center below question/landed text
      const desiredCam = this.inIntro
        ? 0
        : Math.max(0, this.shellY - this.h * 0.52);
      this.targetCameraY = desiredCam;
      this.cameraY += (this.targetCameraY - this.cameraY) * Math.min(1, dt * 7);

      for (let i = this.sparks.length - 1; i >= 0; i--) {
        const s = this.sparks[i];
        s.x += s.vx * dt;
        s.y += s.vy * dt;
        s.vy -= 40 * dt;
        s.life -= dt;
        if (s.life <= 0) this.sparks.splice(i, 1);
      }
      for (let i = this.trail.length - 1; i >= 0; i--) {
        this.trail[i].y -= 28 * dt;
        this.trail[i].life -= dt;
        if (this.trail[i].life <= 0) this.trail.splice(i, 1);
      }
      for (const tl of this.tierLines) {
        if (tl.flash > 0) tl.flash = Math.max(0, tl.flash - dt);
      }
    }

    _render(timeSec) {
      const ctx = this.ctx;
      ctx.imageSmoothingEnabled = false;
      ctx.clearRect(0, 0, this.w, this.h);

      const depthFactor = Math.min(1, this.cameraY / depthToY(MAX_DEPTH));
      const topR = Math.round(9 - depthFactor * 6);
      const topG = Math.round(32 - depthFactor * 22);
      const topB = Math.round(58 - depthFactor * 38);
      const botR = Math.round(4 - depthFactor * 2);
      const botG = Math.round(15 - depthFactor * 10);
      const botB = Math.round(32 - depthFactor * 20);

      const bg = ctx.createLinearGradient(0, 0, 0, this.h);
      bg.addColorStop(0, `rgb(${topR}, ${topG}, ${topB})`);
      bg.addColorStop(1, `rgb(${botR}, ${botG}, ${botB})`);
      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, this.w, this.h);

      ctx.save();
      const sx = this.shake > 0 ? (Math.random() - 0.5) * this.shake : 0;
      const sy = this.shake > 0 ? (Math.random() - 0.5) * this.shake : 0;
      ctx.translate(Math.round(sx), Math.round(-this.cameraY + sy));

      // Surface sun rays
      if (this.cameraY < 750) {
        ctx.save();
        for (let r = 0; r < 5; r++) {
          const rx = this.w * (0.16 + r * 0.17) + Math.sin(timeSec * 0.4 + r) * 18;
          const grad = ctx.createLinearGradient(rx, 0, rx + 70, 720);
          grad.addColorStop(0, 'rgba(92, 228, 240, 0.10)');
          grad.addColorStop(1, 'rgba(92, 228, 240, 0)');
          ctx.fillStyle = grad;
          ctx.beginPath();
          ctx.moveTo(rx - 22, 0);
          ctx.lineTo(rx + 28, 0);
          ctx.lineTo(rx + 120, 720);
          ctx.lineTo(rx + 20, 720);
          ctx.closePath();
          ctx.fill();
        }
        ctx.restore();
      }

      // Ocean depth grid lines
      const marginX = Math.max(20, (this.w - Math.min(720, this.w * 0.84)) / 2);
      ctx.font = '15px VT323, monospace';
      for (let b = 0; b <= MAX_DEPTH + 100; b += 50) {
        const y = depthToY(b);
        if (y < this.cameraY - 40 || y > this.cameraY + this.h + 40) continue;
        ctx.strokeStyle = 'rgba(92, 228, 240, 0.09)';
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(marginX, y);
        ctx.lineTo(this.w - marginX, y);
        ctx.stroke();
        ctx.fillStyle = 'rgba(140, 175, 206, 0.38)';
        ctx.fillText(`${b} KB`, marginX, y - 5);
      }

      // Sparse drifting Kali tool icons with soft backlit water halo so dark icons never vanish
      for (const dr of this.drifters) {
        if (dr.y < this.cameraY - 60 || dr.y > this.cameraY + this.h + 60) continue;
        const img = this.toolImages[dr.imgIdx];
        if (!img || !img.complete || img.naturalWidth <= 0) continue;
        const bobY = Math.sin(timeSec * 1.1 + dr.phase) * dr.bobAmp;
        const cx = Math.round(dr.x);
        const cy = Math.round(dr.y + bobY);

        ctx.save();
        // Subtle submerged halo so dark icons remain legible without looking over-highlighted
        const halo = ctx.createRadialGradient(cx, cy, 3, cx, cy, 21);
        halo.addColorStop(0, 'rgba(170, 215, 245, 0.14)');
        halo.addColorStop(0.65, 'rgba(92, 228, 240, 0.05)');
        halo.addColorStop(1, 'rgba(92, 228, 240, 0)');
        ctx.fillStyle = halo;
        ctx.beginPath();
        ctx.arc(cx, cy, 21, 0, Math.PI * 2);
        ctx.fill();

        ctx.globalAlpha = 0.58;
        ctx.drawImage(img, cx - dr.size / 2, cy - dr.size / 2, dr.size, dr.size);
        ctx.restore();
      }

      // Rising bubbles
      for (const b of this.bubbles) {
        if (b.y < this.cameraY - 20 || b.y > this.cameraY + this.h + 20) continue;
        const bx = b.x + Math.sin(timeSec * b.sway + b.phase) * 8;
        ctx.strokeStyle = `rgba(149, 239, 247, ${b.alpha})`;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.arc(bx, b.y, b.r, 0, Math.PI * 2);
        ctx.stroke();
      }

      // Highlighted Tier Threshold Lines across the ocean
      ctx.font = '20px VT323, monospace';
      for (const tl of this.tierLines) {
        if (tl.y < this.cameraY - 60 || tl.y > this.cameraY + this.h + 60) continue;

        ctx.save();
        ctx.strokeStyle = tl.color;
        ctx.globalAlpha = tl.passed ? 1.0 : 0.78;
        ctx.lineWidth = tl.passed ? 2.5 : 2;
        if (tl.passed || tl.flash > 0) {
          ctx.shadowColor = tl.color;
          ctx.shadowBlur = 12;
        }
        ctx.setLineDash([8, 6]);
        ctx.beginPath();
        ctx.moveTo(marginX, tl.y);
        ctx.lineTo(this.w - marginX, tl.y);
        ctx.stroke();
        ctx.setLineDash([]);

        const label = `${tl.name} · +${tl.pts} KB`;
        const tw = ctx.measureText(label).width;
        const badgeW = tw + 38;
        const bx = this.w - marginX - badgeW;
        const by = tl.y - 28;

        ctx.fillStyle = tl.passed ? 'rgba(10, 24, 44, 0.96)' : 'rgba(8, 18, 34, 0.92)';
        ctx.fillRect(bx, by, badgeW, 26);
        ctx.strokeStyle = tl.color;
        ctx.lineWidth = tl.passed || tl.flash > 0 ? 2 : 1.5;
        ctx.strokeRect(bx, by, badgeW, 26);

        const sprite = this.tierSprites[tl.id];
        if (sprite) ctx.drawImage(sprite, bx + 5, by + 3, 20, 20);
        ctx.fillStyle = tl.color;
        ctx.fillText(label, bx + 30, by + 19);
        ctx.restore();
      }

      // Previous landed markers
      ctx.font = '16px VT323, monospace';
      for (const mk of this.markers) {
        if (mk.y < this.cameraY - 40 || mk.y > this.cameraY + this.h + 40) continue;
        const c = TIER_COLOR[mk.tier] || '#5ce4f0';
        ctx.fillStyle = c;
        ctx.globalAlpha = 0.9;
        ctx.fillText(mk.text, marginX, mk.y - 6);
        ctx.globalAlpha = 1;
      }

      // Bubble wake trail behind falling Terminal Shell
      for (const tr of this.trail) {
        ctx.globalAlpha = Math.max(0, tr.life * 0.8);
        ctx.strokeStyle = tr.color;
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.arc(tr.x, tr.y, 2.5, 0, Math.PI * 2);
        ctx.stroke();
      }
      ctx.globalAlpha = 1;

      // Water splash bubbles
      for (const sp of this.sparks) {
        ctx.globalAlpha = Math.max(0, sp.life / sp.maxLife);
        ctx.fillStyle = sp.color;
        ctx.fillRect(Math.round(sp.x), Math.round(sp.y), sp.size, sp.size);
      }
      ctx.globalAlpha = 1;

      // Falling Terminal Shell (cleanly unobstructed below prompt/intro)
      const hoverY = this.dropping ? 0 : Math.sin(timeSec * 3.0) * 3.5;
      const blockedOffset = this.blockedAnim > 0 ? -Math.sin(this.blockedAnim * 20) * 8 : 0;
      ctx.save();
      ctx.translate(Math.round(this.shellX), Math.round(this.shellY + hoverY + blockedOffset));
      ctx.rotate(this.shellAngle);
      ctx.drawImage(this.terminalSprite, -20, -20);
      ctx.restore();

      ctx.restore();
    }
  }

  return { TrenchEngine };
})();
