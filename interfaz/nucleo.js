// El núcleo muestra el estado real: reposo, escucha, trabajo y habla. Se detiene si no se ve o si estás jugando.
const Nucleo = (() => {
  const c = document.getElementById('nucleo'), x = c.getContext('2d'), quieto = matchMedia('(prefers-reduced-motion:reduce)').matches;
  const N = 420, P = Array.from({ length: N }, (_, i) => { const y = 1 - 2 * (i + .5) / N, a = i * 2.39996, r = Math.sqrt(1 - y * y); return [Math.cos(a) * r, y, Math.sin(a) * r, (i * 7919 % 1000) / 1000]; });
  let W = 1, H = 1, modo = 'reposo', animar = true, e = .1, rot = 0, nivel = 0, t0 = 0, cambio = 0;
  const META = { reposo: .1, escucha: .35, piensa: .75, habla: .55, error: .02 };
  function medir() { const q = Math.min(devicePixelRatio || 1, 2); W = c.clientWidth; H = c.clientHeight; c.width = W * q; c.height = H * q; x.setTransform(q, 0, 0, q, 0, 0); pintar(0); }
  function pintar(dt) {
    if (W < 2) return;
    e += (META[modo] + nivel * .5 - e) * (dt ? .1 : 1); nivel *= .86; rot += dt * (.12 + e * (modo === 'piensa' ? 1.9 : .6));
    x.clearRect(0, 0, W, H);
    const X = W / 2, Y = H * .47, R = Math.min(W * .34, H * .3), v = modo === 'error' ? .35 : 1;
    const g = x.createRadialGradient(X, Y, 0, X, Y, R * 2.3); g.addColorStop(0, `rgba(240,32,45,${(.2 + e * .34) * v})`); g.addColorStop(.45, `rgba(120,8,18,${(.13 + e * .12) * v})`); g.addColorStop(1, 'rgba(60,0,6,0)');
    x.fillStyle = g; x.fillRect(0, 0, W, H);
    const cs = Math.cos(rot), sn = Math.sin(rot);
    for (const p of P) { // láminas orientadas alrededor del iris
      const k = R * (1 + e * .3 * Math.sin(p[3] * 40 + rot * (3 + p[3] * 5))), a = p[0] * cs - p[2] * sn, z0 = p[0] * sn + p[2] * cs, y = p[1] * .93 - z0 * .36, z = z0 * .93 + p[1] * .36, s = 1 / (1.7 - z * .55), px = X + a * k * s * 1.25, py = Y + y * k * s * 1.25, an = Math.atan2(y, a) + 1.57, l = (2 + p[3] * 11) * s * (.7 + e), dx = Math.cos(an) * l, dy = Math.sin(an) * l;
      x.strokeStyle = z > .55 ? `rgba(255,225,220,${(.3 + e * .6) * v})` : `rgba(240,32,45,${(.1 + (z + 1) * .28) * v})`; x.lineWidth = Math.max(.7, s * 1.7); x.beginPath(); x.moveTo(px - dx, py - dy); x.lineTo(px + dx, py + dy); x.stroke();
    }
    for (let i = 0; i < 3; i++) { const r = R * (1.42 + i * .1), a = rot * (i % 2 ? -.7 : .5) + i * 2; x.strokeStyle = `rgba(${i ? '240,32,45' : '246,241,241'},${(i ? .55 - i * .12 : .5) * v})`; x.lineWidth = [1, 5, 1.5][i]; for (let q = 0; q < [2, 3, 1][i]; q++) { const b = a + q * 6.283 / [2, 3, 1][i]; x.beginPath(); x.arc(X, Y, r, b, b + [2.6, .5 + e * .7, 4.6][i]); x.stroke(); } }
    x.fillStyle = `rgba(255,236,232,${(.72 + e * .28) * v})`; x.beginPath(); x.ellipse(X, Y, R * (.1 + e * .1), R * (.1 + e * .1) * (modo === 'piensa' ? .55 : 1), 0, 0, 7); x.fill();
  }
  function ciclo(t) { requestAnimationFrame(ciclo); if (document.hidden || quieto || !c.offsetParent || (!animar && t - cambio > 900) || t - t0 < 32) return; pintar(Math.min(.06, (t - t0) / 1000)); t0 = t; }
  addEventListener('resize', medir); new ResizeObserver(medir).observe(c); requestAnimationFrame(ciclo);
  return { modo(m) { if (m !== modo) { modo = m; cambio = performance.now(); if (quieto) pintar(0); } }, animar(v) { animar = v; }, nivel(n) { nivel = Math.max(nivel, Math.min(1, n)); } };
})();
