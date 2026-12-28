// Developer Mode: proyecto, cambios, terminal, pruebas y chat técnico. Solo enseña lo que devuelve el núcleo.
(() => {
  const PERMISOS = [['lectura', 'Lectura', 'Ver y buscar en los archivos del proyecto.'], ['edicion', 'Edición', 'Crear, cambiar y mover archivos del proyecto.'], ['ejecucion', 'Ejecución', 'Ejecutar programas, pruebas y compilaciones.'],
    ['instalacion', 'Instalación', 'Instalar dependencias dentro del proyecto.'], ['git', 'Git', 'Crear ramas y guardar commits.']];
  const EJEMPLOS = ['Analiza este proyecto y encuentra errores', 'Mejora el rendimiento sin romper funcionalidades', 'Implementa esta característica: ', 'Ejecuta las pruebas y corrige los fallos', 'Revisa los cambios antes de guardarlos', 'Prepara una nueva versión'];
  const PESTANAS = [['cambios', 'Cambios'], ['terminal', 'Terminal'], ['pruebas', 'Pruebas'], ['historial', 'Historial'], ['procesos', 'Procesos']];
  const VIVAS = ['en curso', 'en revisión', 'por autorizar', 'en espera', 'pausada', 'por revisar', 'bloqueada'];
  const FASES = { pensando: 'Pensando', ejecutando: 'Usando herramientas', 'en revisión': 'Revisando el resultado' };
  // Lo que el usuario tiene a medias sobrevive a los refrescos y a cambiar de sección.
  const U = { tab: 'cambios', vista: 'trabajo', chat: '', orden: '', commit: '', abiertos: new Set(), cerrados: new Set(), historial: [], confirmar: null };
  let turno = 0, corte = null;
  addEventListener('seccion', () => { turno++; corte?.abort(); });

  const x = (e, p, ...c) => h(e, typeof p === 'string' ? { className: p } : p, ...c);
  const n = (v) => (v || 0).toLocaleString('es');
  const cuantos = (v, uno, varios) => `${n(v)} ${v === 1 ? uno : varios}`;
  const dur = (s) => s == null ? '' : s < 60 ? `${Math.round(s * 10) / 10} s` : `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`;
  const vacio = (t, d, ...mas) => x('div', 'dv-vacio', x('b', {}, t), x('p', {}, d), ...mas);
  const marca = (t, c) => x('span', 'dv-marca ' + c, t);

  // Doble pulsación: suelta la marca antes de actuar, para que la zona pueda repintarse con el resultado.
  const doble = (t, p, f) => { const b = seguro(t, p, async () => { delete b.dataset.si; b.textContent = t; await f(); }); return b; };
  let pendiente, repintar = () => {};

  /** Repinta una zona solo si cambió, sin mover el desplazamiento ni quitar el foco. */
  function pintar(zona, datos, f) {
    const firma = JSON.stringify(datos); if (zona.firma === firma) return;
    if (zona.firma && zona.querySelector('[data-si]')) { clearTimeout(pendiente); pendiente = setTimeout(() => repintar(), 4100); return; } // no quita un botón a medio confirmar
    const y = zona.scrollTop, fondo = zona.dataset.fondo && (!zona.firma || zona.scrollHeight - y - zona.clientHeight < 40), foco = zona.contains(document.activeElement) && document.activeElement.dataset.k;
    const sal = [...zona.querySelectorAll('pre[data-k]')].map((e) => [e.dataset.k, e.scrollTop, e.scrollLeft]);
    zona.replaceChildren(...plana([f()])); zona.firma = firma;
    for (const [k, a, b] of sal) { const e = [...zona.querySelectorAll('pre[data-k]')].find((z) => z.dataset.k === k); if (e) { e.scrollTop = a; e.scrollLeft = b; } }
    zona.scrollTop = fondo ? zona.scrollHeight : y; if (foco) [...zona.querySelectorAll('[data-k]')].find((e) => e.dataset.k === foco)?.focus({ preventScroll: true });
  }
  const zona = (c, p) => x('div', { className: c, ...p });

  function desplegable(clave, titulo, dentro, abierto = false) {
    const d = x('details', { open: U.abiertos.has(clave) || (abierto && !U.cerrados.has(clave)) }, x('summary', { 'data-k': clave }, titulo));
    const llenar = () => { if (d.open && d.children.length === 1) d.append(...plana([dentro()])); }; llenar();
    d.ontoggle = () => { U[d.open ? 'abiertos' : 'cerrados'].add(clave); U[d.open ? 'cerrados' : 'abiertos'].delete(clave); llenar(); }; return d;
  }

  /** Líneas añadidas y quitadas; las cabeceras «---» y «+++» van antes del primer «@@» y no cuentan. */
  function contar(t) { let dentro = false, a = 0, b = 0; for (const s of (t || '').split('\n')) { if (s.startsWith('@@')) dentro = true; else if (dentro) { a += s[0] === '+'; b += s[0] === '-'; } } return [a, b]; }

  /** Diff con número de línea y signo: se entiende sin distinguir el color. */
  function verDiff(t) {
    if (!t) return x('p', 's', 'No hay una comparación de texto para este archivo.');
    let a = 0, b = 0; const l = t.replace(/\n$/, '').split('\n'), max = 1500;
    const caja = x('div', { className: 'dv-diff', tabIndex: 0, role: 'group', 'aria-label': 'Comparación' }, x('div', {}, l.slice(0, max).map((s) => {
      const m = /^@@ -(\d+)(?:,\d+)? \+(\d+)/.exec(s); if (m) { a = +m[1]; b = +m[2]; return x('div', 'dv-h', x('i', {}), x('i', {}), x('span', {}, s)); }
      if (/^(---|\+\+\+|diff |index |\\ )/.test(s) && !(a || b) || s.startsWith('\\ ')) return x('div', 'dv-h', x('i', {}), x('i', {}), x('span', {}, s));
      const c = s[0]; return x('div', c === '+' ? 'dv-mas' : c === '-' ? 'dv-menos' : '', x('i', {}, c === '+' ? '' : a++), x('i', {}, c === '-' ? '' : b++), x('span', {}, s || ' '));
    })));
    return [caja, l.length > max && x('p', 's', `Se muestran ${n(max)} de ${n(l.length)} líneas.`)];
  }

  async function seccion(P) {
    const mio = ++turno; corte?.abort(); corte = new AbortController();
    let G = await api('dev'), D = null, avisado = '';
    const id = () => G.proyectos.some((p) => p.id === G.actual) ? G.actual : null, proyecto = () => G.proyectos.find((p) => p.id === id());
    const dev = (accion, mas) => api('dev', { accion, id: id(), ...mas });
    const hacer = (accion, mas, dicho) => async () => { const r = await dev(accion, typeof mas === 'function' ? mas() : mas); mensaje(r.text || dicho || 'Hecho.'); R.querySelectorAll('[data-si]').forEach((b) => delete b.dataset.si); await traer(); };
    const orden = (accion, t) => async () => { await api('tarea', { accion, id: t.id }); await traer(); };

    // ---------- piezas fijas: solo se crean una vez ----------
    const Z = { barra: zona('dv-barra'), aviso: zona('dv-aviso', { role: 'status' }), lado: zona('dv-lado dv-caja', { 'aria-label': 'Proyecto', role: 'region' }), pestanas: zona('dv-pestanas', { role: 'tablist', 'aria-label': 'Trabajo' }),
      trabajo: zona('dv-hoja', { role: 'tabpanel', id: 'dv-hoja' }), orden: zona('dv-orden'), tarea: zona('dv-tarea', { 'aria-live': 'polite' }), charla: zona('dv-charla', { 'data-fondo': '1', role: 'log', 'aria-label': 'Chat técnico', tabIndex: 0 }) };
    const texto = x('textarea', { rows: 3, value: U.chat, placeholder: 'Pide un cambio, un análisis o pregunta por el proyecto', 'aria-label': 'Mensaje para ULTRON', maxLength: 4000, oninput: () => { U.chat = texto.value; } });
    const enviar = async () => {
      const t = texto.value.trim(); if (!t) return texto.focus();
      await dev('mensaje', { texto: t }); texto.value = U.chat = ''; Z.charla.firma = ''; await traer(); Z.charla.scrollTop = Z.charla.scrollHeight;
    };
    const bEnviar = boton('Enviar', enviar, 'p');
    texto.onkeydown = (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (!bEnviar.disabled) bEnviar.click(); } };
    const ejemplos = x('div', { className: 'dv-ejemplos', 'aria-label': 'Ejemplos' }, EJEMPLOS.map((t) => x('button', { type: 'button', onclick: () => { texto.value = U.chat = t; texto.focus(); texto.setSelectionRange(t.length, t.length); } }, t.replace(/: $/, ''))));

    const linea = x('input', { value: U.orden, autocomplete: 'off', placeholder: 'python -m unittest', 'aria-label': 'Comando', oninput: () => { U.orden = linea.value; } });
    let puntero = 0;
    const lanzar = async () => {
      const c = linea.value.trim(); if (!c) return linea.focus();
      const r = await dev('ejecutar', { comando: c }); U.historial = [...U.historial.filter((v) => v !== c), c].slice(-50); puntero = 0; linea.value = U.orden = '';
      U.confirmar = r.confirm ? { proyecto: id(), comando: c, texto: r.text } : null; if (!r.confirm && r.text) mensaje(r.text.slice(0, 300)); await traer(); Z.trabajo.scrollTop = Z.trabajo.scrollHeight;
    };
    const bLanzar = boton('Ejecutar', lanzar, 'p');
    linea.onkeydown = (e) => {
      if (e.key === 'Enter') { e.preventDefault(); if (!bLanzar.disabled) bLanzar.click(); }
      if (['ArrowUp', 'ArrowDown'].includes(e.key) && U.historial.length) { e.preventDefault(); puntero = Math.max(0, Math.min(U.historial.length, puntero + (e.key === 'ArrowUp' ? 1 : -1))); linea.value = U.orden = puntero ? U.historial[U.historial.length - puntero] : ''; }
    };
    const caja = x('div', 'dv-entrada', x('span', { 'aria-hidden': 'true' }, 'PS >'), linea, bLanzar), pregunta = zona('dv-pregunta');
    Z.orden.append(pregunta, caja);
    const commit = x('input', { value: U.commit, maxLength: 200, placeholder: 'Qué cambia este commit', 'aria-label': 'Mensaje del commit', oninput: () => { U.commit = commit.value; } });
    const guardar = x('div', 'dv-entrada', commit, boton('Crear commit', async () => { if (!commit.value.trim()) return commit.focus(); const r = await dev('commit', { mensaje: commit.value.trim() }); if (r.ok !== false) commit.value = U.commit = ''; mensaje(r.text || 'Commit creado.'); await traer(); }, 'p'));
    const prueba = x('input', { autocomplete: 'off', placeholder: 'Automático', 'aria-label': 'Comando de pruebas' });
    const probar = x('div', 'dv-entrada', prueba, boton('Guardar comando', async () => { await dev('comando_pruebas', { comando: prueba.value.trim() }); mensaje('Comando de pruebas guardado.'); await traer(); }), boton('Compilar', hacer('compilar', {}, 'Compilación en marcha.')), boton('Ejecutar pruebas', hacer('probar', {}, 'Pruebas en marcha.'), 'p'));

    // ---------- abrir proyecto ----------
    const ruta = x('input', { required: true, autocomplete: 'off', placeholder: 'C:\\Users\\Tu\\Documents\\MiProyecto' }), nombre = x('input', { maxLength: 60, placeholder: 'Opcional' }), fallo = x('p', { className: 'dv-fallo', role: 'alert' });
    const dialogo = x('dialog', { className: 'dv-dialogo', 'aria-label': 'Abrir proyecto' }, x('form', { method: 'dialog', onsubmit: async (e) => {
      if (e.submitter?.value === 'no') return; e.preventDefault(); fallo.textContent = '';
      try { await api('dev', { accion: 'abrir', ruta: ruta.value.trim().replace(/^"|"$/g, ''), nombre: nombre.value.trim() }); dialogo.close(); ruta.value = nombre.value = ''; await traer(); } catch (z) { fallo.textContent = z.message; }
    } }, x('h2', {}, 'Abrir proyecto'), x('p', 's', 'ULTRON solo trabajará dentro de esta carpeta. Los permisos se conceden aparte y puedes quitarlos cuando quieras.'), campo('Carpeta', ruta), campo('Nombre', nombre), fallo,
      x('div', 'bot', x('button', { className: 'p', value: 'si' }, 'Abrir'), x('button', { value: 'no', formNoValidate: true }, 'Cancelar'))));
    const abrir = () => { fallo.textContent = ''; dialogo.showModal(); ruta.focus(); };

    [linea, ruta, prueba].forEach((e) => { e.spellcheck = false; });

    // ---------- zonas ----------
    const enMarcha = () => { const t = (D?.tareas || []).filter((v) => VIVAS.includes(v.estado)); return t.sort((a, b) => VIVAS.indexOf(a.estado) - VIVAS.indexOf(b.estado)); };
    function barraSuperior() {
      const p = proyecto(), g = D?.analisis?.git, t = D?.pruebas?.[0], c = D?.comandos?.filter((v) => v.tipo === 'compilacion').sort((a, b) => b.ts - a.ts)[0], u = D?.consumo;
      const sel = p && lista(G.proyectos.map((v) => [v.id, v.nombre]), p.id); if (sel) { sel.dataset.k = 'proyecto'; sel.setAttribute('aria-label', 'Proyecto abierto'); sel.onchange = () => { U.confirmar = null; G.actual = G.proyectos.find((v) => String(v.id) === sel.value).id; D = null; dev('elegir').then(traer).catch((e) => mensaje(e.message)); }; }
      const dato = (k, v, clase, ayuda) => x('div', { className: 'dv-dato', title: ayuda || '' }, x('small', {}, k), x('span', clase ? 'dv-marca ' + clase : '', v));
      return [x('div', 'dv-cual', x('h1', {}, 'Developer Mode'), sel, x('button', { type: 'button', 'data-k': 'abrir', onclick: abrir }, 'Abrir proyecto')),
        x('div', 'dv-datos', p && dato('Rama', !D ? 'Leyendo' : g?.hay ? g.rama || 'sin commits' : 'sin Git'), dato('Modelo', G.modelo || 'sin modelo', G.modelo ? '' : 'mal'),
          p && dato('Pruebas', !t ? 'sin ejecutar' : t.ok ? cuantos(t.total, 'correcta', 'correctas') : t.fallan?.length ? `fallan ${t.fallan.length} de ${n(t.total)}` : 'con errores', !t ? '' : t.ok ? 'bien' : 'mal', t && hora(t.ts)),
          p && dato('Compilación', !c ? 'sin ejecutar' : c.codigo === 0 ? 'correcta' : c.codigo == null ? 'en marcha' : 'con errores', !c || c.codigo == null ? '' : c.codigo === 0 ? 'bien' : 'mal', c && hora(c.ts)),
          p && dato('Consumo', `${n(u?.tokens)} tokens${u?.usd > 0 ? `, ${u.usd.toFixed(3)} USD` : ''}`, '', u ? cuantos(u.consultas, 'consulta', 'consultas') : '')),
        x('label', 'c dv-activo', x('input', { type: 'checkbox', checked: G.activo, 'data-k': 'activo', onchange: (e) => dev('activar', { si: e.target.checked }).then(traer).catch((z) => { e.target.checked = !e.target.checked; mensaje(z.message); }) }), x('span', {}, G.activo ? 'Activado' : 'Desactivado'))];
    }
    function lateral() {
      const p = proyecto(), a = D?.analisis; if (!p) return null;
      const grupo = (t, l) => l?.length > 0 && [x('dt', {}, t), x('dd', {}, l.slice(0, 12).join(', ') + (l.length > 12 ? ` y ${l.length - 12} más` : ''))];
      const lenguas = Object.entries(a?.lenguajes || {}).sort((q, w) => w[1] - q[1]), total = lenguas.reduce((s, [, v]) => s + v, 0);
      return [x('p', 'dv-ruta', p.ruta), p.existe === false && x('p', 'dv-fallo', 'La carpeta ya no está en esa dirección.'),
        desplegable('analisis', 'Análisis', () => !a ? x('p', 's', 'Analizando el proyecto.') : [x('p', 's', `${cuantos(a.archivos, 'archivo', 'archivos')}, ${cuantos(a.lineas, 'línea', 'líneas')}.`),
          lenguas.length > 0 && x('ul', 'dv-lenguas', lenguas.slice(0, 6).map(([k, v]) => x('li', {}, x('span', {}, k), x('span', {}, n(v)), x('i', { style: `width:${Math.max(2, v / total * 100)}%`, 'aria-hidden': 'true' })))),
          x('dl', 'dv-dl', grupo('Frameworks', a.frameworks), grupo('Entradas', a.entradas), grupo('Pruebas', a.pruebas), grupo('Configuración', a.configuraciones), grupo('Dependencias', a.dependencias))], true),
        desplegable('permisos', 'Permisos', () => [PERMISOS.map(([k, t, d]) => { const c = x('input', { type: 'checkbox', role: 'switch', checked: !!p.permisos[k], 'data-k': 'permiso-' + k, onchange: () => dev('permiso', { permiso: k, si: c.checked }).then(traer).catch((e) => { c.checked = !c.checked; mensaje(e.message); }) }); return x('label', 'dv-permiso', x('span', {}, x('b', {}, t), x('small', {}, G.niveles?.[k] || d)), c); }),
          x('p', 's', G.niveles?.administracion || 'Todo lo demás, como borrar o ejecutar comandos desconocidos, te pide autorización cada vez.')], true),
        desplegable('modificados', `Archivos modificados (${D?.cambios?.length || 0})`, () => D?.cambios?.length ? x('ul', 'dv-archivos', D.cambios.map((c) => x('li', {}, x('button', { type: 'button', 'data-k': 'm-' + c.ruta, onclick: () => { U.tab = 'cambios'; U.vista = 'trabajo'; U.abiertos.add('c-' + c.ruta); U.cerrados.delete('c-' + c.ruta); Z.trabajo.firma = ''; pintarTodo(); [...Z.trabajo.querySelectorAll('[data-k]')].find((e) => e.dataset.k === 'c-' + c.ruta)?.scrollIntoView({ block: 'start' }); } }, x('b', { title: c.estado }, c.estado[0].toUpperCase()), c.ruta)))) : x('p', 's', 'Ninguno todavía.'), true),
        desplegable('leidos', `Archivos inspeccionados (${D?.leidos?.length || 0})`, () => D?.leidos?.length ? x('ul', 'dv-archivos', D.leidos.map((r) => x('li', {}, r))) : x('p', 's', 'Ninguno todavía.')),
        desplegable('modelos', 'Modelos', () => G.modelos?.length ? x('ul', 'dv-modelos', G.modelos.map((m) => x('li', {}, x('b', {}, m.nombre), x('small', {}, `${m.ok ? 'Disponible' : m.motivo}. Herramientas: ${m.herramientas}.`)))) : x('p', 's', 'No hay modelos configurados.')),
        x('div', 'bot', doble('Quitar de la lista', 'Pulsa otra vez', hacer('quitar', {}, 'Proyecto quitado de la lista. Sus archivos siguen en su sitio.')))];
    }
    const HOJAS = {
      cambios: () => { const c = D.cambios || []; return !c.length ? vacio('Sin cambios', 'Aquí verás, línea por línea, lo que ULTRON modifique en el proyecto.') : [x('div', 'dv-herramientas', x('p', 's', `${cuantos(c.length, 'archivo cambiado', 'archivos cambiados')} desde el último punto aceptado.`), boton('Aceptar cambios', hacer('aceptar', {}, 'Cambios aceptados.')), doble('Deshacer todo', 'Pulsa otra vez para deshacer', hacer('deshacer', { ruta: '' }, 'Cambios deshechos.'))),
        c.map((v, i) => { const [mas, menos] = contar(v.diff); return x('div', 'dv-cambio', desplegable('c-' + v.ruta, [marca(v.estado, v.estado === 'borrado' ? 'mal' : ''), x('code', {}, v.ruta), x('small', {}, `+${mas} −${menos}`)], () => [verDiff(v.diff), x('div', 'bot', doble('Deshacer este archivo', 'Pulsa otra vez', hacer('deshacer', { ruta: v.ruta }, 'Archivo restaurado.')))], i < 3)); })]; },
      terminal: () => { const c = [...(D.comandos || [])].sort((a, b) => a.ts - b.ts); return !c.length ? vacio('Terminal sin actividad', 'Los comandos que ejecutes tú o ULTRON aparecerán aquí con su salida completa.') : c.map((v) => x('article', 'dv-comando', x('header', {}, x('code', {}, v.comando), v.codigo == null ? marca('en marcha', '') : marca(v.codigo === 0 ? 'correcto' : `error ${v.codigo}`, v.codigo === 0 ? 'bien' : 'mal')),
        x('small', {}, [hora(v.ts), dur(v.segundos), v.tipo !== 'comando' && { pruebas: 'pruebas', compilacion: 'compilación', instalacion: 'instalación' }[v.tipo], v.aislado ? 'aislado: solo puede escribir en el proyecto' : 'sin aislar'].filter(Boolean).join(', ')), x('pre', { tabIndex: 0, 'data-k': 's-' + v.id }, v.salida || '(sin salida)'))); },
      pruebas: () => { const t = D.pruebas || []; return !t.length ? vacio('Todavía no se han ejecutado', 'Pulsa «Ejecutar pruebas». Si el comando está vacío, ULTRON usa el que detecte en el proyecto.') : t.map((v, i) => x('article', 'dv-comando', x('header', {}, x('code', {}, v.comando), marca(v.ok ? 'correctas' : 'con fallos', v.ok ? 'bien' : 'mal')), x('small', {}, `${hora(v.ts)}, ${cuantos(v.total, 'prueba', 'pruebas')}`), v.comparacion && x('p', {}, v.comparacion),
        v.fallan?.length > 0 && desplegable(`t-${v.ts}`, `${v.fallan.length} ${v.fallan.length === 1 ? 'falla' : 'fallan'}`, () => x('ul', 'dv-archivos', v.fallan.map((f) => x('li', {}, f))), !i))); },
      historial: () => { const o = D.operaciones || []; return !o.length ? vacio('Sin operaciones', 'Cada lectura, edición y comando quedará registrado aquí.') : x('ol', 'dv-registro', o.map((v) => x('li', {}, x('time', {}, hora(v.ts)), x('div', {}, x('b', {}, v.herramienta.replace(/^dev_/, '').replaceAll('_', ' ')), v.detalle && x('code', {}, v.detalle), v.tarea != null && x('small', {}, `Tarea ${v.tarea}`)), marca(v.ok ? 'hecha' : 'falló', v.ok ? 'bien' : 'mal')))); },
      procesos: () => { const l = D.procesos || []; return !l.length ? vacio('Ningún proceso abierto', 'Los servidores y tareas largas del proyecto se controlan desde aquí.') : l.map((v) => x('article', 'dv-comando', x('header', {}, x('code', {}, v.comando), marca(v.vivo ? 'en marcha' : 'terminado', v.vivo ? 'bien' : ''), v.vivo && doble('Detener', 'Pulsa otra vez', hacer('detener_proceso', { proceso: v.id }, 'Proceso detenido.'))), x('pre', { tabIndex: 0, 'data-k': 'p-' + v.id }, v.salida || '(sin salida)'))); }
    };
    function tareaViva() {
      const l = enMarcha(); if (!l.length) return [];
      const t = l[0], corre = ['en curso', 'en revisión'].includes(t.estado), auto = t.estado === 'por autorizar';
      return x('div', auto ? 'dv-pide' : 'dv-marcha', x('div', 'linea', x('b', {}, t.titulo), marca(auto ? 'necesita tu permiso' : corre ? FASES[t.fase] || t.estado : t.estado, auto ? 'mal' : corre ? 'vivo' : '')),
        auto ? [x('p', 'dv-texto', t.permiso?.pregunta || 'La tarea pide autorización para continuar.'), t.permiso?.detalle && x('pre', { className: 'dv-detalle', tabIndex: 0 }, t.permiso.detalle)] : [x('small', {}, [cuantos(t.acciones, 'acción', 'acciones'), cuantos(t.consultas, 'consulta', 'consultas'), t.segundos > 0 && dur(t.segundos), t.intentos > 0 && `intento ${t.intentos + 1}`].filter(Boolean).join(', ')), t.error && x('p', 'dv-texto dv-fallo', t.error), t.proximo && x('small', {}, `Lo intentará de nuevo: ${hora(t.proximo)}`)],
        x('div', 'bot', auto ? [boton('Autorizar esta vez', orden('autorizar', t), 'p'), boton('No autorizar', orden('denegar', t))] : [t.estado === 'pausada' ? boton('Reanudar', orden('reanudar', t), 'p') : ['en curso', 'en revisión', 'en espera'].includes(t.estado) && boton('Pausar', orden('pausar', t)), doble('Cancelar tarea', 'Pulsa otra vez', orden('cancelar', t))]),
        l.length > 1 && x('small', {}, `${cuantos(l.length - 1, 'tarea más', 'tareas más')} en este proyecto.`));
    }

    const boton2 = (k, t) => x('button', { type: 'button', 'data-vista': k, onclick: () => { U.vista = k; vista(); } }, t);
    const vistas = x('div', { className: 'dv-vistas', role: 'group', 'aria-label': 'Panel visible' }, boton2('proyecto', 'Proyecto'), boton2('trabajo', 'Trabajo'), boton2('chat', 'Chat'));
    const pie = zona('dv-pie'), chat = x('section', { className: 'dv-chat dv-caja', 'aria-label': 'Chat técnico' }, x('h2', {}, 'Chat técnico'), Z.tarea, Z.charla, ejemplos, x('div', 'dv-escribir', texto, bEnviar));
    const centro = x('section', { className: 'dv-centro dv-caja', 'aria-label': 'Trabajo' }, Z.pestanas, Z.trabajo, pie), cuerpo = x('div', 'dv-cuerpo', Z.lado, centro, chat), nada = zona('dv-nada'), R = x('div', 'dv', x('div', 'dv-marco', Z.barra, Z.aviso, vistas, cuerpo, nada), dialogo);
    const vista = () => { R.dataset.vista = U.vista; vistas.querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.vista === U.vista)); };
    function elegir(k) { U.tab = k; Z.trabajo.scrollTop = 0; pintarTodo(); if (k === 'terminal') Z.trabajo.scrollTop = Z.trabajo.scrollHeight; Z.pestanas.querySelector('[aria-selected=true]')?.focus(); }

    function pintarTodo() {
      const p = proyecto(), activo = document.activeElement; vista(); R.classList.toggle('dv-sin', !p || !G.activo);
      pintar(Z.barra, [G.activo, G.proyectos, G.actual, G.modelo, D?.analisis?.git, D?.pruebas?.[0], D?.comandos?.filter((c) => c.tipo === 'compilacion'), D?.consumo], barraSuperior);
      pintar(Z.aviso, [avisado, G.sandbox, !!p, G.activo], () => [avisado && x('p', 'dv-fallo', avisado), p && G.activo && G.sandbox && !G.sandbox.ok && x('p', {}, `Los comandos no se pueden aislar: ${G.sandbox.motivo || 'motivo desconocido'}.`)]);
      pintar(nada, [G.activo, !!p, G.proyectos.length], () => !G.activo ? vacio('Developer Mode está desactivado', 'Al activarlo, ULTRON podrá leer, modificar y probar los proyectos que abras, solo con los permisos que concedas a cada uno.', boton('Activar Developer Mode', hacer('activar', { si: true }, 'Developer Mode activado.'), 'p')) : !p && vacio('Abre tu primer proyecto', 'Elige la carpeta en la que ULTRON va a trabajar. No verá nada fuera de ella.', boton('Abrir proyecto', abrir, 'p')));
      if (!p || !G.activo) return;
      pintar(Z.lado, [p, G.niveles, G.modelos, D?.analisis, D?.cambios?.map((c) => [c.ruta, c.estado]), D?.leidos], lateral);
      const cuenta = { cambios: D?.cambios?.length, procesos: D?.procesos?.filter((v) => v.vivo).length, pruebas: D?.pruebas?.[0]?.fallan?.length };
      pintar(Z.pestanas, [U.tab, cuenta], () => PESTANAS.map(([k, t], i) => x('button', { type: 'button', role: 'tab', 'data-k': 'tab-' + k, 'aria-selected': String(k === U.tab), 'aria-controls': 'dv-hoja', tabIndex: k === U.tab ? 0 : -1, onclick: () => elegir(k), onkeydown: (e) => { const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key]; if (d) elegir(PESTANAS[(i + d + PESTANAS.length) % PESTANAS.length][0]); } }, t, cuenta[k] > 0 && x('small', {}, cuenta[k]))));
      Z.trabajo.setAttribute('aria-label', PESTANAS.find(([k]) => k === U.tab)[1]); Z.trabajo.dataset.fondo = U.tab === 'terminal' ? '1' : ''; if (Z.trabajo.tab !== U.tab) { Z.trabajo.firma = ''; Z.trabajo.tab = U.tab; }
      if (D) pintar(Z.trabajo, [U.tab, { cambios: D.cambios, terminal: D.comandos, pruebas: D.pruebas, historial: D.operaciones, procesos: D.procesos }[U.tab]], HOJAS[U.tab]); else pintar(Z.trabajo, 'espera', () => x('p', 's', 'Leyendo el proyecto.'));
      const debajo = U.tab === 'terminal' ? Z.orden : U.tab === 'pruebas' ? probar : U.tab === 'cambios' && D?.analisis?.git?.hay && (D.cambios?.length || D.analisis.git.cambios?.length) ? guardar : null;
      if (pie.firstChild !== debajo) pie.replaceChildren(...(debajo ? [debajo] : [])); if (document.activeElement !== prueba && prueba.antes !== p.id + p.comando_pruebas) { prueba.value = p.comando_pruebas || ''; prueba.antes = p.id + p.comando_pruebas; }
      pintar(pregunta, U.confirmar, () => U.confirmar && x('div', 'dv-pide', x('p', 'dv-texto', U.confirmar.texto), x('div', 'bot', boton('Ejecutar', async () => { const k = U.confirmar; U.confirmar = null; try { const r = await dev('ejecutar', { id: k.proyecto, comando: k.comando, confirmado: true }); mensaje((r.text || 'Hecho.').slice(0, 300)); } finally { await traer(); } }, 'p'), boton('Cancelar', () => { U.confirmar = null; pintarTodo(); }))));
      const l = enMarcha(); pintar(Z.tarea, l, tareaViva); chat.classList.toggle('dv-atencion', l.some((t) => t.estado === 'por autorizar'));
      const av = l.some((t) => t.estado === 'por autorizar'); vistas.querySelector('[data-vista=chat]').textContent = av ? 'Chat: necesita permiso' : 'Chat';
      const conv = D?.conversacion || []; ejemplos.classList.toggle('dv-pocos', conv.length > 0);
      pintar(Z.charla, conv, () => conv.length ? conv.map((m) => x('div', m.rol === 'user' ? 'dv-u' : 'dv-a', m.texto, x('small', {}, [hora(m.ts), m.rol !== 'user' && m.proveedor].filter(Boolean).join(', ')))) : D && vacio('Dile qué quieres conseguir', 'ULTRON inspecciona el proyecto, hace los cambios y los prueba. Puedes escribirle mientras trabaja.'));
      if (activo?.isConnected && document.activeElement !== activo) activo.focus({ preventScroll: true });
    }

    let trayendo = null, otra = false;
    async function leer() { const g = await api('dev'), quien = g.proyectos.some((p) => p.id === g.actual) ? g.actual : null, d = g.activo && quien ? await api('dev_proyecto?id=' + encodeURIComponent(quien)) : null; if (mio === turno) { G = g; D = d; avisado = ''; pintarTodo(); } }
    async function traer() { if (trayendo) { otra = true; return trayendo; } trayendo = (async () => { do { otra = false; await leer(); } while (otra && mio === turno); })().finally(() => { trayendo = null; }); return trayendo; }
    const visible = () => new Promise((ok) => { if (!document.hidden) return ok(); const f = () => { if (!document.hidden || mio !== turno) { document.removeEventListener('visibilitychange', f); ok(); } }; document.addEventListener('visibilitychange', f); });
    async function vigilar(senal) {
      let v = -1; while (mio === turno) {
        try {
          await visible(); if (mio !== turno) return;
          const r = await fetch('/api/version?desde=' + v, { headers: { 'X-Tron': TOKEN }, signal: senal }); if (r.status === 403) return location.reload(); if (!r.ok) throw Error('El núcleo no responde bien.');
          const d = await r.json(); if (d.version !== v || avisado) { v = d.version; await traer(); } await new Promise((ok) => setTimeout(ok, 400)); // agrupa ráfagas
        } catch (e) { if (mio !== turno || e.name === 'AbortError') return; avisado = e.message === 'Failed to fetch' ? 'Perdí la conexión con el núcleo. Lo intento de nuevo.' : e.message; pintarTodo(); await new Promise((ok) => setTimeout(ok, 3000)); }
      }
    }
    repintar = () => { if (mio === turno) pintarTodo(); }; pintarTodo(); P.append(R); setTimeout(() => { if (mio === turno) vigilar(corte.signal); });
  }
  window.SECCIONES = { ...window.SECCIONES, dev: ['Developer Mode', seccion, true] };
})();
