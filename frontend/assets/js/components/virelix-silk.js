// Virelix "Living Silk" — homepage hero artwork. Vanilla ES module, no dependencies.
// Decorative only: strands, nodes and words do not represent search data.
// mountSilk(canvas, { reduced, colorVar, labelVar, words })
//   Elements inside canvas.parentElement marked [data-silk-clear] are kept quiet (masked);
//   elements marked [data-silk-avoid] are kept free of labels and damp the pointer response.
// Returns { refresh(), setReduced(bool), destroy() }

const WORDS = ['Curiosity', 'Questions', 'Discovery', 'Learning', 'Sources', 'Evidence', 'Knowledge', 'Understanding'];
const SAMPLES = 44, MAX_LABELS = 3, R_ATTRACT = 130, R_LABEL = 150;
const rnd = (i, k = 0) => { const x = Math.sin(i * 127.1 + k * 311.7) * 43758.5453; return x - Math.floor(x); };
const ease = (a, b, k) => a + (b - a) * k;

function buildStrands() {
  const S = [];
  // Upper ribbon: rises from left-centre to the top-right, twisting so strands cross.
  for (let i = 0; i < 26; i++) {
    const s = (i / 25) * 2 - 1, z = i % 6 === 0 ? 1 : rnd(i, 1) < 0.3 ? 0.3 : 0.62;
    S.push({ z, f: (u, t) => {
      const c = 0.40 - 0.36 * u + 0.07 * Math.sin(u * 3.6 + 0.4 + t * 0.05);
      const w = 0.035 + 0.11 * Math.pow(1 - u, 1.4) + 0.02 * u;
      return c + w * s * Math.cos(u * 4.2 + rnd(i, 2) * 0.9 + t * 0.07) + 0.008 * Math.sin(u * 9 + i);
    }, x0: -0.06, x1: 1.06 });
  }
  // Lower ribbon: wide sweep across the bottom with a gentle dip.
  for (let i = 0; i < 22; i++) {
    const s = (i / 21) * 2 - 1, z = i % 5 === 2 ? 1 : rnd(i, 3) < 0.35 ? 0.3 : 0.62;
    S.push({ z, f: (u, t) => {
      const c = 0.80 + 0.05 * Math.sin(u * 4.4 - 1.2 + t * 0.04) - 0.06 * u;
      const w = 0.06 + 0.06 * Math.sin(u * 3.1 + 0.6) ** 2;
      return c + w * s * Math.cos(u * 3.4 + 1.1 + rnd(i, 4) * 0.8 - t * 0.06);
    }, x0: -0.06, x1: 1.06 });
  }
  // Background drift lines and a few cross threads to weave the two ribbons together.
  for (let i = 0; i < 9; i++) {
    const o = rnd(i, 5);
    S.push({ z: 0.22, f: (u, t) => 0.12 + o * 0.8 + 0.09 * Math.sin(u * 2.2 + o * 6 + t * 0.03) - 0.12 * u, x0: -0.06, x1: 1.06 });
  }
  for (let i = 0; i < 7; i++) {
    const xb = 0.12 + i * 0.13 + rnd(i, 6) * 0.05;
    S.push({ z: 0.3, cross: true, f: (u, t) => xb + 0.09 * Math.sin(u * 2.6 + i + t * 0.03) + 0.07 * (u - 0.5), x0: -0.04, x1: 1.04 });
  }
  return S;
}

