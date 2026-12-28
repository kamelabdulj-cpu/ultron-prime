// Image Studio: arrastra una imagen, pide el cambio con tus palabras y compara. Todo lo que se ve sale del núcleo.
(() => {
  const FASES = [['entendiendo', 'Entender la imagen'], ['cambiando', 'Cambiar de modelo'], ['editando', 'Editar']];
  const EJEMPLOS = ['Cambia el fondo por una ciudad futurista', 'Mejora la iluminación sin modificar la cara', 'Elimina a la persona que aparece detrás', 'Haz que parezca una fotografía profesional'];
  const U = { texto: '', corte: 50, contra: '', cache: new Map(), modo: 'palabras', fuerza: 0 };   // sobrevive a los refrescos
  let turno = 0, D = null, R = null;
  addEventListener('seccion', () => { turno++; });
  const gb = (b) => (b / 2 ** 30).toFixed(1).replace('.', ',');
  const tiempo = (s) => s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${s % 60} s`;
  const orden = async (d) => { const r = await api('estudio', d); if (r.text) mensaje(r.text); await refrescar(true); return r; };
  const nombreV = (v) => v.id === 'v0' ? 'Original' : 'Versión ' + v.id.slice(1).replace('_', '');

  async function foto(id, v) {
    const k = id + v; if (!U.cache.has(k)) { if (U.cache.size > 40) U.cache.delete(U.cache.keys().next().value); U.cache.set(k, api(`estudio_imagen?id=${id}&v=${v}`).then((r) => r.url).catch((e) => { U.cache.delete(k); throw e; })); }
    return U.cache.get(k);
  }
  const img = (id, v, alt, cl) => { const i = h('img', { alt, className: cl || '', draggable: false }); foto(id, v).then((u) => { i.src = u; }).catch(() => { i.alt = 'No pude cargar esta versión'; }); return i; };

  async function anadir(f) {
    if (!f) return; if (f.size > 25e6) return mensaje('La imagen es demasiado grande: el máximo son 25 MB.');
    mensaje('Preparando la imagen');
    const datos = await new Promise((si, no) => { const l = new FileReader(); l.onload = () => si(l.result); l.onerror = () => no(new Error('No pude leer ese archivo.')); l.readAsDataURL(f); });
    U.contra = ''; await orden({ accion: 'nueva', datos: String(datos).split(',')[1] || '', nombre: f.name || 'Imagen pegada' });
  }
  const primera = (l) => [...(l || [])].find((f) => f.type.startsWith('image/'));
  const elegirArchivo = () => { const i = h('input', { type: 'file', accept: 'image/*' }); i.onchange = () => anadir(primera(i.files)).catch((e) => mensaje(e.message)); i.click(); };

  function visor(p, v) {
    if (!v.padre) return h('div', { className: 'es-visor' }, img(p.id, v.id, nombreV(v)));
    const contra = p.versiones.find((x) => x.id === U.contra && x.id !== v.id) || p.versiones.find((x) => x.id === v.padre) || p.versiones[0], misma = contra.ancho * v.alto === contra.alto * v.ancho || Math.abs(contra.ancho / contra.alto - v.ancho / v.alto) < .02;
    const elige = h('select', { 'aria-label': 'Comparar con' }, p.versiones.filter((x) => x.id !== v.id).map((x) => h('option', { value: x.id, selected: x.id === contra.id }, nombreV(x)))); elige.onchange = () => { U.contra = elige.value; pintar(); };
    const pie = h('div', { className: 'es-compara' }, h('span', {}, 'Antes: '), elige, h('span', { className: 'es-der' }, 'Después: ' + nombreV(v).toLowerCase()));
    if (!misma) return h('div', { className: 'es-marco' }, h('div', { className: 'es-visor es-dos' }, img(p.id, contra.id, 'Antes'), img(p.id, v.id, 'Después')), pie); // al ampliar el encuadre no se pueden superponer
    const caja = h('div', { className: 'es-visor es-corte' }, img(p.id, v.id, 'Después'), img(p.id, contra.id, 'Antes', 'es-antes')), barra = h('input', { type: 'range', min: 0, max: 100, value: U.corte, 'aria-label': 'Deslizar entre antes y después' });
    const mover = () => { U.corte = barra.value; caja.style.setProperty('--corte', U.corte + '%'); }; barra.oninput = mover; mover(); caja.append(h('i', { className: 'es-linea' }), barra);
    return h('div', { className: 'es-marco' }, caja, pie);
  }

  function verPlan(plan, extra) {
    if (!plan) return null; const li = (t, l) => l?.length ? [h('dt', {}, t), h('dd', {}, l.join(', '))] : [];
    return h('div', { className: 'es-plan' }, h('p', {}, plan.objetivo), h('dl', {}, ...li('Modifica', plan.modificar), ...li('Conserva', plan.conservar), ...li('Cómo', plan.pasos.map((x) => D.tecnicas[x.tecnica])), ...(extra || [])),
      h('details', {}, h('summary', {}, 'Detalles técnicos'), h('p', { className: 's' }, plan.escena), plan.pasos.map((x, i) => h('div', { className: 'es-tec' }, h('b', {}, `${i + 1}. ${D.tecnicas[x.tecnica]}`), x.zonas.length ? h('p', {}, 'Zonas: ' + x.zonas.map((z) => z.que).join(', ')) : null, x.proteger.length ? h('p', {}, 'Protege: ' + x.proteger.map((z) => z.que).join(', ')) : null,
        x.tecnica === 'ajuste' ? h('p', {}, Object.entries(x.ajustes).filter(([, n]) => n).map(([k, n]) => `${k} ${n > 0 ? '+' : ''}${Math.round(n * 100)}`).join(', ')) : x.tecnica === 'tinte' ? h('p', {}, 'Color ' + x.color) : [h('p', {}, 'Pide: ' + x.positivo), h('p', {}, 'Evita: ' + x.negativo), h('p', {}, `Intensidad ${Math.round(x.fuerza * 100)} %`)]))));
  }

  // ---------- manual: pincel, texto y valores ----------
  const MODOS = [['eliminar', 'Quitar'], ['cambiar', 'Cambiar'], ['anadir', 'Añadir'], ['ajuste', 'Luz y color'], ['ampliar', 'Ampliar'], ['estilo', 'Estilo'], ['mejorar', 'Nitidez']];
  const AYUDA = { eliminar: 'Pinta por encima de lo que quieres borrar, con un poco de margen. El texto es opcional: describe lo que debería verse detrás.', cambiar: 'Pinta la parte que cambia y escribe cómo debe quedar.', anadir: 'Pinta el hueco donde irá y escribe qué aparece.',
    ajuste: 'Afecta a lo pintado, o a toda la imagen si no pintas nada. No usa IA.', ampliar: 'Alarga la imagen por los lados que elijas.', estilo: 'Rehace la zona pintada, o toda la imagen, con otro aspecto.', mejorar: 'Aumenta el tamaño y la nitidez de toda la imagen.' };
  const M = { clave: '', capa: null, atras: [], grueso: 40, borra: false, pinta: false, d: { tecnica: 'eliminar', positivo: '', negativo: '', fuerza: 1, margen: 0, cantidad: 1, invertir: false, traducir: true, lados: [], ajustes: { brillo: 0, contraste: 0, saturacion: 0, temperatura: 0, vineta: 0 } } };
  const conPincel = () => !['ampliar', 'mejorar'].includes(M.d.tecnica);
  function capa(p, v) {
    const k = p.id + v.id; if (M.clave === k) return M.capa; const e = Math.min(1, 1600 / Math.max(v.ancho, v.alto)), c = h('canvas', { className: 'es-capa', width: Math.round(v.ancho * e), height: Math.round(v.alto * e) }), x = c.getContext('2d', { willReadFrequently: true });
    const recuerda = () => { M.atras.push(x.getImageData(0, 0, c.width, c.height)); if (M.atras.length > 12) M.atras.shift(); };
    const punto = (ev) => { const b = c.getBoundingClientRect(), s = Math.min(b.width / c.width, b.height / c.height); return [(ev.clientX - b.left - (b.width - c.width * s) / 2) / s, (ev.clientY - b.top - (b.height - c.height * s) / 2) / s, s]; };
    let ant = null; const raya = (ev) => { const [px, py, s] = punto(ev); x.globalCompositeOperation = M.borra || ev.buttons === 2 ? 'destination-out' : 'source-over'; x.strokeStyle = '#ff2a37'; x.lineCap = x.lineJoin = 'round'; x.lineWidth = M.grueso / s; x.beginPath(); x.moveTo(...(ant || [px, py])); x.lineTo(px, py + .01); x.stroke(); ant = [px, py]; };
    const aro = (ev) => { const a = c.parentNode?.querySelector('.es-aro'); if (!a) return; const b = c.parentNode.getBoundingClientRect(); a.hidden = false; a.style.cssText = `width:${M.grueso}px;height:${M.grueso}px;left:${ev.clientX - b.left}px;top:${ev.clientY - b.top}px`; };
    c.onpointerdown = (ev) => { if (!conPincel()) return; ev.preventDefault(); c.setPointerCapture(ev.pointerId); recuerda(); M.pinta = true; ant = null; raya(ev); };
    c.onpointermove = (ev) => { aro(ev); if (M.pinta) for (const q of ev.getCoalescedEvents?.().length ? ev.getCoalescedEvents() : [ev]) raya(q); }; c.onpointerup = c.onpointercancel = () => { M.pinta = false; ant = null; }; c.onpointerleave = () => { const a = c.parentNode?.querySelector('.es-aro'); if (a) a.hidden = true; }; c.oncontextmenu = (ev) => ev.preventDefault();
    Object.assign(M, { clave: k, capa: c, atras: [] }); return c;
  }
  const limpiar = () => { const c = M.capa; M.atras.push(c.getContext('2d').getImageData(0, 0, c.width, c.height)); c.getContext('2d').clearRect(0, 0, c.width, c.height); };
  function mascara() { // blanco lo pintado, negro lo demás; vacía si no hay nada
    const c = M.capa, a = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let hay = false; for (let i = 3; i < a.length; i += 4) if (a[i] > 127) { hay = true; break; } if (!hay) return '';
    const o = h('canvas', { width: c.width, height: c.height }), x = o.getContext('2d'); x.drawImage(c, 0, 0); x.globalCompositeOperation = 'source-in'; x.fillStyle = '#fff'; x.fillRect(0, 0, o.width, o.height); x.globalCompositeOperation = 'destination-over'; x.fillStyle = '#000'; x.fillRect(0, 0, o.width, o.height); return o.toDataURL('image/png');
  }
  const regla = (t, v, a, b, f, ver) => { const s = h('span', { className: 's' }, ver(v)), i = h('input', { type: 'range', min: a, max: b, value: v }); i.oninput = () => { f(+i.value); s.textContent = ver(+i.value); }; return h('label', { className: 'es-regla' }, h('span', {}, t, s), i); };
  function manual(p, v) {
    const d = M.d, tex = (k, t, ph, filas) => { const c = h('textarea', { rows: filas, placeholder: ph }); c.value = d[k]; c.oninput = () => { d[k] = c.value; }; return h('label', { className: 'es-texto' }, h('span', {}, t), c); }, genera = d.tecnica !== 'ajuste', zona = ['eliminar', 'cambiar', 'anadir'].includes(d.tecnica), pc = (n) => `${n} %`;
    const aplicar = async () => { const r = await orden({ accion: 'manual', ...d, mascara: conPincel() ? mascara() : '' }); if (r.ok) U.contra = ''; };
    return h('div', { className: 'es-manual' }, h('div', { className: 'es-modos', role: 'group', 'aria-label': 'Qué hacer' }, MODOS.map(([k, n]) => h('button', { type: 'button', 'aria-pressed': String(d.tecnica === k), onclick: () => { d.tecnica = k; d.fuerza = k === 'cambiar' ? .8 : k === 'estilo' ? .5 : 1; pintar(); } }, n))), h('p', { className: 's' }, AYUDA[d.tecnica]),
      conPincel() && h('div', { className: 'es-pincel' }, h('div', { className: 'es-modos' }, [[false, 'Pincel'], [true, 'Borrador']].map(([b, n]) => h('button', { type: 'button', 'aria-pressed': String(M.borra === b), onclick: () => { M.borra = b; pintar(); } }, n))), regla('Grosor', M.grueso, 6, 160, (n) => { M.grueso = n; }, (n) => `${n} px`),
        boton('Deshacer', () => { const a = M.atras.pop(); if (a) M.capa.getContext('2d').putImageData(a, 0, 0); }), boton('Limpiar', limpiar), casilla('Editar todo menos lo pintado', d.invertir, async (x) => { d.invertir = x; })),
      genera && d.tecnica !== 'mejorar' && h('div', { className: 'es-dostextos' }, tex('positivo', d.tecnica === 'eliminar' ? 'Qué se ve detrás (opcional)' : 'Qué quieres que aparezca', d.tecnica === 'eliminar' ? 'Por ejemplo: pared de ladrillo' : 'Por ejemplo: una chaqueta de cuero roja', 2), tex('negativo', 'Qué evitar (opcional)', 'Por ejemplo: texto, manchas', 2)),
      d.tecnica === 'ampliar' && h('div', { className: 'es-pincel' }, ['arriba', 'abajo', 'izquierda', 'derecha'].map((x) => casilla(x[0].toUpperCase() + x.slice(1), d.lados.includes(x), async (si) => { d.lados = si ? [...d.lados, x] : d.lados.filter((y) => y !== x); }))),
      !genera && h('div', { className: 'es-luces' }, [['brillo', 'Brillo'], ['contraste', 'Contraste'], ['saturacion', 'Saturación'], ['temperatura', 'Temperatura'], ['vineta', 'Viñeta']].map(([k, n]) => regla(n, Math.round(d.ajustes[k] * 100), k === 'vineta' ? 0 : -100, 100, (x) => { d.ajustes[k] = x / 100; }, (x) => (x > 0 ? '+' : '') + x))),
      h('div', { className: 'es-pincel' }, genera && !['ampliar', 'mejorar'].includes(d.tecnica) && regla('Cuánto cambia', Math.round(d.fuerza * 100), 10, 100, (n) => { d.fuerza = n / 100; }, pc), zona && regla('Margen extra', d.margen, 0, 60, (n) => { d.margen = n; }, String), zona && regla('Resultados', d.cantidad, 1, 4, (n) => { d.cantidad = n; }, String), genera && d.tecnica !== 'mejorar' && casilla('Traducir el texto con la IA', d.traducir, async (x) => { d.traducir = x; }), boton('Aplicar', aplicar, 'p')));
  }

  const pasoTxt = (t) => (t.paso || 'Empezando') + (t.fase === 'editando' && t.pct ? ` (${t.pct} %)` : '');
  const lineas = (c) => c.length ? c.map((x) => `${String(Math.floor(x.t / 60)).padStart(2, '0')}:${String(x.t % 60).padStart(2, '0')}  ${x.texto}`).join('\n') : 'En espera. Aquí verás lo que se ejecuta.';
  function consola(t) { const p = h('pre', { className: 'es-consola', tabIndex: 0, 'aria-label': 'Lo que se está ejecutando' }, lineas(t.consola)); requestAnimationFrame(() => { p.scrollTop = p.scrollHeight; }); return p; }
  function vivo(t, r) { // solo lo que cambia a cada momento, sin volver a pintar la imagen
    const q = (s) => R.querySelector(s), c = q('.es-consola'); if (c) { const x = lineas(t.consola); if (c.textContent !== x) { const abajo = c.scrollHeight - c.scrollTop - c.clientHeight < 30; c.textContent = x; if (abajo) c.scrollTop = c.scrollHeight; } }
    if (q('.es-trabajo')) { q('.es-reloj').textContent = tiempo(t.segundos); q('.es-paso').textContent = pasoTxt(t); const b = q('.es-trabajo .barra'); b.classList.toggle('sinfin', t.fase !== 'editando' || !t.pct); b.setAttribute('aria-valuenow', t.pct); b.firstChild.style.width = `${t.pct}%`; }
    [[r.ram_usada, r.ram_total], [r.vram_usada, r.vram_total]].forEach(([u, n], i) => { const m = R.querySelectorAll('.es-med')[i]; if (m && n) { m.querySelector('.s').textContent = `${gb(u)} de ${gb(n)} GB`; m.querySelector('i').style.width = `${100 * u / n}%`; } });
  }

  function progreso(t) {
    const i = FASES.findIndex(([k]) => k === t.fase);
    return h('section', { className: 'es-trabajo', 'aria-live': 'polite' }, h('div', { className: 'linea' }, h('b', {}, t.orden), h('span', { className: 's es-reloj' }, tiempo(t.segundos))),
      h('ol', {}, FASES.map(([, n], j) => h('li', { className: j < i ? 'ya' : j === i ? 'va' : '' }, n))), h('p', { className: 'es-paso' }, pasoTxt(t)),
      h('div', { className: `barra${t.fase !== 'editando' || !t.pct ? ' sinfin' : ''}`, role: 'progressbar', 'aria-valuenow': t.pct, 'aria-valuemin': 0, 'aria-valuemax': 100 }, h('i', { style: `width:${t.pct}%` })), boton('Cancelar', () => orden({ accion: 'cancelar' })));
  }

  function medidor(n, usada, total) { return h('div', { className: 'es-med' }, h('div', { className: 'linea' }, h('span', {}, n), h('span', { className: 's' }, total ? `${gb(usada)} de ${gb(total)} GB` : 'Sin dato')), h('div', { className: 'barra' }, h('i', { style: `width:${total ? 100 * usada / total : 0}%` }))); }

  function elegirIA(t) {
    const s = h('select', { disabled: !!t.fase }, D.ias.map((m) => h('option', { value: m.id, selected: m.elegida, disabled: !m.sirve }, m.nombre + (m.sirve ? '' : ', no instalada'))));
    s.onchange = () => orden({ accion: 'ia', ia: s.value }).catch((e) => { mensaje(e.message); refrescar(true); }); return s;
  }

  function elegirModelo(f, t) {
    const s = h('select', { disabled: !!t.fase }, D.modelos.map((m) => h('option', { value: m.id, selected: m.id === f.modelo, disabled: !m.sirve }, m.nombre + (m.sirve ? '' : ', no compatible'))));
    s.onchange = () => orden({ accion: 'modelo', modelo: s.value }).catch((e) => { mensaje(e.message); refrescar(true); }); const m = D.modelos.find((x) => x.id === f.modelo); return [s, m?.lento && h('small', {}, 'Está en el disco D: tarda bastante más en cargar.')];
  }

  function lado() {
    const { proyecto: p, trabajo: t, fooocus: f, recursos: r } = D, v = p?.versiones.find((x) => x.id === p.actual);
    return [
      p && h('section', {}, h('h2', {}, 'Versiones'), h('ol', { className: 'es-hist' }, p.versiones.slice().reverse().map((x) => h('li', {}, h('button', { type: 'button', 'aria-current': x.id === p.actual ? 'true' : null, disabled: !!t.fase, onclick: () => orden({ accion: 'version', version: x.id.slice(1) }).catch((e) => mensaje(e.message)) }, img(p.id, x.id, ''),
        h('span', {}, h('b', {}, nombreV(x)), h('small', {}, x.orden || 'Tal como la añadiste'), x.guardada && h('small', { className: 'es-ok' }, 'Guardada en Imágenes'))))))),
      v?.plan && !t.fase && h('section', {}, h('h2', {}, 'Qué hizo'), verPlan(v.plan, [h('dt', {}, 'Motor'), h('dd', {}, v.motor), h('dt', {}, 'Tardó'), h('dd', {}, tiempo(v.segundos)), h('dt', {}, 'Tamaño'), h('dd', {}, `${v.ancho}×${v.alto}`), ...(v.intacto ? [h('dt', {}, 'Lo demás'), h('dd', {}, 'Idéntico al original de partida')] : [])])),
      h('section', {}, h('h2', {}, 'Motor'), h('dl', {}, h('dt', {}, 'Fooocus'), h('dd', {}, f.texto), f.version && [h('dt', {}, 'Versión'), h('dd', {}, f.version)], h('dt', {}, 'Modelo activo'), h('dd', {}, D.modelo_activo || 'Ninguno cargado'), f.ok && [h('dt', {}, 'Recorte'), h('dd', {}, f.mascaras === 'SAM' ? 'SAM, preciso' : 'Básico (GrabCut)')]),
        h('label', { className: 'es-modelo' }, h('span', {}, 'IA que entiende la foto'), elegirIA(t)),
        D.modelos.length > 0 && h('label', { className: 'es-modelo' }, h('span', {}, 'Modelo de Fooocus'), elegirModelo(f, t)),
        medidor('RAM', r.ram_usada, r.ram_total), medidor('Memoria gráfica', r.vram_usada, r.vram_total), consola(t),
        t.cambios.length ? h('details', { open: !!t.fase }, h('summary', {}, 'Cambios de modelo'), h('ul', { className: 'es-cambios' }, t.cambios.map((c) => h('li', {}, c.que, h('small', {}, ` ${tiempo(Math.round(c.segundos))}, ${String(c.ram_libre).replace('.', ',')} GB de RAM libre`))))) : null),
      D.proyectos.length > 1 && h('section', {}, h('h2', {}, 'Otras imágenes'), D.proyectos.filter((x) => x.id !== p.id).slice(0, 8).map((x) => h('button', { type: 'button', className: 'es-otra', disabled: !!t.fase, onclick: () => { U.contra = ''; orden({ accion: 'elegir', id: x.id }).catch((e) => mensaje(e.message)); } }, x.nombre, h('small', {}, x.versiones === 1 ? '1 cambio' : `${x.versiones} cambios`))))];
  }

  function pintar() {
    if (!R || !D) return; const { proyecto: p, trabajo: t } = D, v = p?.versiones.find((x) => x.id === p.actual), foco = R.contains(document.activeElement) && document.activeElement.id === 'es-texto', barraLado = R.querySelector('.es-lado')?.scrollTop || 0;
    const campo = h('textarea', { id: 'es-texto', rows: 2, placeholder: p ? 'Qué cambio en la imagen' : 'Añade una imagen para empezar', disabled: !p || !!t.fase, 'aria-label': 'Instrucciones' }); campo.value = U.texto; campo.oninput = () => { U.texto = campo.value; };
    const enviar = async () => { const x = U.texto.trim(); if (!x) return; const r = await orden({ accion: 'decir', texto: x, intensidad: U.fuerza / 100 }); if (r.ok) { U.texto = ''; U.contra = ''; pintar(); } };
    campo.onkeydown = (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); enviar().catch((x) => mensaje(x.message)); } };
    const aMano = U.modo === 'manual' && v && !t.fase, lienzo = aMano ? h('div', { className: 'es-visor es-lienzo' }, img(p.id, v.id, nombreV(v)), capa(p, v), h('i', { className: 'es-aro', hidden: true })) : v ? visor(p, v) : h('button', { type: 'button', className: 'es-vacio', onclick: elegirArchivo }, h('b', {}, 'Arrastra una imagen aquí'), h('span', {}, 'También puedes pegarla con Ctrl+V o pulsar para elegirla. PNG, JPG, WEBP y otros. El original nunca se modifica.'));
    R.replaceChildren(h('div', { className: 'es-obra' }, h('div', { className: 'es-cab' }, h('h1', {}, 'Image Studio'), p && h('span', { className: 's' }, `${p.nombre}, ${nombreV(v).toLowerCase()}`), h('div', { className: 'bot' }, p && boton('Otra imagen', elegirArchivo), p && boton('Guardar', () => orden({ accion: 'guardar' }), 'p'), p?.versiones.some((x) => x.guardada) && boton('Abrir carpeta', () => orden({ accion: 'abrir' })))), lienzo,
      t.fase ? h('div', {}, progreso(t), verPlan(t.plan)) : h('div', { className: 'es-pide' }, t.ok !== null && t.proyecto === p?.id && t.texto && h('p', { className: t.ok ? 's' : 'es-mal', role: 'status' }, t.texto), !D.fooocus.ok && h('p', { className: 'es-mal' }, D.fooocus.texto), p && !aMano && !D.ia.ok && h('p', { className: 'es-mal' }, 'La IA que mira la imagen no está disponible: ' + D.ia.motivo + '.'),
        p && h('div', { className: 'es-tabs', role: 'tablist' }, [['palabras', 'Con palabras'], ['manual', 'Manual']].map(([k, n]) => h('button', { type: 'button', role: 'tab', 'aria-selected': String(U.modo === k), onclick: () => { U.modo = k; pintar(); } }, n))),
        aMano ? manual(p, v) : h('div', { className: 'es-campo' }, campo, boton('Editar', enviar, 'p')), !aMano && p && h('div', { className: 'es-fuerza' }, regla('Cuánto cambia', U.fuerza, 0, 100, (n) => { U.fuerza = n < 10 ? 0 : n; }, (n) => n < 10 ? 'Automático' : `${n} %`)), !aMano && p && p.versiones.length === 1 && h('div', { className: 'es-ideas' }, EJEMPLOS.map((x) => h('button', { type: 'button', onclick: () => { U.texto = x; pintar(); R.querySelector('#es-texto').focus(); } }, x))))),
      h('aside', { className: 'es-lado' }, lado()));
    if (foco) { const c = R.querySelector('#es-texto'); c.focus(); c.setSelectionRange(c.value.length, c.value.length); } R.querySelector('.es-lado').scrollTop = barraLado;
  }

  let firma = '';
  async function refrescar(ya) {
    const yo = turno, d = await api('estudio'); if (yo !== turno) return; const r = d.recursos, f = JSON.stringify({ ...d, recursos: 0, trabajo: { ...d.trabajo, pct: 0, paso: 0, segundos: 0, consola: 0 } }); D = d;
    const ocupado = M.pinta || document.activeElement?.closest?.('.es-corte,.es-compara,.es-manual,.es-fuerza,.es-modelo') && !d.trabajo.fase && R.querySelector('.es-pide'); if (ya || f !== firma && !ocupado) { firma = f; pintar(); } else vivo(d.trabajo, r);
  }

  const soltar = (P) => {
    P.addEventListener('dragover', (e) => { if (e.dataTransfer.types.includes('Files')) { e.preventDefault(); P.classList.add('es-encima'); } }); P.addEventListener('dragleave', (e) => { if (!P.contains(e.relatedTarget)) P.classList.remove('es-encima'); });
    P.addEventListener('drop', (e) => { if (!e.dataTransfer.files.length) return; e.preventDefault(); P.classList.remove('es-encima'); const f = primera(e.dataTransfer.files); if (f) anadir(f).catch((x) => mensaje(x.message)); else mensaje('Eso no es una imagen.'); });
  };
  addEventListener('paste', (e) => { if (!R?.isConnected) return; const f = primera(e.clipboardData?.files); if (f) { e.preventDefault(); anadir(f).catch((x) => mensaje(x.message)); } });

  window.SECCIONES = { ...window.SECCIONES, estudio: ['Image Studio', async (P) => {
    const mio = ++turno; R = h('div', { className: 'es' }); soltar(R); P.append(R); firma = ''; await refrescar(true);
    (async () => { while (mio === turno) { await new Promise((r) => setTimeout(r, D?.trabajo.fase ? 1200 : 3000)); if (mio !== turno) return; if (!document.hidden) try { await refrescar(); } catch {} } })();
  }, true] };
})();
