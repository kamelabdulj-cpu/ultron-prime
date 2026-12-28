// Modelos: instala con un clic la voz, Image Studio y la IA local. Todo lo que se ve sale del núcleo.
(() => {
  const FASES = { preparando: 'Preparando', descargando: 'Descargando', comprobando: 'Comprobando que llegó bien', descomprimiendo: 'Descomprimiendo' };
  let turno = 0, V = null, R = null, firma = '';
  addEventListener('seccion', () => { turno++; });
  const gb = (b) => b >= 1e9 ? `${(b / 1e9).toFixed(1).replace('.', ',')} GB` : `${Math.max(1, Math.round(b / 1e6))} MB`;
  const falta = (s) => s < 90 ? 'menos de 2 min' : s < 5400 ? `unos ${Math.round(s / 60)} min` : `unas ${Math.round(s / 3600)} h`;
  const orden = async (d) => { const r = await api('modelos', d); if (r.text) mensaje(r.text); await refrescar(true); return r; };

  function marcha() {
    const t = V.trabajo, p = V.paquetes.find((x) => x.id === t.paquete), pct = t.total ? Math.min(100, Math.floor(100 * t.hecho / t.total)) : 0, medible = t.total > 0 && ['descargando', 'comprobando'].includes(t.fase);
    const hechas = p.piezas.filter((x) => x.listo).length, cola = t.cola.map((k) => V.paquetes.find((x) => x.id === k).nombre);
    return h('div', { className: 'mo-marcha' }, h('b', {}, `Instalando ${p.nombre}`), h('p', { className: 's' }, `${FASES[t.fase]}: ${t.pieza || '…'}. Archivo ${Math.min(hechas + 1, p.piezas.length)} de ${p.piezas.length}.`),
      medible ? h('progress', { max: 100, value: pct, 'aria-label': 'Avance del archivo' }) : h('progress', { 'aria-label': 'Trabajando' }),
      h('p', { className: 's' }, medible ? `${pct} %, ${gb(t.hecho)} de ${gb(t.total)}` : 'Tarda unos minutos.', t.fase === 'descargando' && t.velocidad ? `, a ${gb(t.velocidad)}/s. Para este paquete queda ${falta(p.pendiente / t.velocidad)}.` : ''),
      cola.length > 0 && h('p', { className: 's' }, `Después: ${cola.join(', ')}.`), h('div', { className: 'bot' }, boton('Pausar', () => orden({ accion: 'pausar' }))));
  }
  function ficha(p) {
    const t = V.trabajo, suyo = t.fase && (t.paquete === p.id || t.cola.includes(p.id));
    return h('div', { className: 'fila mo-ficha' }, h('div', {}, h('b', {}, p.nombre), ' ', est(p.listo ? 'Instalado' : suyo ? 'En marcha' : p.empezado ? 'A medias' : 'Sin instalar', p.listo ? 'si' : ''), h('p', {}, p.para),
      !p.listo && h('p', { className: 'mo-' + p.nivel }, p.consejo), h('small', {}, 'De: ', p.fuentes.map(([n, u], i) => [i ? ', ' : '', h('a', { href: u, target: '_blank', rel: 'noreferrer' }, n)])),
      h('details', {}, h('summary', {}, 'Ver archivos'), h('ul', {}, p.piezas.map((x) => h('li', {}, `${x.nombre}${x.bytes ? `, ${gb(x.bytes)}` : ''}${x.listo ? ', instalado' : ''}`))))),
    !p.listo && !suyo && boton(p.empezado ? `Continuar, ${gb(p.pendiente)}` : `Instalar, ${gb(p.pendiente)}`, () => orden({ accion: 'instalar', paquete: p.id })));
  }
  function pintar() {
    const c = h('input', { value: V.carpeta, maxLength: 240, spellcheck: false, autocomplete: 'off' }), rec = V.recomendado, eq = V.equipo, t = V.trabajo;
    R.replaceChildren(h('div', {}, cab('Modelos', 'Pulsa un botón y ULTRON descarga e instala todo solo. Si se corta, sigue donde quedó.'),
      t.error && h('p', { className: 'mo-no', role: 'alert' }, t.error),
      t.fase ? marcha() : rec.bytes > 0 && h('div', { className: 'bot' }, boton(`Instalar todo lo recomendado, ${gb(rec.bytes)}`, () => orden({ accion: 'instalar', paquete: 'recomendado' }), 'p')),
      h('p', { className: 's' }, `Tu PC: ${Math.round(eq.ram / 2 ** 30)} GB de memoria, ${eq.vram ? `gráfica NVIDIA de ${Math.round(eq.vram / 2 ** 30)} GB` : 'sin gráfica NVIDIA'} y ${gb(V.libre)} libres en el disco elegido.`),
      !t.fase && rec.bytes + V.margen > V.libre && h('p', { className: 'mo-justo' }, 'Todo lo recomendado no cabe en ese disco. Elige otro abajo o instala por partes.'),
      V.paquetes.map(ficha), h('h2', {}, 'Dónde se instalan'), h('div', { className: 'busca' }, h('label', {}, h('span', { className: 'mo-oculto' }, 'Carpeta de los modelos'), c), boton('Cambiar', () => orden({ accion: 'carpeta', ruta: c.value }))),
      h('p', { className: 's' }, 'Si tu disco principal está lleno, elige otro antes de instalar, por ejemplo D:\\ULTRON. Un SSD va mucho mejor. La voz se guarda siempre con los datos de ULTRON.')));
  }
  async function refrescar(ya) {
    V = await api('modelos'); const f = JSON.stringify({ ...V, libre: gb(V.libre) }); if (!R?.isConnected && !ya) return;
    if (f === firma || (!ya && R.contains(document.activeElement) && document.activeElement.tagName === 'INPUT')) return; firma = f;
    const abiertos = [...R.querySelectorAll('details')].map((d) => d.open); pintar(); R.querySelectorAll('details').forEach((d, i) => { d.open = !!abiertos[i]; });
  }
  window.SECCIONES = { ...window.SECCIONES, modelos: ['Modelos', async (P) => {
    const mio = ++turno; R = h('div', { className: 'mo' }); P.append(R); firma = ''; await refrescar(true);
    (async () => { while (mio === turno) { await new Promise((r) => setTimeout(r, V.trabajo.fase ? 1000 : 4000)); if (mio !== turno) return; if (!document.hidden) try { await refrescar(); } catch { /* sondear avisa si el núcleo no responde */ } } })();
  }] };
})();
