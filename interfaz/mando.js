// Centro de Mando, Night Shift y Mejoras. Todo lo que se ve sale del núcleo; sin datos, se dice.
// Usa las utilidades de app.js (h, api, boton, S...), que ya existen cuando estas funciones se llaman.
(() => {
  const COLUMNAS = [
    { id: 'bandeja', nombre: 'Bandeja de entrada', estados: ['bandeja'], vacio: 'Lo que crees sin agente espera aquí.' },
    { id: 'asignadas', nombre: 'Asignadas', estados: ['en espera', 'pausada'], vacio: 'Nada en cola.' },
    { id: 'progreso', nombre: 'En progreso', estados: ['en curso'], vacio: 'Ningún agente está trabajando.' },
    { id: 'revision', nombre: 'En revisión', estados: ['en revisión', 'por revisar', 'por autorizar'], vacio: 'Nada que revisar.' },
    { id: 'completadas', nombre: 'Completadas', estados: ['terminada'], vacio: 'Aún no se ha terminado ninguna.' },
    { id: 'bloqueadas', nombre: 'Bloqueadas', estados: ['falló', 'bloqueada', 'interrumpida'], opcional: true },
    { id: 'canceladas', nombre: 'Canceladas', estados: ['cancelada'], opcional: true, oculta: true }
  ];
  const PRIORIDAD = ['Baja', 'Normal', 'Alta', 'Urgente'];
  const ESTADO = { 'en espera': 'En espera', pausada: 'Pausada', 'en curso': 'En curso', 'en revisión': 'La IA lo revisa', 'por revisar': 'Necesita tu revisión', 'por autorizar': 'Espera tu permiso', terminada: 'Completada', falló: 'Falló', bloqueada: 'Bloqueada', interrumpida: 'Interrumpida', cancelada: 'Cancelada', bandeja: 'Sin asignar' };
  const TONO_AGENTE = { Disponible: 'libre', Pensando: 'activo', Ejecutando: 'activo', 'En revisión': 'activo', 'Esperando autorización': 'alerta', Completado: 'bien', Error: 'mal', Desconectado: 'nada' };
  const FINALES = ['terminado', 'terminado con fallos', 'falló', 'cancelado'];
  const TRAZO = {
    mas: 'M12 5v14M5 12h14', objetivo: 'M12 3a9 9 0 100 18 9 9 0 000-18zM12 8a4 4 0 100 8 4 4 0 000-8z', agentes: 'M12 4a3 3 0 100 6 3 3 0 000-6zM5 20v-3l4-3h6l4 3v3', red: 'M12 4v5M6 20v-5l6-6 6 6v5M4 20h4M16 20h4M10 4h4',
    chat: 'M4 5h16v11h-9l-4 4v-4H4z', campana: 'M6 16V11a6 6 0 0112 0v5l2 2H4zM10 21h4', cerrar: 'M6 6l12 12M18 6L6 18', plegar: 'M14 6l-6 6 6 6', reloj: 'M12 4a8 8 0 100 16 8 8 0 000-16zM12 8v4l3 2', rayo: 'M13 3L6 13h5l-1 8 7-10h-5z', luna: 'M20 14A8 8 0 119 4a7 7 0 0011 10z',
    candado: 'M6 11h12v9H6zM9 11V8a3 3 0 016 0v3', nota: 'M5 4h14v16H5zM8 9h8M8 13h8', conexion: 'M8 12h8M5 8v8M19 8v8', prueba: 'M5 12l4 4 10-10', alerta: 'M12 4l9 16H3zM12 10v4M12 17v.5'
  };
  const recuerda = (k, v) => { try { if (v === undefined) return localStorage.getItem('mando.' + k); localStorage.setItem('mando.' + k, v); } catch { return null; } };
  const F = { texto: '', agente: '', prioridad: '', etiqueta: '', feed: 'todo', canceladas: false };
  let vivo = null, C = null, eventos = [], cajon = null, arrastrada = null, herramientas = null;

  addEventListener('seccion', () => { vivo = null; cajon = null; arrastrada = null; });

  // ---------- piezas ----------
  function trazo(n) {
    const ns = 'http://www.w3.org/2000/svg', s = document.createElementNS(ns, 'svg'), p = document.createElementNS(ns, 'path');
    s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('class', 'i'); s.setAttribute('aria-hidden', 'true'); p.setAttribute('d', TRAZO[n]); s.append(p); return s;
  }
  const hace = (t) => {
    if (!t) return 'sin actividad';
    const s = Math.max(0, Date.now() / 1000 - t);
    return s < 45 ? 'ahora' : s < 3600 ? `hace ${Math.max(1, Math.round(s / 60))} min` : s < 86400 ? `hace ${Math.round(s / 3600)} h` : hora(t);
  };
  const tiempo = (t) => h('time', { className: 'hace', 'data-t': t || '', title: t ? hora(t) : '' }, hace(t));
  const dura = (s) => s < 60 ? `${Math.round(s || 0)} s` : s < 3600 ? `${Math.round(s / 60)} min` : `${Math.floor(s / 3600)} h ${Math.round(s % 3600 / 60)} min`;
  const agente = (id) => C?.agentes.find((a) => a.id === id);
  const cifra = (nombre) => h('span', { className: 'mono', 'aria-hidden': 'true' }, nombre.split(/\s+/).filter((x) => x.length > 2).slice(0, 2).map((x) => x[0]).join('').toUpperCase() || nombre[0]);
  const vacio = (titulo, texto, ...mas) => h('div', { className: 'vacio' }, h('b', {}, titulo), texto && h('p', {}, texto), ...mas);
  const conIcono = (n, texto, f, c = '') => { const b = boton(texto, f, 'ico ' + c); b.prepend(trazo(n)); return b; };
  const soloIcono = (n, texto, f, c = '') => { const b = boton('', f, 'solo ' + c); b.append(trazo(n)); b.setAttribute('aria-label', texto); b.title = texto; return b; };
  const enFoco = (e) => { const a = document.activeElement; return a && e.contains(a) && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName); };
  const orden = (id, accion, mas) => api('tarea', { id, accion, ...mas });

  function dialogo(titulo, contenido, clase = '') {
    const d = h('dialog', { className: 'mandodlg ' + clase }, h('header', {}, h('h2', {}, titulo), soloIcono('cerrar', 'Cerrar', () => d.close())), h('div', { className: 'cuerpo' }, contenido));
    d.setAttribute('aria-label', titulo);
    d.addEventListener('close', () => d.remove());
    d.addEventListener('mousedown', (e) => { if (e.target === d) d.dataset.fuera = 1; else delete d.dataset.fuera; });
    d.addEventListener('mouseup', (e) => { if (e.target === d && d.dataset.fuera && !enFoco(d)) d.close(); });
    ($('panel')).append(d); d.showModal(); return d;
  }

  // Muestra el error junto al formulario, no solo en un aviso que desaparece.
  function formulario(campos, texto, guardar) {
    const error = h('p', { className: 'error', role: 'alert', hidden: true });
    const f = h('form', { onsubmit: async (e) => {
      e.preventDefault(); const b = f.querySelector('button[type=submit]'); b.disabled = true; error.hidden = true;
      try { await guardar(); } catch (x) { error.textContent = x.message; error.hidden = false; }
      b.disabled = false;
    } }, campos, error, h('div', { className: 'bot' }, h('button', { type: 'submit', className: 'p' }, texto)));
    return f;
  }

  // ---------- crear y editar ----------
  const paraFecha = (t) => { if (!t) return ''; const d = new Date(t * 1000); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16); };
  function camposTarea(t = {}) {
    const E = {
      titulo: h('input', { value: t.titulo || '', maxLength: 120, placeholder: 'Resumen de las novedades del parche' }),
      encargo: h('textarea', { value: t.encargo || '', maxLength: 4000, placeholder: 'Qué quieres que entregue y cómo sabrás que está bien' }),
      agente: lista([['', 'Sin asignar, a la bandeja'], ...C.agentes.map((a) => [a.id, a.nombre])], t.agente || ''),
      prioridad: lista(PRIORIDAD.map((p, i) => [String(i), p]), String(t.prioridad ?? 1)),
      limite: h('input', { type: 'datetime-local', value: paraFecha(t.limite) }),
      etiquetas: h('input', { value: (t.etiquetas || []).join(', '), placeholder: 'juegos, semanal' }),
      noche: h('input', { type: 'checkbox', checked: !!t.noche }), privada: h('input', { type: 'checkbox', checked: !!t.privada })
    };
    const marca = (e, titulo, nota) => h('label', { className: 'c' }, e, h('span', {}, titulo, h('small', {}, h('br'), nota)));
    return { E, dibujo: [campo('Nombre', E.titulo), campo('Instrucciones', E.encargo), h('div', { className: 'dos' }, campo('Agente', E.agente), campo('Prioridad', E.prioridad), campo('Fecha límite, si tiene', E.limite), campo('Etiquetas, separadas por comas', E.etiquetas)),
      marca(E.noche, 'Dejar para el turno de noche', 'Solo se trabaja durante Night Shift.'), marca(E.privada, 'Privada', 'Solo usa la IA de este PC; nada sale a internet.')],
    datos: () => ({ titulo: E.titulo.value, encargo: E.encargo.value, agente: E.agente.value, prioridad: +E.prioridad.value, limite: E.limite.value ? new Date(E.limite.value).getTime() / 1000 : null, etiquetas: E.etiquetas.value.split(','), noche: E.noche.checked, privada: E.privada.checked }) };
  }

  function nuevaTarea(inicial) {
    const c = camposTarea({ agente: F.agente, ...inicial }), abiertas = C.tareas.filter((t) => !['cancelada', 'falló'].includes(t.estado)), dep = lista([['', 'No espera a ninguna'], ...abiertas.map((t) => [t.id, t.titulo])], '');
    const d = dialogo('Nueva tarea', formulario([c.dibujo, abiertas.length > 0 && campo('Empieza después de', dep)], 'Crear tarea', async () => {
      const r = await api('tarea', { accion: 'crear', datos: { ...c.datos(), depende: dep.value ? [+dep.value] : [] } });
      d.close(); mensaje(c.E.agente.value ? 'Tarea creada. Empieza cuando le toque.' : 'Tarea creada en la bandeja.'); return r;
    }));
    c.E.titulo.focus();
  }

  function nuevoObjetivo(noche = false) {
    const t = h('textarea', { maxLength: 4000, placeholder: 'Investiga los tres mejores teclados mecánicos por menos de 100 dólares y deja una comparación en un archivo', style: 'min-height:130px' }), p = lista(PRIORIDAD.map((x, i) => [String(i), x]), '1');
    const n = h('input', { type: 'checkbox', checked: noche }), v = h('input', { type: 'checkbox' });
    const d = dialogo('Nuevo objetivo', formulario([h('p', { className: 's' }, 'ULTRON lo divide en tareas, decide el orden y las reparte entre los agentes. Al terminar deja un informe.'), campo('Qué quieres conseguir', t), campo('Prioridad', p),
      h('label', { className: 'c' }, n, h('span', {}, 'Trabajar en ello de noche')), h('label', { className: 'c' }, v, h('span', {}, 'Privado: solo con la IA de este PC'))], 'Crear objetivo', async () => {
      await api('objetivo', { accion: 'crear', texto: t.value, prioridad: +p.value, noche: n.checked, privado: v.checked }); d.close(); mensaje('Objetivo recibido. Preparo el plan.'); if (actual === 'noche') ir('noche');
    }));
    t.focus();
  }

  // ---------- agentes y proveedores ----------
  async function administrar() {
    const H = herramientas ||= await api('permitidas'), zona = h('div', {});
    const pintar = () => {
      zona.replaceChildren(h('p', { className: 's' }, 'Los agentes comparten la memoria y los permisos de ULTRON. Ninguno puede recibir acciones reservadas a tus órdenes directas.'),
        h('div', { className: 'bot' }, conIcono('mas', 'Crear agente', () => editar(), 'p')), ...C.agentes.map((a) => h('div', { className: 'fila' }, h('div', {}, h('b', {}, a.nombre), h('br'), a.objetivo, h('br'), h('small', {}, `${a.herramientas.length} herramientas. ${a.propio ? 'Creado por ti.' : 'Viene con ULTRON.'}`)),
          h('div', { className: 'bt' }, a.propio && boton('Editar', () => editar(a)), a.propio && seguro('Borrar', 'Pulsa otra vez', async () => { await api('agente', { accion: 'borrar', id: a.id }); await refrescar(); pintar(); }), boton('Ver ficha', () => { d.close(); abrirAgente(a.id); })))));
    };
    const editar = (a = {}) => {
      const n = h('input', { value: a.nombre || '', maxLength: 40, placeholder: 'Editor de video' }), o = h('input', { value: a.objetivo || '', maxLength: 200, placeholder: 'Prepara guiones y listas de tomas' }), i = h('textarea', { value: a.instrucciones || '', maxLength: 2000, placeholder: 'Cómo debe trabajar y qué debe evitar' });
      const cas = H.map((x) => [x.id, h('input', { type: 'checkbox', checked: (a.herramientas || []).includes(x.id) }), x.texto]);
      zona.replaceChildren(formulario([campo('Nombre', n), campo('Especialidad', o), campo('Instrucciones', i), h('fieldset', { className: 'herr' }, h('legend', {}, 'Herramientas que puede usar'), cas.map(([, e, t]) => h('label', { className: 'c' }, e, h('span', {}, t))))], a.id ? 'Guardar cambios' : 'Crear agente', async () => {
        await api('agente', { datos: { id: a.id, nombre: n.value, objetivo: o.value, instrucciones: i.value, herramientas: cas.filter(([, e]) => e.checked).map(([k]) => k) } }); await refrescar(); pintar();
      }), h('div', { className: 'bot' }, boton('Volver a la lista', pintar))); n.focus();
    };
    const d = dialogo('Administrar agentes', zona, 'grande'); pintar();
  }

  function proveedores() {
    const zona = h('div', {}), TIPO = { local: 'En este PC', gratuito: 'Gratuito en línea', premium: 'De pago' };
    const pintar = async () => {
      await sondear();
      zona.replaceChildren(h('p', { className: 's' }, 'El modo que elegiste en Ajustes decide a quién se puede preguntar. Dentro de él, ULTRON prefiere al que mejor está respondiendo.'),
        ...S.proveedores.map((p) => h('div', { className: 'fila prov' }, h('div', {}, est(p.nombre, p.ok ? 'si' : ''), h('br'), h('small', {}, [TIPO[p.tipo], p.modelo || 'sin modelo', p.en_uso ? 'en uso en este modo' : 'fuera de este modo'].join(', ')),
          h('dl', {}, h('dt', {}, 'Estado'), h('dd', {}, p.motivo || 'listo'), h('dt', {}, 'Capacidad'), h('dd', {}, { nativas: 'Usa herramientas de forma nativa', 'por texto': 'Usa herramientas mediante texto, menos fiable' }[p.modo_herramientas] || (p.herramientas ? 'Conversa y usa herramientas' : 'Solo conversa')), h('dt', {}, 'Última hora'), h('dd', {}, p.medidas ? `${p.medidas.consultas} consultas, ${p.medidas.fallos} fallos` + (p.medidas.ms ? `, ${(p.medidas.ms / 1000).toFixed(1)} s de media` : '') : 'sin consultas'),
            h('dt', {}, 'Cuota'), h('dd', {}, p.cuota ? `quedan ${p.cuota.restantes}` + (p.cuota.limite ? ` de ${p.cuota.limite}` : '') : 'no la informa'), h('dt', {}, 'Hoy'), h('dd', {}, `${p.consultas} consultas, ${p.tokens} tokens` + (p.usd ? `, ${p.usd} dólares` : '')))),
        p.propio && h('div', { className: 'bt' }, boton('Probar', async (b) => { b.textContent = 'Probando'; mensaje((await api('probar', { id: p.id })).text); b.textContent = 'Probar'; pintar(); }), seguro('Quitar', 'Pulsa otra vez', async () => { await api('proveedor', { accion: 'borrar', id: p.id }); pintar(); })))),
        h('h3', {}, 'Añadir un proveedor'), nuevo());
    };
    const nuevo = () => {
      const n = h('input', { placeholder: 'OpenRouter' }), u = h('input', { placeholder: 'https://openrouter.ai/api/v1' }), m = h('input', { placeholder: 'Nombre exacto del modelo' }), t = lista(Object.entries(TIPO), 'gratuito'), k = h('input', { type: 'password', autocomplete: 'off', placeholder: 'Se guarda cifrada en este PC' }), x = h('input', { type: 'checkbox', checked: true });
      return formulario([h('p', { className: 's' }, 'Sirve cualquier servicio compatible con la API de OpenAI, o un programa local como LM Studio.'), h('div', { className: 'dos' }, campo('Nombre', n), campo('Dirección', u), campo('Modelo', m), campo('Tipo', t), campo('Clave de API', k)), h('label', { className: 'c' }, x, h('span', {}, 'Este modelo sabe usar herramientas'))], 'Añadir proveedor', async () => {
        await api('proveedor', { datos: { nombre: n.value, url: u.value, modelo: m.value, tipo: t.value, clave: k.value, herramientas: x.checked } }); mensaje('Proveedor añadido. Pulsa Probar para comprobarlo.'); await pintar();
      });
    };
    dialogo('Proveedores de IA', zona, 'grande'); return pintar();
  }

  // ---------- chat ----------
  function chat(canal, ejemplo) {
    const L = h('div', { className: 'mensajes', 'aria-live': 'polite' }), t = h('textarea', { rows: 2, placeholder: ejemplo, 'aria-label': 'Mensaje' });
    const pon = (texto, mio, ts) => { L.querySelector('.vacio')?.remove(); const e = h('div', { className: mio ? 'mio' : 'suyo' }, h('span', {}, texto), ts && tiempo(ts)); L.append(e); L.scrollTop = L.scrollHeight; return e; };
    const enviar = async () => {
      const x = t.value.trim(); if (!x) return; t.value = ''; pon(x, true); const w = pon('Pensando', false); w.classList.add('pensando');
      try {
        const r = await api(canal ? 'conversar' : 'command', canal ? { canal, texto: x } : { text: x }); w.firstChild.textContent = r.text; w.classList.remove('pensando');
        if (r.confirm) w.append(boton('Confirmar', async (b) => { b.remove(); pon((await api('confirm', { key: r.confirm })).text, false); }, 'p'));
      } catch (e) { w.classList.remove('pensando'); w.classList.add('mal'); w.firstChild.textContent = e.message; if (!t.value) t.value = x; }
      L.scrollTop = L.scrollHeight;
    };
    t.onkeydown = (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); enviar(); } };
    const cargar = async () => { const ms = await api(canal ? 'conversacion?canal=' + encodeURIComponent(canal) : 'historial'); L.replaceChildren(); ms.forEach((m) => pon(m.texto, m.rol === 'user', m.ts)); if (!ms.length) L.append(vacio('Sin mensajes', 'Lo que habléis aquí queda guardado.')); L.scrollTop = L.scrollHeight; };
    cargar().catch((e) => L.replaceChildren(vacio('No pude cargar la conversación', e.message)));
    return h('div', { className: 'chat' }, L, h('div', { className: 'escribe' }, t, boton('Enviar', enviar, 'p')));
  }

  // ---------- panel lateral ----------
  function abrirCajon(clave, titulo, pestañas, cabecera) {
    const M = document.querySelector('.mando'); if (!M) return;
    const volver = cajon?.volver || document.activeElement, ant = cajon?.clave === clave ? cajon.pestaña : null;
    M.querySelector('.cajon')?.remove();
    const cuerpo = h('div', { className: 'cuerpo', role: 'tabpanel' }), tabs = h('div', { className: 'pest', role: 'tablist' }), cab_ = h('div', { className: 'cabecera' });
    const e = h('aside', { className: 'cajon', role: 'dialog' }, h('header', {}, h('h2', { tabIndex: -1 }, titulo), soloIcono('cerrar', 'Cerrar', cerrarCajon)), cab_, tabs, cuerpo); e.setAttribute('aria-label', titulo);
    cajon = { clave, volver, e, cuerpo, cab: cab_, cabecera, pestañas, pestaña: ant && pestañas[ant] ? ant : Object.keys(pestañas)[0] };
    const cambiar = (n) => { cajon.pestaña = n; tabs.querySelectorAll('button').forEach((b) => { const si = b.dataset.p === n; b.setAttribute('aria-selected', si); b.tabIndex = si ? 0 : -1; }); return pintarCajon(true); };
    tabs.append(...Object.keys(pestañas).map((n) => h('button', { type: 'button', role: 'tab', 'data-p': n, onclick: () => cambiar(n) }, n)));
    tabs.onkeydown = (ev) => { const d = { ArrowRight: 1, ArrowLeft: -1 }[ev.key]; if (!d) return; const b = [...tabs.children], x = b[(b.indexOf(document.activeElement) + d + b.length) % b.length]; x.focus(); x.click(); };
    M.append(e); e.querySelector('h2').focus({ preventScroll: true }); cajon.cambiar = cambiar; return cambiar(cajon.pestaña);
  }
  function cerrarCajon() { const v = cajon?.volver; cajon?.e.remove(); cajon = null; if (v?.isConnected) v.focus(); }
  async function pintarCajon(entera) {
    const c = cajon; if (!c) return;
    if (!entera && (enFoco(c.cuerpo) || /^(Conversación|Editar|Chat)$/.test(c.pestaña))) { c.cab.replaceChildren(...[c.cabecera()].flat(9).filter(Boolean)); return; }
    try {
      const x = [await c.pestañas[c.pestaña]()].flat(9).filter((y) => y != null && y !== false && y !== ''); if (cajon !== c) return;
      const y = c.cuerpo.scrollTop; c.cuerpo.replaceChildren(...x); c.cuerpo.scrollTop = entera ? 0 : y;
    } catch (e) { if (cajon === c) c.cuerpo.replaceChildren(vacio('No se pudo cargar', e.message)); }
    c.cab.replaceChildren(...[c.cabecera()].flat(9).filter(Boolean));
  }

  const chip = (estado) => h('span', { className: 'chip', 'data-e': estado }, ESTADO[estado] || estado);
  const bloque = (t, ...x) => { const c = x.flat(9).filter((y) => y != null && y !== false && y !== ''); return c.length ? h('section', {}, h('h3', {}, t), ...c) : null; };
  const enlace = (t) => h('button', { type: 'button', className: 'linea-t', onclick: () => abrirTarea(t.id) }, h('span', {}, t.titulo), chip(t.estado));

  function botonesTarea(t) {
    const e = t.estado, B = [], a = (texto, accion, c, f) => B.push(boton(texto, async () => { await orden(t.id, accion); await refrescar(); await pintarCajon(true); f?.(); }, c));
    if (e === 'por autorizar') { a('Autorizar', 'autorizar', 'p'); a('Denegar', 'denegar'); }
    if (e === 'por revisar') a('Aceptar el resultado', 'aceptar', 'p');
    if (e === 'en espera') a('Poner la primera', 'primera');
    if (e === 'pausada') a('Reanudar', 'reanudar', 'p');
    if (['en espera', 'en curso', 'en revisión'].includes(e)) a('Pausar', 'pausar');
    if (['falló', 'por revisar', 'interrumpida', 'cancelada', 'terminada', 'bloqueada'].includes(e) && t.agente) a('Repetir', 'reintentar');
    if (['en espera', 'pausada', 'bloqueada'].includes(e)) a('Devolver a la bandeja', 'bandeja');
    if (e === 'bandeja') B.push(boton('Asignar un agente', () => cajon.cambiar('Editar'), 'p'));
    if (!['terminada', 'cancelada', 'falló', 'interrumpida'].includes(e)) B.push(seguro('Cancelar', 'Pulsa otra vez', async () => { await orden(t.id, 'cancelar'); await refrescar(); await pintarCajon(true); }));
    return B;
  }

  function lineaEvento(ev, corta) {
    const d = ev.datos, [ic, titulo] = describir(ev);
    return h('li', { className: 'ev', 'data-g': grupo(ev)[0], 'data-e': d.a || '' }, h('span', { className: 'evi' }, trazo(ic)), h('div', {}, h('b', {}, titulo), !corta && d.titulo && h('p', { className: 'evt' }, d.titulo), d.detalle && h('p', {}, d.detalle), h('small', {}, d.agente && (agente(d.agente)?.nombre || d.agente), d.agente && ', ', tiempo(ev.ts))));
  }

  async function abrirTarea(id) {
    let D = null; const datos = async () => (D = await api('tarea?id=' + id));
    try { await datos(); } catch (e) { return mensaje(e.message); }
    const cambios = () => D.acciones.filter((x) => x.cambia), P_ = () => D.acciones.filter((x) => /prueba|analiz|diagnost/.test(x.nombre)), accion = (x) => h('li', { className: x.ok ? '' : 'mal' }, h('b', {}, x.texto), h('small', {}, x.ok === null ? 'Se interrumpió; no se sabe si terminó' : x.ok ? 'Hecha' : 'Falló'), x.resultado && h('p', {}, x.resultado));
    await abrirCajon('t' + id, D.titulo, {
      Resumen: async () => { await datos(); return [
        D.permiso?.pregunta && h('div', { className: 'pide' }, h('b', {}, 'Necesita tu permiso'), h('p', {}, D.permiso.pregunta), D.permiso.detalle && h('pre', { tabIndex: 0 }, D.permiso.detalle)),
        D.error && !['terminada', 'cancelada'].includes(D.estado) && h('div', { className: 'pide' }, h('b', {}, D.estado === 'por revisar' ? 'La revisión no la dio por buena' : 'Último problema'), h('p', {}, D.error)),
        bloque('Resultado', D.resultado ? h('p', { className: 'texto' }, D.resultado) : h('p', { className: 's' }, 'Todavía no hay resultado.')), D.evaluacion && bloque('Revisión de la IA', h('p', {}, D.evaluacion), h('small', {}, 'Es una opinión, no una prueba.')),
        bloque('Instrucciones', h('p', { className: 'texto' }, D.encargo)), D.archivos.length > 0 && bloque('Archivos', h('ul', { className: 'arch' }, D.archivos.map((a) => h('li', {}, a)))),
        bloque('Datos', h('dl', {}, [['Agente', agente(D.agente)?.nombre || 'sin asignar'], ['Prioridad', PRIORIDAD[D.prioridad]], D.limite && ['Fecha límite', hora(D.limite) + (D.tarde ? ', vencida' : '')], ['Creada', hora(D.creada)], ['Intentos', D.intentos], D.cortes > 0 && ['Reanudaciones tras un cierre', D.cortes], ['Tiempo de trabajo', dura(D.segundos)], ['IA', (S?.proveedores.find((p) => p.id === D.proveedor)?.nombre) || 'ninguna todavía'], ['Consumo', `${D.consultas} consultas, ${D.tokens} tokens` + (D.usd ? `, ${D.usd.toFixed(3)} dólares` : '')], D.privada && ['Privada', 'solo IA de este PC'], D.noche && ['Turno', 'de noche']].filter(Boolean).map(([k, v]) => [h('dt', {}, k), h('dd', {}, v)])))]; },
      Plan: async () => { await datos(); return [D.plan ? bloque('Objetivo', h('p', {}, D.plan.texto), h('small', {}, `Objetivo ${D.plan.id}, ${D.plan.estado}`)) : vacio('Tarea suelta', 'No forma parte de un objetivo.'), D.hermanas.length > 0 && bloque('Tareas del plan', h('div', {}, D.hermanas.map((t) => t.id === D.id ? h('div', { className: 'linea-t esta' }, h('span', {}, t.titulo), chip(t.estado)) : enlace(t)))),
        bloque('Depende de', D.dependencias.length ? D.dependencias.map(enlace) : h('p', { className: 's' }, 'De ninguna otra.'))]; },
      Trabajo: async () => { await datos(); return [bloque('Cambios realizados', cambios().length ? h('ul', { className: 'acc' }, cambios().map(accion)) : h('p', { className: 's' }, 'No ha cambiado nada.')), bloque('Pruebas ejecutadas', P_().length ? h('ul', { className: 'acc' }, P_().map(accion)) : h('p', { className: 's' }, 'No se ha ejecutado ninguna.')),
        bloque('Consultas', D.acciones.some((x) => !x.cambia) ? h('ul', { className: 'acc' }, D.acciones.filter((x) => !x.cambia).map(accion)) : h('p', { className: 's' }, 'No ha consultado nada.'))]; },
      Historial: async () => { await datos(); return D.historial.length ? h('ul', { className: 'evs' }, D.historial.map((e) => lineaEvento(e, true))) : vacio('Sin historial', 'Los cambios de estado aparecerán aquí.'); },
      Conversación: () => chat('tarea:' + id, 'Pregunta cómo va o añade una indicación'),
      Editar: async () => {
        await datos(); if (['en curso', 'en revisión'].includes(D.estado)) return vacio('Está trabajando en ella', 'Páusala para poder editarla.');
        const c = camposTarea(D); return formulario(c.dibujo, 'Guardar cambios', async () => { await api('tarea', { accion: 'editar', id, datos: c.datos() }); mensaje('Cambios guardados.'); await refrescar(); cajon?.cambiar('Resumen'); });
      }
    }, () => { const t = C.tareas.find((x) => x.id === id) || D; return [h('div', { className: 'chips' }, chip(t.estado), t.fase && h('small', {}, t.fase === 'ejecutando' ? 'Ejecutando una acción' : t.fase === 'pensando' ? 'Pensando' : 'En revisión')), h('div', { className: 'bot' }, botonesTarea(t))]; });
  }

  async function abrirAgente(id, pestaña) {
    const a = () => agente(id), H = herramientas ||= await api('permitidas'); if (!a()) return;
    const texto = (n) => H.find((x) => x.id === n)?.texto;
    await abrirCajon('a' + id, a().nombre, {
      Ficha: () => [bloque('Especialidad', h('p', {}, a().objetivo), h('small', {}, a().instrucciones)), bloque('Ahora', h('dl', {}, [['Modelo', a().modelo || 'ninguno disponible'], ['Tarea actual', a().tarea?.titulo || 'ninguna'], ['Última actividad', hace(a().ultima)], ['Tareas abiertas', a().abiertas]].map(([k, v]) => [h('dt', {}, k), h('dd', {}, v)]))),
        bloque('Herramientas', h('ul', { className: 'arch' }, a().herramientas.map((n) => h('li', {}, texto(n) || h('span', { className: 's' }, `${n}, no disponible ahora`))))), bloque('Permisos', h('p', { className: 's' }, 'Solo puede usar las herramientas de esta lista. Lo que exige confirmación se detiene hasta que tú lo decidas, y las acciones reservadas a tus órdenes directas le están cerradas. La parada de emergencia también lo detiene.'))],
      Tareas: () => { const ts = C.tareas.filter((t) => t.agente === id); return ts.length ? ts.map(enlace) : vacio('Sin tareas', 'Encárgale algo para empezar.', boton('Nueva tarea', () => nuevaTarea({ agente: id }), 'p')); },
      Historial: async () => { const e = (await api('actividad_viva')).filter((x) => x.datos.agente === id); return e.length ? h('ul', { className: 'evs' }, e.map((x) => lineaEvento(x))) : vacio('Sin actividad reciente', 'Lo que haga aparecerá aquí.'); },
      Chat: () => chat('agente:' + id, `Escribe a ${a().nombre}`)
    }, () => [h('div', { className: 'chips' }, h('span', { className: 'chip', 'data-t': TONO_AGENTE[a().estado] }, a().estado)), h('div', { className: 'bot' }, boton('Encargarle una tarea', () => nuevaTarea({ agente: id }), 'p'))]);
    if (pestaña) cajon?.cambiar(pestaña);
  }

  // ---------- actividad ----------
  function grupo(ev) {
    if (ev.tipo === 'comentario') return ['comentarios'];
    if (ev.modulo !== 'agentes') return ['estados'];
    return ev.tipo === 'tarea' && ev.datos.de !== ev.datos.a ? ['tareas', 'estados'] : ['tareas'];
  }
  function describir(ev) {
    const d = ev.datos, a = d.a;
    if (ev.tipo === 'tarea') return { bandeja: ['nota', 'Tarea en la bandeja'], 'en espera': ['reloj', d.de === 'bandeja' ? 'Tarea asignada' : d.de === 'bloqueada' ? 'Tarea desbloqueada' : 'Tarea en espera'], 'en curso': ['rayo', 'Trabajo iniciado'], 'en revisión': ['nota', 'En revisión'], 'por revisar': ['alerta', 'Necesita tu revisión'], 'por autorizar': ['candado', 'Pide autorización'], terminada: ['prueba', 'Tarea completada'], falló: ['alerta', 'Tarea fallida'], bloqueada: ['candado', 'Tarea bloqueada'], pausada: ['reloj', 'Tarea en pausa'], cancelada: ['cerrar', 'Tarea cancelada'] }[a] || ['rayo', 'Cambio de estado'];
    return { tarea_editada: ['nota', 'Tarea editada'], comentario: ['chat', 'Comentario'], objetivo: ['objetivo', `Objetivo ${a || ''}`], turno: ['luna', `Night Shift ${a || ''}`], mejora: ['rayo', `Mejora ${a || ''}`], prueba: ['prueba', `Pruebas ${a || ''}`], agente: ['agentes', 'Agente guardado'] }[ev.tipo] || ['conexion', `${S?.modulos.find((m) => m.id === ev.modulo)?.nombre || { nucleo: 'ULTRON', automatizaciones: 'Automatizaciones' }[ev.modulo] || ev.modulo}: ${ev.tipo.replaceAll('_', ' ')}`];
  }

  // ---------- tablero ----------
  const columnaDe = (t) => COLUMNAS.find((c) => c.estados.includes(t.estado));
  function pasa(t) {
    const q = F.texto.toLowerCase();
    return (!q || `${t.titulo} ${t.encargo} ${t.etiquetas.join(' ')}`.toLowerCase().includes(q)) && (!F.agente || t.agente === F.agente) && (F.prioridad === '' || t.prioridad === +F.prioridad) && (!F.etiqueta || t.etiquetas.includes(F.etiqueta));
  }
  async function mover(t, destino) {
    const de = columnaDe(t).id, e = t.estado; if (de === destino) return;
    const no = (x) => mensaje(x);
    if (destino === 'progreso') {
      if (e === 'bandeja') { no('Primero asígnale un agente.'); await abrirTarea(t.id); return cajon?.cambiar('Editar'); }
      if (!['en espera', 'pausada'].includes(e)) return no('Esa tarea no está esperando turno.');
      await orden(t.id, 'primera'); no('La puse la primera. Empezará en cuanto quede libre el agente y haya una IA disponible.');
    } else if (destino === 'asignadas') {
      if (e === 'bandeja') { await abrirTarea(t.id); cajon?.cambiar('Editar'); return no('Elige el agente y guarda.'); }
      if (['en curso', 'en revisión'].includes(e)) await orden(t.id, 'pausar');
      else if (e === 'por autorizar') return no('Decide primero si le das permiso.');
      else await orden(t.id, 'reintentar');
    } else if (destino === 'bandeja') {
      if (!['en espera', 'pausada', 'bloqueada'].includes(e)) return no('Solo vuelve a la bandeja lo que está asignado y sin empezar.');
      await orden(t.id, 'bandeja');
    } else if (destino === 'completadas') {
      if (e !== 'por revisar') return no('Una tarea se completa cuando el agente la termina. Solo puedes aceptar las que esperan tu revisión.');
      await orden(t.id, 'aceptar');
    } else return no('Ahí llegan solas según cómo vaya el trabajo.');
    await refrescar();
  }

  function tarjeta(t) {
    const a = agente(t.agente), abierta = !['terminada', 'cancelada', 'falló'].includes(t.estado), tarde = abierta && t.limite && t.limite * 1000 < Date.now(), o = t.objetivo && C.objetivos.find((x) => x.id === t.objetivo);
    const e = h('article', { className: 'tarjeta', draggable: true, tabIndex: 0, role: 'button', 'data-id': t.id, 'data-e': t.estado }, h('h4', {}, t.titulo), t.encargo !== t.titulo && h('p', {}, t.encargo),
      ['en curso', 'en revisión'].includes(t.estado) && h('div', { className: 'avance', role: 'img', 'aria-label': 'En marcha' }, h('i', {})),
      h('div', { className: 'pie' }, ['por revisar', 'por autorizar', 'pausada', 'en revisión', 'falló', 'bloqueada', 'interrumpida'].includes(t.estado) && chip(t.estado), t.prioridad !== 1 && h('span', { className: 'chip', 'data-p': t.prioridad }, PRIORIDAD[t.prioridad]), t.limite && abierta && h('span', { className: 'chip' + (tarde ? ' tarde' : '') }, tarde ? 'Vencida' : hora(t.limite)), t.noche > 0 && h('span', { className: 'chip' }, 'Noche'), t.etiquetas.map((x) => h('span', { className: 'chip et' }, x))),
      t.error && ['falló', 'en espera', 'bloqueada'].includes(t.estado) && h('p', { className: 'err' }, t.error), h('footer', {}, h('span', {}, a ? a.nombre : 'Sin asignar'), ['en curso', 'en revisión'].includes(t.estado) && h('span', {}, `${{ pensando: 'Pensando', ejecutando: 'Ejecutando' }[t.fase] || (t.estado === 'en revisión' ? 'Revisando' : 'En marcha')}${t.acciones ? `, ${t.acciones} ${t.acciones === 1 ? 'acción' : 'acciones'}` : ''}`), tiempo(t.actualizada)), o && h('small', { className: 'obj' }, `Objetivo ${o.id}: ${o.texto}`));
    e.setAttribute('aria-label', `${t.titulo}. ${ESTADO[t.estado]}. ${a?.nombre || 'Sin asignar'}`);
    e.onclick = () => abrirTarea(t.id); e.onkeydown = (k) => { if (k.target === e && ['Enter', ' '].includes(k.key)) { k.preventDefault(); abrirTarea(t.id); } };
    e.ondragstart = (k) => { arrastrada = t; k.dataTransfer.effectAllowed = 'move'; k.dataTransfer.setData('text/plain', t.titulo); requestAnimationFrame(() => e.classList.add('va')); };
    e.ondragend = () => { arrastrada = null; e.classList.remove('va'); document.querySelectorAll('.col.sobre').forEach((x) => x.classList.remove('sobre')); pintarTablero(); };
    return e;
  }

  // Sustituye solo lo que cambió: conserva foco, posición y arrastre.
  function sincronizar(padre, filas, clave, firma, crear, sinNada) {
    const hay = new Map([...padre.children].filter((e) => e.dataset.k).map((e) => [e.dataset.k, e])); let i = 0;
    for (const x of filas) {
      const k = String(clave(x)), f = firma(x); let e = hay.get(k); hay.delete(k);
      if (!e || e.dataset.f !== f) { const n = crear(x); n.dataset.k = k; n.dataset.f = f; const foco = e && e.contains(document.activeElement); if (e) e.replaceWith(n); else { n.classList.add('nueva'); n.addEventListener('animationend', () => n.classList.remove('nueva'), { once: true }); } if (foco) n.focus({ preventScroll: true }); e = n; }
      if (padre.children[i] !== e) padre.insertBefore(e, padre.children[i] || null); i++;
    }
    hay.forEach((e) => e.remove()); padre.querySelector(':scope > .vacio')?.remove(); if (!filas.length && sinNada) padre.append(sinNada());
  }

  function pintarTablero() {
    const T = document.querySelector('.tablero'); if (!T || !C || arrastrada) return;
    const ts = C.tareas.filter(pasa), filtrando = F.texto || F.agente || F.prioridad !== '' || F.etiqueta;
    for (const c of COLUMNAS) {
      const mias = ts.filter((t) => c.estados.includes(t.estado)), col = T.querySelector(`[data-c=${c.id}]`); col.hidden = c.oculta ? !F.canceladas : !!c.opcional && !mias.length;
      col.querySelector('.cuantas').textContent = mias.length;
      sincronizar(col.querySelector('.tarjetas'), mias, (t) => t.id, (t) => JSON.stringify([t, agente(t.agente)?.nombre, C.objetivos.find((o) => o.id === t.objetivo)?.texto]), tarjeta, () => vacio('', filtrando ? 'Nada coincide con el filtro.' : c.vacio || 'Vacía.'));
    }
  }

  function pintarAgentes() {
    const L = document.querySelector('.agentes .listado'); if (!L) return; L.parentNode.querySelector('.cuantas').textContent = C.agentes.length;
    sincronizar(L, C.agentes, (a) => a.id, (a) => JSON.stringify([a, F.agente === a.id]), (a) => {
      const filtra = boton(F.agente === a.id ? 'Quitar filtro' : 'Filtrar', () => { F.agente = F.agente === a.id ? '' : a.id; pintarFiltros(); pintarAgentes(); pintarTablero(); }, 't');
      return h('div', { className: 'agente' + (F.agente === a.id ? ' si' : ''), 'data-t': TONO_AGENTE[a.estado] }, h('button', { type: 'button', className: 'abre', onclick: () => abrirAgente(a.id) }, cifra(a.nombre), h('span', { className: 'dat' }, h('b', {}, a.nombre), h('span', { className: 'esta' }, a.estado), h('span', { className: 'esp' }, a.objetivo), a.tarea && h('span', { className: 'haciendo' }, a.tarea.titulo), h('small', {}, [a.modelo, a.ultima && null].filter(Boolean).join(''), a.modelo && a.ultima ? ', ' : '', a.ultima && tiempo(a.ultima)))),
        h('div', { className: 'mini' }, h('small', {}, a.abiertas ? `${a.abiertas} ${a.abiertas === 1 ? 'abierta' : 'abiertas'}` : 'Sin tareas'), filtra));
    });
  }

  function pintarObjetivos() {
    const O = document.querySelector('.objetivos'); if (!O) return; const v = C.objetivos.filter((o) => !FINALES.includes(o.estado) || Date.now() / 1000 - (o.fin || o.actualizado) < 86400).slice(0, 8); O.hidden = !v.length;
    sincronizar(O, v, (o) => o.id, (o) => JSON.stringify(o), (o) => {
      const n = Object.values(o.tareas).reduce((a, b) => a + b, 0), k = o.tareas.terminada || 0, m = (t, a, c) => boton(t, async () => { mensaje((await api('objetivo', { accion: a, id: o.id })).text); await refrescar(); }, 't ' + (c || ''));
      return h('div', { className: 'objetivo', 'data-e': o.estado }, h('div', { className: 'tx' }, h('b', {}, o.texto), h('small', {}, `Objetivo ${o.id}, ${o.estado}` + (n ? `. ${k} de ${n} tareas` : '') + (o.error && !FINALES.includes(o.estado) ? `. ${o.error}` : ''))), n > 0 && h('div', { className: 'avance fijo', role: 'progressbar', 'aria-valuemin': 0, 'aria-valuemax': n, 'aria-valuenow': k, 'aria-label': 'Tareas completadas' }, h('i', { style: `width:${k / n * 100}%` })),
        h('div', { className: 'bot' }, o.informe && boton('Ver informe', () => verInforme(o.informe), 't'), ['en curso', 'planificando'].includes(o.estado) && m('Pausar', 'pausar'), o.estado === 'pausado' && m('Reanudar', 'reanudar'), ['terminado con fallos', 'falló'].includes(o.estado) && m('Repetir lo que falló', 'reintentar'), !FINALES.includes(o.estado) && seguro('Cancelar', 'Pulsa otra vez', async () => { mensaje((await api('objetivo', { accion: 'cancelar', id: o.id })).text); await refrescar(); })));
    });
  }
  async function verInforme(ruta) { const r = await api('informe?nombre=' + encodeURIComponent(ruta.split('/').pop())); dialogo('Informe', [h('p', { className: 's' }, `Documentos/ULTRON/${ruta}`), h('pre', { className: 'informe' }, r.texto)], 'grande'); }

  function pintarBarra() {
    const B = document.querySelector('.indicadores'); if (!B) return; const n = (...e) => e.reduce((a, x) => a + (C.cuenta[x] || 0), 0), act = C.agentes.filter((a) => ['activo', 'alerta'].includes(TONO_AGENTE[a.estado])).length;
    const v = { act: `${act} de ${C.agentes.length}`, pend: n('bandeja', 'en espera', 'pausada', 'bloqueada'), eje: n('en curso', 'en revisión'), pide: n('por revisar', 'por autorizar'), hechas: C.hoy, mal: n('falló', 'interrumpida') };
    for (const [k, x] of Object.entries(v)) { const e = B.querySelector(`[data-i=${k}]`); if (e.firstChild.textContent !== String(x)) e.firstChild.textContent = x; e.classList.toggle('cero', !x); }
    const malos = S?.modulos.filter((m) => m.error || m.estado === 'sin respuesta') || [], g = C.parado ? ['Parada activa', 'mal'] : malos.length ? [`Revisa ${malos[0].nombre}`, 'alerta'] : C.juego ? ['En pausa por el juego', 'alerta'] : C.noche ? ['Night Shift en marcha', 'activo'] : !C.modelo ? ['Sin IA disponible', 'alerta'] : ['En línea', 'bien'];
    const E = document.querySelector('.general'); E.textContent = g[0]; E.dataset.t = g[1];
    const M = document.querySelector('.modelo'), f = JSON.stringify([C.modelo, C.proveedores]);
    if (M.dataset.f !== f) { M.dataset.f = f; M.replaceChildren(h('span', {}, C.modelo || 'Ninguna IA disponible'), h('span', { className: 'puntos' }, C.proveedores.map((p) => h('i', { className: p.ok ? 'si' : '', title: `${p.nombre}: ${p.ok ? 'disponible' : p.motivo}` })))); M.setAttribute('aria-label', 'Proveedores: ' + C.proveedores.map((p) => `${p.nombre}, ${p.ok ? 'disponible' : p.motivo}`).join('; ')); }
    const nuevos = S?.avisos.filter((a) => !a.leido).length || 0, N = document.querySelector('.campana'); N.dataset.n = nuevos || ''; N.setAttribute('aria-label', nuevos ? `${nuevos} avisos sin leer` : 'Avisos');
  }

  function pintarFiltros() {
    const Z = document.querySelector('.filtros'); if (!Z || enFoco(Z)) return; const et = [...new Set(C.tareas.flatMap((t) => t.etiquetas))].sort(), f = JSON.stringify([F, et, C.agentes.map((a) => a.nombre)]); if (Z.dataset.f === f) return; Z.dataset.f = f;
    const s = (nombre, ops, k) => { const e = lista(ops, F[k]); e.setAttribute('aria-label', nombre); e.onchange = () => { F[k] = e.value; pintarTablero(); pintarAgentes(); e.blur(); pintarFiltros(); }; return e; }, q = h('input', { type: 'search', value: F.texto, placeholder: 'Buscar tareas', 'aria-label': 'Buscar tareas', oninput: () => { F.texto = q.value; pintarTablero(); } }), algo = F.texto || F.agente || F.prioridad !== '' || F.etiqueta;
    Z.replaceChildren(...[q, s('Filtrar por agente', [['', 'Todos los agentes'], ...C.agentes.map((a) => [a.id, a.nombre])], 'agente'), s('Filtrar por prioridad', [['', 'Toda prioridad'], ...PRIORIDAD.map((p, i) => [String(i), p])], 'prioridad'), et.length > 0 && s('Filtrar por etiqueta', [['', 'Toda etiqueta'], ...et.map((x) => [x, x])], 'etiqueta'),
      boton(F.canceladas ? 'Ocultar canceladas' : 'Ver canceladas', () => { F.canceladas = !F.canceladas; pintarFiltros(); pintarTablero(); }, 't'), algo && boton('Quitar filtros', () => { Object.assign(F, { texto: '', agente: '', prioridad: '', etiqueta: '' }); document.activeElement.blur(); pintarFiltros(); pintarTablero(); pintarAgentes(); }, 't')].filter(Boolean));
  }

  function pintarFeed() {
    const L = document.querySelector('.feed .evs'); if (!L) return;
    document.querySelectorAll('.feed .tipos button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.g === F.feed));
    sincronizar(L, eventos.filter((e) => F.feed === 'todo' || grupo(e).includes(F.feed)).slice(0, 60), (e) => e.id, (e) => agente(e.datos.agente)?.nombre || '', (e) => { const x = lineaEvento(e); if (e.datos.tarea) { const b = x.querySelector('b'); b.replaceWith(h('button', { type: 'button', className: 'evb', onclick: () => abrirTarea(e.datos.tarea) }, b.textContent)); } return x; }, () => vacio('Todo en calma', F.feed === 'todo' ? 'Lo que hagan los agentes y los módulos aparecerá aquí en cuanto ocurra.' : 'No hay actividad de este tipo.'));
  }

  function pintarTodo() { pintarBarra(); pintarAgentes(); pintarObjetivos(); pintarFiltros(); pintarTablero(); pintarFeed(); }
  async function refrescar() { const [c, e] = await Promise.all([api('centro'), api('actividad_viva')]); C = c; eventos = e; if (document.querySelector('.mando')) { pintarTodo(); } }
  const relojes = () => { document.querySelectorAll('time.hace[data-t]').forEach((e) => { if (e.dataset.t) { const x = hace(+e.dataset.t); if (e.textContent !== x) e.textContent = x; } }); const r = document.querySelector('.mando .hora'); if (r) r.textContent = new Date().toLocaleTimeString('es-PE', { hour: '2-digit', minute: '2-digit' }); };

  // Una sola petición en espera para las tres secciones: el navegador solo permite seis conexiones a la vez
  // y dejar una abierta por cada cambio de sección bloquearía las demás órdenes. Nada corre si no se ve.
  let espera = null;
  const novedad = (v) => espera ||= api('version?desde=' + v).finally(() => { espera = null; });
  async function latir(yo, alCambiar, version) {
    const visible = () => document.hidden ? new Promise((r) => document.addEventListener('visibilitychange', r, { once: true })) : null;
    while (vivo === yo) {
      await visible(); if (vivo !== yo) return;
      try { const r = await novedad(version); if (vivo !== yo) return; if (r.version !== version) { version = r.version; await alCambiar(); await new Promise((x) => setTimeout(x, 400)); } document.querySelector('.sinred')?.remove(); }
      catch (e) { if (vivo !== yo) return; const M = document.querySelector('.mando, .vivo'); if (M && !M.querySelector('.sinred')) M.prepend(h('p', { className: 'sinred', role: 'alert' }, 'Sin conexión con el núcleo. Lo que ves puede estar atrasado; lo intento de nuevo.')); await new Promise((x) => setTimeout(x, 3000)); }
    }
  }
  setInterval(() => { if (vivo && !document.hidden) { relojes(); if (actual === 'mando' && C) pintarBarra(); } }, 15000);

  async function mando(P) {
    const yo = vivo = {}, [c, e] = await Promise.all([api('centro'), api('actividad_viva')]); if (vivo !== yo) return; C = c; eventos = e;
    const ind = (k, t) => h('div', { 'data-i': k }, h('b', {}, '0'), h('span', {}, t)), M = h('div', { className: 'mando' });
    const pliega = (lado, nombre) => { const b = soloIcono('plegar', `Plegar ${nombre}`, () => { const si = M.classList.toggle('sin-' + lado); recuerda(lado, si ? '1' : ''); b.setAttribute('aria-expanded', !si); b.title = `${si ? 'Mostrar' : 'Plegar'} ${nombre}`; b.setAttribute('aria-label', b.title); }, 'pliega'); b.setAttribute('aria-expanded', !recuerda(lado)); if (recuerda(lado)) M.classList.add('sin-' + lado); return b; };
    const col = (x) => { const e = h('section', { className: 'col', 'data-c': x.id }, h('header', {}, h('h3', {}, x.nombre), h('span', { className: 'cuantas' }, '0')), h('div', { className: 'tarjetas' })); e.setAttribute('aria-label', x.nombre);
      e.ondragover = (k) => { if (arrastrada) { k.preventDefault(); e.classList.add('sobre'); } }; e.ondragleave = (k) => { if (!e.contains(k.relatedTarget)) e.classList.remove('sobre'); }; e.ondrop = (k) => { k.preventDefault(); const t = arrastrada; arrastrada = null; e.classList.remove('sobre'); if (t) mover(t, x.id).catch((m) => mensaje(m.message)); }; return e; };
    const avisos = () => { const L = S.avisos.slice(0, 15); const d = dialogo('Avisos', L.length ? [L.map((a) => h('div', { className: 'fila' }, h('div', {}, h('b', {}, a.titulo + (a.veces > 1 ? ` (${a.veces} veces)` : '')), a.texto && [h('br'), a.texto], h('br'), h('small', {}, hora(a.ts) + (a.leido ? '' : ', sin leer'))))), h('div', { className: 'bot' }, boton('Marcar como leídos', async () => { await api('aviso_leido', {}); await sondear(); pintarBarra(); d.close(); }, 'p'))] : vacio('Sin avisos', 'Aquí verás lo que necesite tu atención.')); };
    M.append(h('header', { className: 'mbar' }, h('h1', {}, 'Centro de Mando'), h('div', { className: 'indicadores' }, ind('act', 'agentes activos'), ind('pend', 'pendientes'), ind('eje', 'en ejecución'), ind('pide', 'te esperan'), ind('hechas', 'completadas hoy'), ind('mal', 'fallidas')), h('div', { className: 'derecha' }, h('button', { type: 'button', className: 'modelo', title: 'Proveedores de IA', onclick: () => proveedores().catch((x) => mensaje(x.message)) }), h('span', { className: 'general', role: 'status' }), h('span', { className: 'hora' }), soloIcono('campana', 'Avisos', avisos, 'campana'))),
      h('div', { className: 'zona' },
        h('aside', { className: 'agentes', 'aria-label': 'Agentes' }, h('header', {}, h('h2', {}, 'Agentes'), h('span', { className: 'cuantas' }), pliega('agentes', 'los agentes')), h('div', { className: 'listado' })),
        h('main', { className: 'medio' }, h('div', { className: 'acciones' }, conIcono('mas', 'Nueva tarea', () => nuevaTarea(), 'p'), conIcono('objetivo', 'Nuevo objetivo', () => nuevoObjetivo()), conIcono('agentes', 'Administrar agentes', administrar), conIcono('red', 'Proveedores de IA', proveedores), conIcono('chat', 'Hablar con ULTRON', () => abrirCajon('ultron', 'ULTRON PRIME', { Chat: () => chat('', 'Pide algo o da una orden') }, () => []))), h('div', { className: 'objetivos' }), h('div', { className: 'filtros', role: 'search' }), h('div', { className: 'tablero' }, COLUMNAS.map(col))),
        h('aside', { className: 'feed', 'aria-label': 'Actividad en vivo' }, h('header', {}, h('h2', {}, 'Actividad en vivo'), pliega('feed', 'la actividad')), h('div', { className: 'tipos', role: 'group' }, [['todo', 'Todo'], ['tareas', 'Tareas'], ['comentarios', 'Comentarios'], ['estados', 'Estados']].map(([k, t]) => h('button', { type: 'button', 'data-g': k, onclick: () => { F.feed = k; pintarFeed(); } }, t))), h('ul', { className: 'evs', 'aria-live': 'off' }))));
    M.addEventListener('keydown', (k) => { if (k.key === 'Escape' && cajon && !document.querySelector('dialog[open]')) { k.stopPropagation(); cerrarCajon(); } });
    P.append(M);
    // ir() pasa el contenido a la página justo después de esta función
    setTimeout(() => { if (vivo !== yo || !M.isConnected) return; pintarTodo(); relojes(); latir(yo, async () => { const antes = cajon && JSON.stringify(C.tareas.find((t) => cajon.clave === 't' + t.id) || C.agentes.find((a) => cajon.clave === 'a' + a.id)); await refrescar(); relojes(); if (cajon && antes !== JSON.stringify(C.tareas.find((t) => cajon.clave === 't' + t.id) || C.agentes.find((a) => cajon.clave === 'a' + a.id))) await pintarCajon(); }, c.version); });
  }

  // ---------- Night Shift ----------
  async function noche(P) {
    const yo = vivo = {}, [N, c] = await Promise.all([api('noche'), api('centro')]); C = c; const l = N.limites, a = N.actual, W = h('div', { className: 'vivo' }), n = (v, min, max, step = 1) => h('input', { type: 'number', value: v, min, max, step }), E = { desde: h('input', { type: 'time', value: l.desde }), hasta: h('input', { type: 'time', value: l.hasta }), max_minutos: n(l.max_minutos, 1, 720), max_consultas: n(l.max_consultas, 1, 2000), max_intentos: n(l.max_intentos, 1, 5), max_usd: n(l.max_usd, 0, 50, .1) };
    const ck = (v, t, nota) => { const e = h('input', { type: 'checkbox', checked: v }); return [e, h('label', { className: 'c' }, e, h('span', {}, t, nota && h('small', {}, h('br'), nota)))]; }, X = { activo: ck(l.activo, 'Empezar sola cada noche a su hora', 'El PC debe estar encendido. Mientras trabaja, ULTRON evita que se suspenda.'), revisar: ck(l.revisar, 'Comprobar ULTRON al terminar', 'Ejecuta todas sus pruebas en una copia, sin cambiar nada.'), escribir: ck(l.permisos.escribir, 'Escribir archivos, notas y recordatorios'), internet: ck(l.permisos.internet, 'Consultar internet'), abrir: ck(l.permisos.abrir, 'Abrir programas y páginas') };
    const pasado = a ? (Date.now() / 1000 - a.inicio) / 60 : 0, uso = (t, v, m, u = '') => h('div', { className: 'uso' }, h('div', { className: 'linea' }, h('span', {}, t), h('span', {}, `${v}${u} de ${m}${u}`)), h('div', { className: 'avance fijo' }, h('i', { style: `width:${Math.min(100, m ? v / m * 100 : 0)}%` })));
    const fila = (t) => h('div', { className: 'fila' }, h('div', {}, h('b', {}, t.titulo), h('br'), h('small', {}, `${agente(t.agente)?.nombre || 'Sin asignar'}, ${(ESTADO[t.estado] || t.estado).toLowerCase()}` + (t.intentos ? `, ${t.intentos} ${t.intentos === 1 ? 'intento' : 'intentos'}` : '') + (t.segundos ? `, ${dura(t.segundos)} de trabajo` : '')), t.error && h('p', { className: 'err' }, t.error)));
    W.append(cab('Night Shift', 'Deja trabajo para la noche con límites de tiempo, consultas y dinero. Al terminar tienes un informe.'),
      h('section', { className: 'turno-n', 'data-si': a ? 1 : '' }, a ? [h('p', { className: 'turno' }, 'Turno en marcha'), h('p', { className: 's' }, `Empezó ${hace(a.inicio)}.`), uso('Tiempo', Math.round(pasado), a.limites.max_minutos, ' min'), uso('Consultas a la IA', a.gasto.consultas, a.limites.max_consultas), a.limites.max_usd > 0 && uso('Presupuesto', +a.gasto.usd.toFixed(3), a.limites.max_usd, ' dólares'), h('p', { className: 's' }, `${a.gasto.tokens} tokens hasta ahora.`), h('div', { className: 'bot' }, seguro('Detener el turno', 'Pulsa otra vez', async () => { await api('noche', { accion: 'detener' }); ir('noche'); }))]
        : [h('p', { className: 'turno' }, l.activo ? `Próximo turno a las ${l.desde}` : 'El turno automático está apagado'), h('p', { className: 's' }, N.pendientes.length + N.por_planificar.length ? N.pendientes.length + N.por_planificar.length === 1 ? 'Hay un trabajo preparado.' : `Hay ${N.pendientes.length + N.por_planificar.length} trabajos preparados.` : 'No hay trabajo preparado.'), h('div', { className: 'bot' }, boton('Empezar ahora', async () => { await api('noche', { accion: 'empezar' }); ir('noche'); }, 'p'), boton('Añadir un objetivo', () => nuevoObjetivo(true)))]),
      h('h2', {}, 'Trabajo pendiente'), ...(N.pendientes.length + N.por_planificar.length ? [...N.por_planificar.map((o) => h('div', { className: 'fila' }, h('div', {}, h('b', {}, o.texto), h('br'), h('small', {}, `Objetivo ${o.id}, por planificar`), o.error && h('p', { className: 'err' }, o.error)))), ...N.pendientes.map(fila)] : [vacio('Nada para esta noche', 'Crea un objetivo aquí, o marca una tarea del Centro de Mando para el turno de noche.')]),
      h('h2', {}, 'Límites'), h('div', { className: 'dos' }, campo('Desde', E.desde), campo('Hasta', E.hasta), campo('Tiempo máximo, en minutos', E.max_minutos), campo('Consultas máximas a la IA', E.max_consultas), campo('Intentos por tarea', E.max_intentos), campo('Presupuesto en dólares (0: solo IA gratuita)', E.max_usd)), X.activo[1], X.revisar[1],
      h('h2', {}, 'Permisos de noche'), X.escribir[1], X.internet[1], X.abrir[1], h('p', { className: 's' }, 'Lo que exige tu confirmación no se hace nunca de noche.'), h('div', { className: 'bot' }, boton('Guardar', async () => { await api('noche', { accion: 'configurar', datos: { desde: E.desde.value, hasta: E.hasta.value, max_minutos: +E.max_minutos.value, max_consultas: +E.max_consultas.value, max_intentos: +E.max_intentos.value, max_usd: +E.max_usd.value, activo: X.activo[0].checked, revisar: X.revisar[0].checked, permisos: { escribir: X.escribir[0].checked, internet: X.internet[0].checked, abrir: X.abrir[0].checked } } }); mensaje('Límites guardados.'); document.activeElement?.blur(); ir('noche'); }, 'p')),
      h('h2', {}, 'Turnos anteriores'), ...(N.turnos.some((t) => t.fin) ? N.turnos.filter((t) => t.fin).map((t) => h('div', { className: 'fila' }, h('div', {}, h('b', {}, hora(t.inicio)), h('br'), t.motivo, h('br'), h('small', {}, `${dura(t.fin - t.inicio)}, ${t.consultas} consultas, ${t.tokens} tokens` + (t.usd ? `, ${t.usd.toFixed(3)} dólares` : '')), t.pruebas && h('p', {}, t.pruebas)), t.informe && h('div', { className: 'bt' }, boton('Ver informe', () => verInforme(t.informe))))) : [vacio('Todavía no hubo ninguno', 'Cada turno deja aquí su resultado y su informe.')]));
    P.append(W); setTimeout(() => { if (vivo === yo) latir(yo, async () => { if (!enFoco(W) && !document.querySelector('dialog[open]') && !W.querySelector('[data-si="1"]:is(button)')) { const x = await api('noche'); if (vivo === yo && JSON.stringify([x.actual && x.actual.id, x.turnos, x.pendientes, x.por_planificar, x.actual?.gasto]) !== JSON.stringify([a && a.id, N.turnos, N.pendientes, N.por_planificar, a?.gasto])) ir('noche'); } }, c.version); });
  }

  // ---------- Mejoras ----------
  const pintaDiff = (d) => h('pre', { className: 'diff' }, d.split('\n').map((l) => h('span', { className: /^(\+\+\+|---|@@)/.test(l) ? 'c' : l[0] === '+' ? 'mas' : l[0] === '-' ? 'menos' : '' }, l + '\n')));
  async function mejoras(P) {
    const yo = vivo = {}, [M, A, c] = await Promise.all([api('mejoras'), api('analisis'), api('centro')]); C = c; const W = h('div', { className: 'vivo' }), f = lista(M.editables.map((x) => [x, x]), M.editables[0]), o = h('textarea', { placeholder: 'Entender también «apúntame» como forma de crear una nota', maxLength: 1500 });
    const NOMBRE = { escribiendo: 'La IA la está escribiendo', propuesta: 'Lista para revisar', probando: 'En pruebas', probada: 'Pasó las pruebas', 'no pasó': 'No pasó las pruebas', instalada: 'Instalada', deshecha: 'Deshecha', descartada: 'Descartada', falló: 'No se pudo escribir' }, hacer = (id, accion) => async () => { const r = await api('mejora', { accion, id }); mensaje(r.text); ir('mejoras'); }, prueba = (r) => r.total ? `${r.total - r.fallan.length} de ${r.total} en ${r.segundos} s` : 'sin hacer';
    W.append(cab('Mejoras', 'ULTRON puede proponer cambios en partes concretas de su código. Se prueban en una copia, los autorizas tú y siempre se pueden deshacer.'), h('h2', {}, 'Pedir una mejora'), formulario([campo('Qué debería hacer mejor', o), campo('Archivo', f), h('p', { className: 's' }, 'Permisos, claves, confirmaciones y esta misma puerta están protegidos: desde aquí no se pueden tocar.')], 'Preparar propuesta', async () => { const r = await api('mejora', { accion: 'proponer', archivo: f.value, objetivo: o.value }); if (!r.ok) throw Error(r.text); o.value = ''; document.activeElement?.blur(); mensaje(r.text); ir('mejoras'); }),
      h('h2', {}, 'Propuestas'), ...(M.mejoras.length ? M.mejoras.map((m) => h('div', { className: 'mejora', 'data-e': m.estado }, h('div', { className: 'linea' }, h('b', {}, m.objetivo), h('span', { className: 'chip', 'data-e': m.estado }, NOMBRE[m.estado] || m.estado)), h('small', {}, `Mejora ${m.id}, ${m.archivo}, ${hora(m.creada)}`), m.motivo && h('p', {}, m.motivo), m.error && h('p', { className: 'err' }, m.error),
        m.antes.total !== undefined && h('dl', {}, h('dt', {}, 'Pruebas antes'), h('dd', {}, prueba(m.antes)), h('dt', {}, 'Pruebas después'), h('dd', {}, prueba(m.despues))), m.diff && h('details', { open: ['propuesta', 'probada'].includes(m.estado) }, h('summary', {}, 'Cambios en el código'), pintaDiff(m.diff)),
        ['propuesta', 'probada', 'no pasó'].includes(m.estado) && h('p', { className: 's' }, 'Lee el cambio antes de seguir: al probarlo se ejecuta código escrito por una IA.'), h('div', { className: 'bot' }, m.estado === 'probada' && boton('Instalar', hacer(m.id, 'aplicar'), 'p'), ['propuesta', 'no pasó'].includes(m.estado) && boton('Probar en una copia', hacer(m.id, 'probar'), m.estado === 'propuesta' ? 'p' : ''), m.estado === 'instalada' && seguro('Deshacer', 'Pulsa otra vez', hacer(m.id, 'deshacer')), ['propuesta', 'probada', 'no pasó', 'falló'].includes(m.estado) && boton('Descartar', hacer(m.id, 'descartar'))))) : [vacio('Ninguna propuesta', 'Describe arriba qué te gustaría mejorar.')]),
      h('h2', {}, 'Análisis del código'), ...(A.codigo.length ? A.codigo.map((x) => h('div', { className: 'fila' }, h('div', {}, x.texto, h('br'), h('small', {}, `${x.archivo}, línea ${x.linea}`)), h('span', { className: 'chip', 'data-g': x.gravedad }, `Gravedad ${x.gravedad}`))) : [vacio('Sin observaciones', 'El análisis automático no encontró problemas.')]),
      h('h2', {}, 'Fallos repetidos en los últimos 7 días'), ...(A.fallos.length ? A.fallos.map((x) => h('div', { className: 'fila' }, h('div', {}, h('b', {}, x.herramienta), h('br'), x.texto, h('br'), h('small', {}, `Última vez: ${hora(x.ultima)}`)), h('span', { className: 'chip' }, `${x.veces} ${x.veces === 1 ? 'vez' : 'veces'}`))) : [vacio('Ninguno', 'No hay acciones que fallen una y otra vez.')]));
    P.append(W); setTimeout(() => { if (vivo === yo) latir(yo, async () => { if (enFoco(W) || o.value) return; const x = await api('mejoras'); if (vivo === yo && JSON.stringify(x.mejoras) !== JSON.stringify(M.mejoras)) ir('mejoras'); }, c.version); });
  }

  window.SECCIONES = { ...window.SECCIONES, mando: ['Centro de Mando', mando, true], noche: ['Night Shift', noche], mejoras: ['Mejoras', mejoras] };
})();
