// Corre aislado dentro de cada panel. Detecta Enter / Esc y enfoca la caja de texto.
// Solo escribe y envía si el usuario hace clic en una respuesta sugerida (ver sugerencias.js).
const { ipcRenderer } = require('electron');
/* SUGERENCIAS */

const arg = process.argv.find((a) => a.startsWith('--uo='));
const opciones = JSON.parse(decodeURIComponent(arg.slice(5)));
const raiz = () => document.documentElement;

function cajas() {
  return opciones.cajaDeTexto.flatMap((s) => [...document.querySelectorAll(s)]);
}
const caja = () => cajas().find((e) => e.getClientRects().length) || null;
const vacia = (e) => !(e.value ?? e.innerText ?? '').replace(/[\uFEFF\u200B\s]/g, '') && !e.querySelector?.('img');

function enfocar() {
  const e = caja();
  if (!e) return;
  e.focus();
  if (e.isContentEditable) {
    const s = getSelection();
    s.selectAllChildren(e);
    s.collapseToEnd();
  }
}

const sugerencias = crearSugerencias({ ipcRenderer, opciones, caja, vacia, alEnviar: () => ipcRenderer.send('uo:enviado') });

ipcRenderer.on('uo:modo', (_e, modo) => {
  sugerencias.modo(modo);
  raiz().setAttribute('data-uo-modo', modo);
  if (modo === 'escribir') {
    enfocar();
    setTimeout(() => { if (!caja()?.contains(document.activeElement)) enfocar(); }, 120);
  } else {
    raiz().removeAttribute('data-uo-lista');
  }
});
ipcRenderer.on('uo:lista', () => {
  raiz().toggleAttribute('data-uo-lista');
  if (!raiz().hasAttribute('data-uo-lista')) enfocar();
});

// El foco vuelve al juego solo cuando la tecla ya se soltó. Si no, el juego
// recibiría la repetición de Enter o Esc y abriría su propio chat o menú.
const alSoltar = {};
addEventListener('keyup', (e) => {
  const f = alSoltar[e.key];
  delete alSoltar[e.key];
  f?.();
}, true);

function esperarEnvio(e) {
  const inicio = Date.now();
  let suelta = false;
  alSoltar.Enter = () => { suelta = true; };
  const t = setInterval(() => {
    if (suelta && (!e.isConnected || vacia(e))) {
      clearInterval(t);
      ipcRenderer.send('uo:enviado');
    } else if (Date.now() - inicio > 3000) {
      clearInterval(t); // No se envió (p. ej. Enter eligió un emoji): la ventana sigue abierta.
    }
  }, 30);
}

addEventListener('keydown', (ev) => {
  if (ev.isComposing) return;
  if (ev.key === 'Escape') {
    ev.preventDefault();
    ev.stopImmediatePropagation(); // En WhatsApp, Esc cerraría la conversación.
    alSoltar.Escape = () => ipcRenderer.send('uo:cerrar');
    return;
  }
  if (ev.key !== 'Enter' || ev.shiftKey || ev.ctrlKey || ev.altKey || ev.repeat) return;
  const e = caja();
  if (!e || !e.contains(document.activeElement)) return;
  if (vacia(e)) {
    if (!opciones.enterVacioCierra) return;
    ev.preventDefault();
    ev.stopImmediatePropagation();
    alSoltar.Enter = () => ipcRenderer.send('uo:cerrar');
  } else {
    esperarEnvio(e);
  }
}, true);
