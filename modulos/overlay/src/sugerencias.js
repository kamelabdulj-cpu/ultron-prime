// Barra de respuestas sugeridas. Lee solo el chat abierto, y solo con la ventana lista para escribir.
// Nada se envía sin un clic real del usuario sobre una sugerencia, y nunca en un chat distinto del que se leyó.
module.exports = ({ ipcRenderer, opciones, caja, vacia, alEnviar }) => {
  const sel = opciones.mensajes;
  if (!sel) return { modo() {} };
  let raiz, lista, estado, boton, lectura = null, turno = 0, visible = false, enviando = false;

  const limpio = (t) => (t || '').replace(/[\u200B\u200E\u200F\uFEFF]/g, '').replace(/\s+/g, ' ').trim();
  function leer() {
    const filas = [...document.querySelectorAll(sel.fila)].slice(-12);
    const mensajes = filas.map((f) => {
      const autor = /\]\s*(.+?):\s*$/.exec(f.querySelector('[data-pre-plain-text]')?.getAttribute('data-pre-plain-text') || '')?.[1];
      return { mio: f.matches(sel.mio), autor: limpio(autor).slice(0, 40), texto: limpio(f.querySelector(sel.texto)?.innerText).slice(0, 400) };
    }).filter((m) => m.texto);
    return { chat: limpio(document.querySelector(sel.chat)?.innerText).slice(0, 80), mensajes };
  }
  const huella = (l) => JSON.stringify([l.chat, l.mensajes.at(-1)]);

  function crear() {
    const anfitrion = document.createElement('div');
    raiz = anfitrion.attachShadow({ mode: 'closed' }); // la página no puede tocar los botones
    raiz.innerHTML = `<style>
      :host{position:fixed;left:8px;right:8px;z-index:2147483646;font:13px/1.35 "Segoe UI",sans-serif;display:none}
      .c{background:#161011;border:1px solid #4a2326;border-radius:6px;padding:7px;color:#f3e9e9}
      .b{display:flex;gap:8px;align-items:center;color:#c9b3b3}.b span{flex:1}
      button{font:inherit;color:#fff;background:#2b1a1c;border:0;border-radius:4px;padding:7px 9px;cursor:pointer;text-align:left}
      button:hover,button:focus-visible{background:#ff3b3b;outline:0}button:disabled{opacity:.5;cursor:default}
      .l{display:flex;flex-direction:column;gap:5px}.l:not(:empty){margin-bottom:7px}</style>
      <div class="c"><div class="l"></div><div class="b"><span role="status"></span><button type="button"></button></div></div>`;
    [lista, estado, boton] = [raiz.querySelector('.l'), raiz.querySelector('span'), raiz.querySelector('.b button')];
    // sin esto, el clic quitaría el cursor de la caja de texto
    raiz.addEventListener('mousedown', (e) => e.preventDefault());
    boton.addEventListener('click', (e) => { if (e.isTrusted) pedir(false); });
    document.documentElement.append(anfitrion);
    raiz.anfitrion = anfitrion;
  }

  function pintar(texto, sugerencias = [], etiqueta = 'Sugerir respuestas', ocupado = false) {
    if (!raiz) crear();
    estado.textContent = texto;
    boton.textContent = etiqueta;
    boton.disabled = ocupado;
    lista.replaceChildren(...sugerencias.map((t) => {
      const b = document.createElement('button');
      b.type = 'button'; b.textContent = t; b.title = 'Enviar esta respuesta';
      b.addEventListener('click', (e) => { if (e.isTrusted) enviar(t); });
      return b;
    }));
    colocar();
  }

  function colocar() {
    if (!raiz) return;
    const pie = caja()?.closest('footer') || caja();
    const r = pie?.getBoundingClientRect();
    raiz.anfitrion.style.display = visible && r?.height ? 'block' : 'none';
    if (r) raiz.anfitrion.style.bottom = `${Math.max(4, innerHeight - r.top + 6)}px`;
    // la conversación se encoge para que la barra no tape los últimos mensajes
    if (pie?.tagName === 'FOOTER') {
      const alto = raiz.anfitrion.offsetHeight, m = visible && alto ? `${alto + 12}px` : '';
      if (pie.style.marginTop !== m) pie.style.marginTop = m;
    }
  }

  async function pedir(auto) {
    const l = leer(), mio = ++turno;
    lectura = l;
    if (!l.mensajes.length) return pintar(auto ? '' : 'No encuentro mensajes de texto en este chat.');
    if (auto && l.mensajes.at(-1).mio) return pintar('');
    pintar('Pensando respuestas…', [], 'Sugerir respuestas', true);
    const r = await ipcRenderer.invoke('uo:sugerir', { mensajes: l.mensajes, auto }).catch(() => ({ motivo: 'ULTRON no responde.' }));
    if (mio !== turno) return;
    if (r.sugerencias?.length) pintar('Un clic la envía.', r.sugerencias, 'Otras');
    else pintar(r.motivo || '');
  }

  async function enviar(texto) {
    if (enviando) return;
    if (!lectura || huella(leer()) !== huella(lectura)) return pintar('El chat cambió, así que no la envié.');
    const e = caja();
    if (!e || !vacia(e)) return pintar('Tienes algo escrito. Bórralo o envíalo antes.', [...lista.children].map((b) => b.textContent), 'Otras');
    enviando = true;
    turno++;
    try {
      e.focus();
      document.execCommand('insertText', false, texto);
      await new Promise((r) => setTimeout(r, 120)); // la página cambia el micrófono por el botón de enviar
      const puesto = limpio(e.value ?? e.innerText);
      if (puesto !== limpio(texto)) return pintar(puesto ? 'No quedó bien escrita. Revísala antes de enviarla.' : 'No pude escribirla.');
      if (huella(leer()) !== huella(lectura)) return pintar('El chat cambió, así que no la envié. Quedó escrita.');
      const b = [...document.querySelectorAll(sel.enviar)].find((x) => x.getClientRects().length);
      if (!b) return pintar('Quedó escrita. Pulsa Enter para enviarla.');
      (b.closest('button') || b).click();
      for (let i = 0; i < 60; i++) {
        if (!e.isConnected || vacia(e)) { pintar('Enviada.'); lectura = null; return alEnviar(); }
        await new Promise((r) => setTimeout(r, 50));
      }
      pintar('Quedó escrita. Pulsa Enter para enviarla.');
    } finally { enviando = false; }
  }

  // Al cambiar de chat o llegar un mensaje, lo sugerido ya no vale.
  setInterval(() => {
    if (!visible || enviando) return;
    colocar();
    if (lectura && huella(leer()) !== huella(lectura)) pedir(true);
  }, 1000);
  addEventListener('resize', colocar);

  return {
    modo(m) {
      visible = m === 'escribir';
      if (visible) setTimeout(() => visible && pedir(true), 250);
      else { turno++; colocar(); }
    }
  };
};
