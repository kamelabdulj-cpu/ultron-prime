// Self-Awareness: pinta lo que devuelve /api/auto, sin deducir nada aquí. Lo que el núcleo no sabe se muestra como desconocido, con su motivo.
(() => {
  let turno = 0;   // cada visita a la sección tiene el suyo; al salir, las esperas antiguas se descartan
  addEventListener('seccion', (e) => { if (e.detail !== 'auto') turno++; });
  const gb = (b) => b == null ? 'desconocido' : (b / 1e9).toFixed(1).replace('.', ',') + ' GB';
  const clase = { funcionando: 'si', 'con fallos': 'mal' };
  const tabla = (cabezas, filas) => h('div', { className: 'auto-marco' }, h('table', { className: 'auto-tabla' }, h('thead', {}, h('tr', {}, cabezas.map((c) => h('th', { scope: 'col' }, c)))),
    h('tbody', {}, filas.map((f) => h('tr', {}, f.map((c, i) => h('td', { 'data-t': cabezas[i] }, c)))))));
  const dato = (t, v) => h('li', {}, h('span', {}, t), v);
  const situacion = (m) => m.incompleto ? est('Incompleto', 'mal') : m.instalado == null ? est('Sin comprobar') : est(m.cargado ? 'Cargado' : 'Instalado', m.cargado ? 'si' : '');

  function ahora(d) {
    const u = d.ahora, s = d.siguiente;
    return h('section', { className: 'auto-ahora' }, h('b', {}, u ? u.modelo || 'Modelo sin identificar' : s.modelo || 'Ningún modelo disponible'),
      h('p', {}, u ? `Respondió el último mensaje de la charla, ${hora(u.ts)}, a través de ${u.nombre}. ` + (u.servidor ? u.servidor === u.modelo ? 'El servidor confirmó ese modelo.' : `El servidor se identificó como ${u.servidor}.` : 'El servidor no informó de qué modelo exacto usó.')
        : s.proveedor ? `Atendería el próximo mensaje, a través de ${s.proveedor}. Desde que arrancó el núcleo no ha respondido nadie todavía.` : s.motivo),
      u && (!s.proveedor || s.modelo !== u.modelo) && h('p', {}, s.proveedor ? `El próximo mensaje lo atendería ${s.modelo}, de ${s.proveedor}.` : `Ahora no hay ninguno disponible: ${s.motivo}.`));
  }

  function pintar(R, d, refrescar) {
    const abiertos = new Set([...R.querySelectorAll('details[open]')].map((x) => x.dataset.k)), panel = $('panel'), alto = panel.scrollTop;
    const plegable = (k, titulo, ...hijos) => h('details', { className: 'auto', 'data-k': k, open: abiertos.has(k) }, h('summary', {}, titulo), hijos);
    const i = d.identidad, m = d.modos, s = d.salud, grupos = Object.groupBy ? Object.groupBy(d.herramientas, (x) => x.grupo) : d.herramientas.reduce((a, x) => ((a[x.grupo] ||= []).push(x), a), {});
    R.replaceChildren(); meter(R, cab('Self-Awareness', `${i.nombre} ${i.version}. Todo lo que ves aquí se lee del estado real del programa, no de lo que diga un modelo.`),
      h('div', { className: 'auto-pie' }, boton('Volver a explorar modelos', () => refrescar(true), 'p'), h('small', {}, `Última actualización: ${new Date(d.ts * 1000).toLocaleTimeString('es-PE')}`)),
      ahora(d),
      h('ul', { className: 'auto-modos' }, dato('Conversación', m.conversacion), dato('Perfil', m.perfil), dato('Elección de proveedor', m.ia), dato('Turbo', m.turbo ? 'activado' : 'desactivado'),
        dato('Modo desarrollador', m.sin_desarrollador || (m.desarrollador ? 'activado' : 'desactivado')), dato('Parada de emergencia', m.parada ? 'activa' : 'no')),
      m.conversacion !== 'IA normal' && h('p', { className: 's' }, 'Sin restricciones cambia lo que el modelo acepta conversar. No le da herramientas ni quita permisos o confirmaciones.'),
      h('h2', {}, 'Modelos locales'),
      d.modelos.lista.length ? tabla(['Modelo', 'Estado', 'Tamaño', 'Cuantización', 'Contexto', 'Uso'], d.modelos.lista.map((x) => [
        [x.nombre, h('small', {}, [x.origen, x.papel, x.clase !== 'conversación' && x.clase].filter(Boolean).join(', '))],
        [situacion(x), h('small', {}, x.incompleto || (x.configurado ? 'Configurado' : 'Sin configurar en ULTRON'))], gb(x.bytes), x.cuantizacion || 'desconocida',
        x.contexto ? x.contexto.toLocaleString('es-PE') : h('span', { title: x.sin_contexto }, 'desconocido'), x.usado ? `${x.usado.veces} ${x.usado.veces === 1 ? 'vez' : 'veces'}, ${hora(x.usado.ts)}` : 'Sin usar desde el arranque'])) : h('p', {}, 'No hay ningún modelo en el disco.'),
      d.modelos.fuentes.map((f) => h('p', { className: 's' }, est(`${f.nombre}: ${f.detalle}`, f.responde ? 'si' : ''))),
      h('h2', {}, 'Proveedores'),
      tabla(['Proveedor', 'Estado', 'Modelo configurado', 'Última respuesta'], d.proveedores.map((p) => [[p.nombre, h('small', {}, p.tipo + (p.herramientas ? ', con herramientas' : ', solo conversa'))],
        [est(p.disponible ? 'Disponible' : 'No disponible', p.disponible && p.usado ? 'si' : ''), h('small', {}, p.motivo + (p.en_modo ? '' : '; fuera del modo actual'))], p.modelo || 'ninguno', p.usado ? hora(p.usado) : 'Ninguna desde el arranque'])),
      h('h2', {}, 'Capacidades'),
      tabla(['Capacidad', 'Estado', 'Detalle'], d.capacidades.map((c) => [c.nombre, est(c.estado[0].toUpperCase() + c.estado.slice(1), clase[c.estado]), c.motivo || 'Comprobado con su último uso real'])),
      h('h2', {}, 'Agentes'), d.agentes.map((a) => h('div', { className: 'fila' }, h('div', {}, h('b', {}, a.nombre), h('small', { style: 'display:block' }, a.objetivo)), est(a.estado, ['Desconectado', 'Error'].includes(a.estado) ? 'mal' : 'si'))),
      h('h2', {}, 'Módulos'), d.modulos.map((x) => h('div', { className: 'fila' }, h('div', {}, h('b', {}, x.nombre), h('small', { style: 'display:block' }, x.error || 'Permisos dados: ' + (x.permisos.filter((p) => p.si).map((p) => p.texto).join('; ') || 'ninguno'))), est(x.estado, claseMod(x)))),
      h('h2', {}, `Herramientas (${d.herramientas.length})`), Object.entries(grupos).map(([g, l]) => plegable(g, `${g[0].toUpperCase() + g.slice(1)} (${l.length})`, h('ul', {}, l.map((x) => h('li', {}, x.texto, h('small', {}, x.solo_usuario ? ' · solo si lo ordenas tú' : x.lectura ? ' · solo lee' : '')))))),
      h('h2', {}, 'Salud del sistema'), h('ul', { className: 'auto-modos' }, dato('Procesador', `${s.cpu} %`), dato('Memoria', `${s.ram} %` + (s.memoria_libre ? `, ${gb(s.memoria_libre)} libres` : '')), dato('Disco', `${s.free_gb} GB libres`), s.battery != null && dato('Batería', `${s.battery} %`),
        dato('Fallos en la última hora', String(s.fallos)), dato('Python', i.python)));
    if (R.isConnected) panel.scrollTop = alto;
  }

  window.SECCIONES = { ...window.SECCIONES, auto: ['Self-Awareness', async (P) => {
    const mio = ++turno, vivo = () => mio === turno, R = h('div', { className: 'auto-hoja' }); let antes = ''; P.append(R);
    const refrescar = async (buscar) => { const d = await (buscar ? api('auto', { buscar: true }) : api('auto')); if (!vivo()) return;
      const firma = JSON.stringify({ ...d, ts: 0, salud: 0 }); if (!buscar && firma === antes && R.contains(document.activeElement)) return;  // no quitar el foco si no hay nada nuevo
      antes = firma; pintar(R, d, refrescar); };
    await refrescar();
    (async () => {
      let v = -1;
      while (vivo()) {
        try { const r = await api('version?desde=' + v); if (!vivo()) return; const cambio = v !== -1; v = r.version; if (cambio) await refrescar(); await new Promise((r) => setTimeout(r, 1500)); }
        catch { await new Promise((r) => setTimeout(r, 4000)); }
      }
    })();
  }, true] };
})();
