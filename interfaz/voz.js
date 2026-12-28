// Detecta cuándo hablas y envía ese fragmento al núcleo, que lo convierte en texto en este PC. El silencio nunca sale de aquí.
const Voz = (() => {
  let ctx, flujo, activo = false, pulsado = false, piso = .004, prev = [], frase = null, silencio = 0, voz = 0, ventana = 0, hablado = '', cola = 0;
  const cb = { orden() {}, llamada() {}, nivel() {}, error() {}, hablando() {}, transcribir: null };
  const wav = (partes) => { const n = partes.reduce((a, p) => a + p.length, 0), b = new DataView(new ArrayBuffer(44 + n * 2)), s = (o, t) => [...t].forEach((c, i) => b.setUint8(o + i, c.charCodeAt(0))); s(0, 'RIFF'); b.setUint32(4, 36 + n * 2, true); s(8, 'WAVEfmt '); b.setUint32(16, 16, true); b.setUint16(20, 1, true); b.setUint16(22, 1, true); b.setUint32(24, 16000, true); b.setUint32(28, 32000, true); b.setUint16(32, 2, true); b.setUint16(34, 16, true); s(36, 'data'); b.setUint32(40, n * 2, true); let o = 44; for (const p of partes) for (const v of p) { b.setInt16(o, Math.max(-1, Math.min(1, v)) * 32767, true); o += 2; } return b.buffer; };
  function trozo(m) {
    const rms = Math.sqrt(m.reduce((a, v) => a + v * v, 0) / m.length); cb.nivel(rms * 8);
    const habla = rms > Math.max(.011, piso * 3.2);
    if (frase) { frase.push(m); silencio = habla ? 0 : silencio + 1; if (habla) voz++; if ((!pulsado && silencio > 22) || frase.length > 375) terminar(); return; }
    if (!habla) piso = piso * .97 + rms * .03;
    prev.push(m); if (prev.length > 12) prev.shift();
    voz = habla ? voz + 1 : 0; if (voz >= 3 || pulsado) { frase = prev; prev = []; silencio = 0; }
  }
  async function terminar() {
    const f = frase, util = voz, directo = pulsado || Date.now() < ventana; frase = null; voz = 0; silencio = 0;
    if (!f || util < 6 || cola > 1) return; // ruido corto
    cola++;
    try {
      const interrumpia = speechSynthesis.speaking, r = await cb.transcribir(wav(f)); if (!r.texto) return;
      const plano = (t) => t.toLowerCase().normalize('NFD').replace(/[^a-z0-9 ]/g, '').trim();
      if (hablado && plano(hablado).includes(plano(r.texto))) return; // es su propia voz
      if (r.orden !== null) { callar(); if (r.orden) cb.orden(r.orden); else { ventana = Date.now() + 8000; cb.llamada(); } } else if (directo && !interrumpia) cb.orden(r.texto);
    } catch (e) { cb.error(e.message); } finally { cola--; }
  }
  async function encender() {
    if (flujo) return;
    flujo = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
    ctx = new AudioContext({ sampleRate: 16000 }); await ctx.audioWorklet.addModule('/captura.js');
    const n = new AudioWorkletNode(ctx, 'captura', { numberOfOutputs: 0 }); n.port.onmessage = (e) => trozo(e.data); ctx.createMediaStreamSource(flujo).connect(n);
  }
  function apagar() { flujo?.getTracks().forEach((t) => t.stop()); ctx?.close(); flujo = ctx = frase = null; prev = []; voz = 0; }
  function callar() { speechSynthesis.cancel(); hablado = ''; cb.hablando(false); }
  function decir(t, nombre) {
    callar(); if (!t) return; const u = new SpeechSynthesisUtterance(t), v = speechSynthesis.getVoices().filter((y) => y.lang.startsWith('es'));
    u.voice = v.find((y) => y.name === nombre) || v.find((y) => /pablo|raul|alvaro|jorge|alex/i.test(y.name)) || v[0] || null; u.lang = u.voice?.lang || 'es-ES'; u.pitch = .6; u.rate = 1.03; hablado = t; cb.hablando(true);
    const fin = () => { clearTimeout(k); if (hablado === t) { hablado = ''; ventana = Date.now() + 7000; cb.hablando(false); } }, k = setTimeout(fin, 5000 + t.length * 110); u.onend = u.onerror = fin; u.onboundary = () => cb.nivel(.8); speechSynthesis.speak(u);
  }
  return { cb, decir, callar, get activo() { return activo; }, async escuchar(si) { if (si) await encender(); else if (!pulsado) apagar(); activo = si; },
    async pulsar(si) { if (si) { await encender(); pulsado = true; } else { const f = terminar(); pulsado = false; await f; if (!activo) apagar(); } }, voces: () => speechSynthesis.getVoices().filter((y) => y.lang.startsWith('es')).map((y) => y.name) };
})();
