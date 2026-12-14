/* Hand-crafted 16x16 pixel-art sprites: Terminal Shell mascot + minimal geometric cyber tier badges */
window.ShellionSprites = (() => {
  const PALETTES = {
    K: '#06090f', // dark outline
    S: '#0b1019', // CRT dark screen
    M: '#26344a', // bezel slate
    L: '#8c9db8', // light slate
    W: '#e8eef7', // crisp white highlight
    C: '#56d4e0', // primary cyber cyan
    D: '#2a7886', // deep cyan
    B: '#95eff7', // bright cyan glow
    I: '#8fa6ff', // kernel indigo
    G: '#e5b84b', // gold (One in a Shellion)
    Y: '#fff0b3', // gold highlight
    O: '#9a7121', // gold shadow
    R: '#d65a5a', // muted coral red
    P: '#7a2b2b', // dark red shadow
  };

  // 16x16 Terminal Shell (>_ prompt inside CRT window)
  const TERMINAL_MASCOT_A = [
    '................',
    '.KKKKKKKKKKKKKK.',
    'KMMMMMMMMMMMMMMK',
    'KMRGCMMMMMMMMMMK',
    'KKKKKKKKKKKKKKKK',
    'KSSSSSSSSSSSSSSK',
    'KSSCCSSSSSSSSSSK',
    'KSSSCCSSSSSSSSSK',
    'KSSSSCCSSSSSSSSK',
    'KSSSCCSSSSSSSSSK',
    'KSSCCSSBBBBSSSSK',
    'KSSSSSSSSSSSSSSK',
    'KMMMMMMMMMMMMMMK',
    '.KKKKKKKKKKKKKK.',
    '...KK......KK...',
    '..KKK......KKK..',
  ];

  const TERMINAL_MASCOT_B = [
    '.KKKKKKKKKKKKKK.',
    'KMMMMMMMMMMMMMMK',
    'KMRGCMMMMMMMMMMK',
    'KKKKKKKKKKKKKKKK',
    'KSSSSSSSSSSSSSSK',
    'KSSBBSSSSSSSSSSK',
    'KSSSBBSSSSSSSSSK',
    'KSSSSBBSSSSSSSSK',
    'KSSSBBSSSSSSSSSK',
    'KSSBBSSSSSSSSSSK',
    'KSSSSSSSSSSSSSSK',
    'KMMMMMMMMMMMMMMK',
    '.KKKKKKKKKKKKKK.',
    '...KK......KK...',
    '...KK......KK...',
    '................',
  ];

  // Falling Terminal Shell sprite in the ocean
  const TERMINAL_DROP = [
    '..KKKKKKKKKKKK..',
    '.KCCCCCCCCCCCCK.',
    'KCMMMMMMMMMMMMCK',
    'KCRGCSSSSSSSSSCK',
    'KCKKKKKKKKKKKKCK',
    'KCSSSSSSSSSSSSCK',
    'KCSSWCSSSSSSSSCK',
    'KCSSSWCSSSSSSSCK',
    'KCSSSSWCSSSSSSCK',
    'KCSSSWCSSSSSSSCK',
    'KCSSWCSSBBBBSSCK',
    'KCSSSSSSSSSSSSCK',
    '.KCCCCCCCCCCCCK.',
    '..KKKKKKKKKKKK..',
    '................',
    '................',
  ];

  // Minimal geometric pixel badges for tiers (zero emoji/animal faces)
  const TIER_GRIDS = {
    // 0: Red firewall X-block
    blocked: [
      '................',
      '..KKKKKKKKKKKK..',
      '.KPPPPPPPPPPPPK.',
      '.KPRRRRRRRRRRPK.',
      '.KPRRWRRRRWRRPK.',
      '.KPRRRWRRWRRRPK.',
      '.KPRRRRWRRRRRPK.',
      '.KPRRRWRRWRRRPK.',
      '.KPRRWRRRRWRRPK.',
      '.KPRRRRRRRRRRPK.',
      '.KPPPPPPPPPPPPK.',
      '..KKKKKKKKKKKK..',
      '................',
      '................',
      '................',
      '................',
    ],
    // 10: Single wave / surface bar
    surface: [
      '................',
      '................',
      '................',
      '................',
      '..KKKKKKKKKKKK..',
      '.KLLLLLLLLLLLLK.',
      '.KLLSSSSSSSSLLK.',
      '.KLLLLLLLLLLLLK.',
      '..KKKKKKKKKKKK..',
      '................',
      '..KKKKKKKKKKKK..',
      '.KMMMMMMMMMMMMK.',
      '..KKKKKKKKKKKK..',
      '................',
      '................',
      '................',
    ],
    // 15: Hex decoy octagon
    honeypot: [
      '................',
      '....KKKKKKKK....',
      '...KLLLLLLLLK...',
      '..KLLMMMMMMLLK..',
      '.KLLMSSSSSSMLLK.',
      '.KLLMSWWWWSMLLK.',
      '.KLLMSWWWWSMLLK.',
      '.KLLMSSSSSSMLLK.',
      '..KLLMMMMMMLLK..',
      '...KLLLLLLLLK...',
      '....KKKKKKKK....',
      '................',
      '................',
      '................',
      '................',
      '................',
    ],
    // 30: Terminal chevron >_
    operator: [
      '................',
      '..KKKKKKKKKKKK..',
      '.KDDDDDDDDDDDDK.',
      '.KDSSSSSSSSSSDK.',
      '.KDSCCSSSSSSSDK.',
      '.KDSSCCSSSSSSDK.',
      '.KDSSSCCSSSSSDK.',
      '.KDSSCCSSSSSSDK.',
      '.KDSCCSSBBBBSDK.',
      '.KDSSSSSSSSSSDK.',
      '.KDDDDDDDDDDDDK.',
      '..KKKKKKKKKKKK..',
      '................',
      '................',
      '................',
      '................',
    ],
    // 60: Cyan diamond node
    deepcut: [
      '.......KK.......',
      '......KBBK......',
      '.....KBCCBK.....',
      '....KBCWWCBK....',
      '...KBCWWWWCBK...',
      '..KBCWWWWWWCBK..',
      '.KBCWWBBBBWWCBK.',
      '..KBCWWBBWWCBK..',
      '...KBCWWWWCBK...',
      '....KBCWWCBK....',
      '.....KBCCBK.....',
      '......KDDK......',
      '.......KK.......',
      '................',
      '................',
      '................',
    ],
    // 85: Indigo kernel core cube
    kernel: [
      '.....KKKKKK.....',
      '...KKIIIIIIKK...',
      '..KIIWWWWWWIIK..',
      '.KIIISSSSSSIIIK.',
      '.KIISWIIIIWSIIK.',
      '.KIISIIIIIIISIK.',
      '.KIISIIWWIIISIK.',
      '.KIISIIIIIIISIK.',
      '.KIISWIIIIWSIIK.',
      '.KIIISSSSSSIIIK.',
      '..KIIIIIIIIIIK..',
      '...KKIIIIIIKK...',
      '.....KKKKKK.....',
      '................',
      '................',
      '................',
    ],
    // 100: Gold Ring-0 gem terminal
    shellion: [
      '......KKKK......',
      '.....KYYYYK.....',
      '....KYGGGGYK....',
      '..KKGGGGGGGGKK..',
      '.KGGSSSSSSSSGGK.',
      '.KGSGGSSSSSSGGK.',
      '.KGSSGGSSSSSGGK.',
      '.KGSSGGGYYYYGGK.',
      '.KGGSSSSSSSSGGK.',
      '..KKGGGGGGGGKK..',
      '....KGOOOOGK....',
      '.....KGGGGK.....',
      '......KKKK......',
      '................',
      '................',
      '................',
    ],
  };

  function gridToSvg(grid, sizePx = 32, extraClass = '') {
    const rows = grid.length;
    const cols = grid[0].length;
    let rects = '';
    for (let y = 0; y < rows; y++) {
      const row = grid[y];
      for (let x = 0; x < cols; x++) {
        const color = PALETTES[row[x]];
        if (color) {
          rects += `<rect x="${x}" y="${y}" width="1" height="1" fill="${color}"/>`;
        }
      }
    }
    const cls = extraClass ? ` class="${extraClass}"` : '';
    return `<svg${cls} viewBox="0 0 ${cols} ${rows}" width="${sizePx}" height="${sizePx}" shape-rendering="crispEdges" aria-hidden="true">${rects}</svg>`;
  }

  function gridToCanvas(grid, scale = 3) {
    const rows = grid.length;
    const cols = grid[0].length;
    const c = document.createElement('canvas');
    c.width = cols * scale;
    c.height = rows * scale;
    const ctx = c.getContext('2d');
    for (let y = 0; y < rows; y++) {
      for (let x = 0; x < cols; x++) {
        const color = PALETTES[grid[y][x]];
        if (color) {
          ctx.fillStyle = color;
          ctx.fillRect(x * scale, y * scale, scale, scale);
        }
      }
    }
    return c;
  }

  return {
    TERMINAL_MASCOT_A,
    TERMINAL_MASCOT_B,
    TERMINAL_DROP,
    TIER_GRIDS,
    gridToSvg,
    gridToCanvas,
    tierSvg(tierId, sizePx = 28) {
      return gridToSvg(TIER_GRIDS[tierId] || TIER_GRIDS.surface, sizePx);
    },
  };
})();