export function mountSilk(canvas, options = {}) {
  const o = { colorVar: '--ink', labelVar: '--ink2', words: WORDS, ...options };
  const ctx = canvas.getContext('2d');
  if (!ctx) return { refresh() {}, setReduced() {}, destroy() {} };
  const host = canvas.closest('[data-silk-host]') || canvas.parentElement;
  const S = buildStrands();
  let reduced = o.reduced ?? matchMedia('(prefers-reduced-motion: reduce)').matches;
  let W = 0, H = 0, raf = 0, last = 0, visible = true, col = '#222', lab = '#555';
  let px = -1e5, py = -1e5, active = false, damp = 1, tx = 0, ty = 0, ttx = 0, tty = 0;
  let clear = null, avoid = [], nodes = [], pulses = [], lastPulse = 0, idle = 0;
  const t0 = performance.now();
  S.forEach((s) => { s.p = new Float32Array(SAMPLES * 2); s.d = new Float32Array(SAMPLES * 2); s.v = new Float32Array(SAMPLES * 2); s.near = 1e9; s.em = 0; });

  function readColors() {
    const cs = getComputedStyle(document.documentElement);
    col = cs.getPropertyValue(o.colorVar).trim() || '#222';
    lab = cs.getPropertyValue(o.labelVar).trim() || '#555';
  }
  function measure() {
    const r = canvas.getBoundingClientRect();
    const rel = (e, pad) => { const b = e.getBoundingClientRect(); return { x: b.left - r.left - pad, y: b.top - r.top - pad, w: b.width + pad * 2, h: b.height + pad * 2 }; };
    const c = host.querySelector('[data-silk-clear]');
    clear = c ? rel(c, 0) : null;
    avoid = [...host.querySelectorAll('[data-silk-avoid]')].map((e) => rel(e, 14));
  }
  function size() {
    const r = canvas.getBoundingClientRect(), dpr = Math.min(2, window.devicePixelRatio || 1);
    W = r.width; H = r.height;
    canvas.width = Math.max(1, Math.round(W * dpr)); canvas.height = Math.max(1, Math.round(H * dpr));
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    measure(); rest(reduced ? 18 : (performance.now() - t0) / 1000); findNodes();
  }
  function rest(t) {
    for (const s of S) for (let k = 0; k < SAMPLES; k++) {
      const u = k / (SAMPLES - 1), a = s.x0 + (s.x1 - s.x0) * u;
      if (s.cross) { s.p[k * 2] = s.f(u, t) * W; s.p[k * 2 + 1] = a * H; }
      else { s.p[k * 2] = a * W; s.p[k * 2 + 1] = s.f(u, t) * H; }
    }
  }
  // Projected point: rest + spring displacement + depth parallax + slight perspective skew.
  function X(s, k) { const x = s.p[k * 2], y = s.p[k * 2 + 1]; return x + s.d[k * 2] + (s.z - 0.55) * 18 * tx + (y / H - 0.5) * 7 * tx; }
  function Y(s, k) { const x = s.p[k * 2], y = s.p[k * 2 + 1]; return y + s.d[k * 2 + 1] + (s.z - 0.55) * 14 * ty - (x / W - 0.5) * 5 * ty; }
  function inClear(x, y, m = 1) {
    if (!clear) return false;
    const cx = clear.x + clear.w / 2, cy = clear.y + clear.h / 2;
    return ((x - cx) / (clear.w * 0.56 * m)) ** 2 + ((y - cy) / (clear.h * 0.62 * m)) ** 2 < 1;
  }
  function findNodes() {
    const out = [], fg = S.filter((s) => s.z >= 0.6);
    for (let a = 0; a < fg.length; a++) for (let b = a + 1; b < fg.length; b++) {
      const A = fg[a], B = fg[b];
      for (let i = 0; i < SAMPLES - 1; i++) {
        const ax = A.p[i * 2], ay = A.p[i * 2 + 1], bx = A.p[i * 2 + 2], by = A.p[i * 2 + 3];
        const lo = Math.max(0, i - 2), hi = Math.min(SAMPLES - 1, i + 3);
        for (let j = lo; j < hi; j++) {
          const cx = B.p[j * 2], cy = B.p[j * 2 + 1], dx = B.p[j * 2 + 2], dy = B.p[j * 2 + 3];
          const den = (bx - ax) * (dy - cy) - (by - ay) * (dx - cx);
          if (!den) continue;
          const t = ((cx - ax) * (dy - cy) - (cy - ay) * (dx - cx)) / den, q = ((cx - ax) * (by - ay) - (cy - ay) * (bx - ax)) / den;
          if (t < 0 || t > 1 || q < 0 || q > 1) continue;
          const x = ax + (bx - ax) * t, y = ay + (by - ay) * t;
          if (x < 8 || y < 8 || x > W - 8 || y > H - 8 || inClear(x, y, 1.05)) continue;
          if (out.some((n) => Math.hypot(n.x - x, n.y - y) < 30)) continue;
          out.push({ s: A, k: i, f: t, x, y, a: 0, ta: 0 });
        }
      }
    }
    out.forEach((n, i) => { n.word = o.words[Math.floor(rnd(i, 9) * o.words.length)]; });
    nodes = out.slice(0, 180);
  }
  function step(t) {
    rest(t);
    tx = ease(tx, ttx, 0.05); ty = ease(ty, tty, 0.05);
    const R2 = R_ATTRACT * R_ATTRACT;
    for (const s of S) {
      let near = 1e9;
      for (let k = 0; k < SAMPLES; k++) {
        const i = k * 2, x = s.p[i] + s.d[i], y = s.p[i + 1] + s.d[i + 1];
        let gx = 0, gy = 0;
        if (active) {
          const dx = px - x, dy = py - y, d2 = dx * dx + dy * dy;
          if (d2 < near) near = d2;
          if (d2 < R2 * 4) { const fall = Math.exp(-d2 / R2), d = Math.sqrt(d2) || 1, m = Math.min(16 * s.z * damp, d * 0.5) * fall; gx = (dx / d) * m; gy = (dy / d) * m; }
        }
        s.v[i] = (s.v[i] + (gx - s.d[i]) * 0.07) * 0.8; s.v[i + 1] = (s.v[i + 1] + (gy - s.d[i + 1]) * 0.07) * 0.8;
        s.d[i] += s.v[i]; s.d[i + 1] += s.v[i + 1];
      }
      s.near = Math.sqrt(near);
      s.em = ease(s.em, active ? Math.exp(-((s.near / 110) ** 2)) * damp : 0, 0.08);
    }
  }
  function nodePos(n) {
    const s = n.s, k = n.k;
    n.x = X(s, k) + (X(s, k + 1) - X(s, k)) * n.f; n.y = Y(s, k) + (Y(s, k + 1) - Y(s, k)) * n.f;
  }
  function chooseLabels() {
    const shown = [], used = new Set();
    ctx.font = '500 12px Inter, ui-sans-serif, system-ui, sans-serif';
    const fits = (n) => {
      const w = ctx.measureText(n.word).width, b = { x: n.x + 8, y: n.y - 18, w: w + 4, h: 16 };
      if (b.x < 6 || b.y < 6 || b.x + b.w > W - 6 || b.y + b.h > H - 6) return null;
      const hit = (r) => b.x < r.x + r.w && b.x + b.w > r.x && b.y < r.y + r.h && b.y + b.h > r.y;
      if (avoid.some(hit) || inClear(b.x + b.w / 2, b.y + b.h / 2, 1.1) || shown.some((s) => hit({ x: s.b.x - 10, y: s.b.y - 8, w: s.b.w + 20, h: s.b.h + 16 }))) return null;
      return b;
    };
    // Keep labels already fading in, so they don't flicker between nodes.
    const cand = nodes.filter((n) => n.a > 0.05).concat(nodes.filter((n) => n.a <= 0.05));
    for (const n of nodes) n.ta = 0;
    const score = (n) => (active ? Math.hypot(n.x - px, n.y - py) : 1e9);
    cand.sort((a, b) => (b.a > 0.05) - (a.a > 0.05) || score(a) - score(b));
    for (const n of cand) {
      if (shown.length >= MAX_LABELS) break;
      const near = active && damp > 0.5 && score(n) < R_LABEL;
      if (!near && !(n.a > 0.05 && active && score(n) < R_LABEL * 1.3)) continue;
      if (used.has(n.word)) continue;
      const b = fits(n); if (!b) continue;
      n.ta = 1; n.b = b; shown.push(n); used.add(n.word);
    }
  }
  function staticLabels() {
    for (const n of nodes) n.ta = 0;
    const pick = [], used = new Set();
    ctx.font = '500 12px Inter, ui-sans-serif, system-ui, sans-serif';
    const order = [...nodes].sort((a, b) => a.y - b.y);
    for (const n of order) {
      if (pick.length >= 2 || used.has(n.word)) continue;
      const w = ctx.measureText(n.word).width, b = { x: n.x + 8, y: n.y - 18, w: w + 4, h: 16 };
      const hit = (r) => b.x < r.x + r.w && b.x + b.w > r.x && b.y < r.y + r.h && b.y + b.h > r.y;
      if (b.x < 6 || b.y < 6 || b.y + b.h > H - 6 || b.x + b.w > W - 6 || avoid.some(hit) || pick.some((p) => Math.abs(p.x - n.x) < Math.min(220, W * 0.42))) continue;
      n.ta = 0.75; n.a = 0.75; n.b = b; pick.push(n); used.add(n.word);
    }
  }
  function strokeStrand(s, k0 = 0, k1 = SAMPLES - 1) {
    ctx.beginPath(); ctx.moveTo(X(s, k0), Y(s, k0));
    for (let k = k0 + 1; k < k1; k++) { const mx = (X(s, k) + X(s, k + 1)) / 2, my = (Y(s, k) + Y(s, k + 1)) / 2; ctx.quadraticCurveTo(X(s, k), Y(s, k), mx, my); }
    ctx.lineTo(X(s, k1), Y(s, k1)); ctx.stroke();
  }
  function draw(now) {
    ctx.clearRect(0, 0, W, H);
    ctx.strokeStyle = col; ctx.fillStyle = col; ctx.lineCap = 'round';
    for (const s of S) {
      const base = s.z >= 1 ? 0.34 : s.z >= 0.6 ? 0.17 : s.cross ? 0.09 : 0.08;
      ctx.globalAlpha = Math.min(0.75, base * (1 + 1.6 * s.em));
      ctx.lineWidth = s.z >= 1 ? 0.9 : s.z >= 0.6 ? 0.6 : 0.5;
      strokeStrand(s);
    }
    pulses = pulses.filter((p) => now - p.t0 < 1500);
    ctx.lineWidth = 1.3;
    for (const p of pulses) {
      const age = (now - p.t0) / 1500, reach = Math.round(age * SAMPLES * 0.7), a = 0.55 * (1 - age);
      for (const dir of [-1, 1]) {
        const h = p.k + dir * reach, k0 = Math.max(0, Math.min(h, h - dir * 4)), k1 = Math.min(SAMPLES - 1, Math.max(h, h - dir * 4));
        if (k1 - k0 < 1) continue;
        ctx.globalAlpha = a; strokeStrand(p.s, k0, k1);
      }
    }
    // Both drawing paths project the nodes before selecting their labels.
    for (const n of nodes) {
      const glow = active ? Math.exp(-(((n.x - px) ** 2 + (n.y - py) ** 2) / 9000)) * damp : 0;
      ctx.globalAlpha = 0.22 + 0.6 * glow + 0.4 * n.a;
      ctx.beginPath(); ctx.arc(n.x, n.y, 1.1 + 0.9 * glow, 0, Math.PI * 2); ctx.fill();
    }
    if (clear) {
      ctx.globalAlpha = 1; ctx.globalCompositeOperation = 'destination-out';
      const cx = clear.x + clear.w / 2, cy = clear.y + clear.h / 2;
      ctx.save(); ctx.translate(cx, cy); ctx.scale(clear.w * 0.62, clear.h * 0.7);
      const g = ctx.createRadialGradient(0, 0, 0, 0, 0, 1); g.addColorStop(0, 'rgba(0,0,0,.94)'); g.addColorStop(0.62, 'rgba(0,0,0,.82)'); g.addColorStop(1, 'rgba(0,0,0,0)');
      ctx.fillStyle = g; ctx.beginPath(); ctx.arc(0, 0, 1, 0, Math.PI * 2); ctx.fill(); ctx.restore();
      ctx.globalCompositeOperation = 'source-over';
    }
    ctx.font = '500 12px Inter, ui-sans-serif, system-ui, sans-serif'; ctx.textBaseline = 'alphabetic'; ctx.fillStyle = lab;
    const labels = [];
    for (const n of nodes) {
      n.a = ease(n.a, n.ta, 0.08);
      if (n.a >= 0.02 && n.b) labels.push(n);
    }
    labels.sort((a, b) => b.a - a.a);
    const drawn = [];
    for (const n of labels) {
      if (drawn.length === MAX_LABELS) break;
      const hit = (r) => n.b.x < r.x + r.w && n.b.x + n.b.w > r.x && n.b.y < r.y + r.h && n.b.y + n.b.h > r.y;
      if (avoid.some(hit) || drawn.some(hit)) continue;
      drawn.push(n.b);
      ctx.globalAlpha = n.a; ctx.fillText(n.word, n.b.x + 2, n.b.y + 12);
    }
    ctx.globalAlpha = 1;
  }
  function frame(now) {
    raf = requestAnimationFrame(frame);
    const busy = active || pulses.length || Math.abs(tx - ttx) > 0.002;
    if (!busy && now - last < 1000 / 30) return;
    last = now;
    step((now - t0) / 1000);
    for (const n of nodes) nodePos(n);
    chooseLabels();
    draw(now);
  }
  function drawStatic() {
    active = false; tx = ty = ttx = tty = 0; pulses = [];
    S.forEach((s) => { s.d.fill(0); s.v.fill(0); s.em = 0; });
    rest(18); findNodes(); for (const n of nodes) nodePos(n); staticLabels(); draw(performance.now());
  }
  function start() {
    cancelAnimationFrame(raf);
    raf = 0;
    if (!visible || document.hidden) return;
    if (reduced) { drawStatic(); }
    else raf = requestAnimationFrame(frame);
  }

  const onMove = (e) => {
    if (!visible || document.hidden || reduced || e.pointerType === 'touch') return;
    const r = canvas.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
    active = x >= 0 && y >= 0 && x <= W && y <= H;
    if (!active) { ttx = tty = 0; return; }
    px = x; py = y; idle = performance.now();
    const over = avoid.some((a) => x > a.x && x < a.x + a.w && y > a.y && y < a.y + a.h);
    damp = over ? 0.25 : 1;
    ttx = ((x / W) - 0.5) * 2 * damp; tty = ((y / H) - 0.5) * 2 * damp;
    if (!over && idle - lastPulse > 650 && pulses.length < 2) {
      let best = null, bd = 50;
      for (const s of S) if (s.z >= 0.6 && s.near < bd) { bd = s.near; best = s; }
      if (best) {
        let bk = 0, bk2 = 1e9;
        for (let k = 0; k < SAMPLES; k++) { const d = (X(best, k) - x) ** 2 + (Y(best, k) - y) ** 2; if (d < bk2) { bk2 = d; bk = k; } }
        pulses.push({ s: best, k: bk, t0: idle }); lastPulse = idle;
      }
    }
  };
  const onLeave = () => { active = false; ttx = tty = 0; };

  readColors(); size();
  const ro = new ResizeObserver(() => { size(); if (reduced) drawStatic(); });
  ro.observe(canvas); host.querySelectorAll('[data-silk-clear],[data-silk-avoid]').forEach((e) => ro.observe(e));
  const io = new IntersectionObserver(([e]) => { visible = e.isIntersecting; start(); }); io.observe(canvas);
  document.addEventListener("visibilitychange", start);
  window.addEventListener('pointermove', onMove, { passive: true });
  document.documentElement.addEventListener('pointerleave', onLeave);
  window.addEventListener('blur', onLeave);
  const onScroll = () => { if (visible && !reduced) { measure(); onLeave(); } }; window.addEventListener('scroll', onScroll, { passive: true, capture: true });
  start();
  return {
    refresh() { readColors(); measure(); if (reduced) drawStatic(); },
    setReduced(b) { reduced = !!b; start(); },
    destroy() { document.removeEventListener("visibilitychange", start); cancelAnimationFrame(raf); ro.disconnect(); io.disconnect(); window.removeEventListener('pointermove', onMove); document.documentElement.removeEventListener('pointerleave', onLeave); window.removeEventListener('blur', onLeave); window.removeEventListener('scroll', onScroll, { capture: true }); },
  };
}
