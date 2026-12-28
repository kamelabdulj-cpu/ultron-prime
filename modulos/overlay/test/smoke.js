// npm test  -> prueba el flujo completo contra una página simulada (no toca tu WhatsApp).
// En Windows comprueba además que el foco vuelve al "juego".
const { app, BrowserWindow } = require('electron');
const assert = require('assert');
const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');

const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'uo-test-'));
app.setPath('userData', dir);
const html = fs.readFileSync(path.join(__dirname, 'whatsapp-simulado.html'));
const pedidos = [];
let responder = () => ({ ok: true });
const srv = http.createServer((q, r) => {
  if (q.url !== '/bus/evento') return r.end(html);
  let t = ''; q.on('data', (x) => { t += x; }).on('end', () => { const d = JSON.parse(t); if (d.tipo === 'sugerir') pedidos.push(d.datos); r.end(JSON.stringify(d.tipo === 'sugerir' ? responder(d.datos) : { ok: true })); });
});
process.env.ULTRON_BUS = 'http://127.0.0.1:47811'; process.env.ULTRON_MODULO_TOKEN = 'x';
const base = require('../config.default.json');
const PUERTO = 47811;
const cfg = structuredClone(base);
cfg.hotkeys = { escribir: 'F8', verFijo: 'F9', siguientePanel: 'F10' };
cfg.paneles = [
  { ...cfg.paneles[0], url: `http://localhost:${PUERTO}/a` },
  { ...cfg.paneles[0], id: 'otro', nombre: 'Otro', url: `http://localhost:${PUERTO}/b`, precargar: false }
];
fs.writeFileSync(path.join(dir, 'config.json'), JSON.stringify(cfg));

const espera = (ms) => new Promise((r) => setTimeout(r, ms));
async function hasta(f, que, ms = 5000) {
  const t = Date.now();
  while (Date.now() - t < ms) { if (await f()) return; await espera(40); }
  throw new Error(`No se cumplió: ${que}`);
}
const ok = (m) => console.log(`  OK  ${m}`);

srv.listen(PUERTO, () => {
  const uo = require('../src/main.js');
  const js = (c) => uo.estado().ventana.webContents.executeJavaScript(c);
  const tecla = async (keyCode, mods = [], soltar = true) => {
    const wc = uo.estado().ventana.webContents;
    wc.sendInputEvent({ type: 'keyDown', keyCode, modifiers: mods });
    if (keyCode === 'Enter') wc.sendInputEvent({ type: 'char', keyCode: '\r', modifiers: mods });
    if (keyCode.length === 1 && !mods.length) wc.sendInputEvent({ type: 'char', keyCode });
    await espera(60);
    if (soltar) wc.sendInputEvent({ type: 'keyUp', keyCode, modifiers: mods });
  };
  const modo = (m) => hasta(() => uo.estado().modo === m, `modo ${m} (está en ${uo.estado().modo})`);

  app.whenReady().then(async () => {
    const juego = new BrowserWindow({ width: 1280, height: 720, x: 0, y: 0, frame: false, backgroundColor: '#1b3a2b' });
    await juego.loadURL('data:text/html,<title>Juego</title>');
    await espera(1500);
    juego.focus();
    await hasta(() => js('!!document.querySelector("#main")'), 'página cargada');
    const conFoco = async (que) => {
      if (process.platform !== 'win32' && !process.env.UO_FOCO) return;
      await hasta(() => juego.isFocused(), que);
      ok(que);
    };
    await conFoco('el juego empieza con el foco');

    uo.alternarEscribir(); await modo('escribir');
    await hasta(() => js('document.activeElement.id==="caja"'), 'cursor en la caja');
    ok('abre con el cursor listo');
    if (process.env.UO_CAPTURA) { await espera(400); fs.writeFileSync(process.env.UO_CAPTURA, (await uo.estado().ventana.webContents.capturePage()).toPNG()); }
    assert.equal(await js('getComputedStyle(document.querySelector("#side").parentElement).display'), 'none');
    assert.ok(await js('document.querySelector("#main").getBoundingClientRect().width > innerWidth-5'));
    assert.ok(await js('document.documentElement.scrollWidth <= innerWidth'));
    ok('vista compacta: solo el chat, a todo el ancho');

    for (const c of 'gg') await tecla(c);
    await tecla('Enter', [], false); await espera(400);
    assert.equal(uo.estado().modo, 'escribir'); ok('con Enter apretado todavía no suelta el foco');
    uo.estado().ventana.webContents.sendInputEvent({ type: 'keyUp', keyCode: 'Enter' });
    await modo('oculto');
    assert.equal(await js('window.enviados.join()'), 'gg');
    assert.equal(uo.estado().ventana.isVisible(), false); ok('Enter envía una sola vez y se cierra');
    await conFoco('el foco vuelve al juego tras enviar');

    uo.alternarVer(); await modo('ver');
    assert.ok(uo.estado().ventana.isVisible()); ok('modo fijo visible');
    await conFoco('el modo fijo no roba el foco');
    uo.alternarEscribir(); await modo('escribir');
    for (const c of 'ok') await tecla(c);
    await tecla('Enter'); await modo('ver');
    assert.ok(uo.estado().ventana.isVisible()); ok('tras enviar vuelve al modo fijo, sigue a la vista');
    await conFoco('el foco vuelve al juego desde el modo fijo');

    uo.alternarEscribir(); await modo('escribir'); await espera(200);
    await tecla('Enter'); await modo('ver'); ok('Enter vacío cierra, como en el chat de LoL');
    uo.alternarEscribir(); await modo('escribir'); await espera(200);
    await tecla('Escape'); await modo('ver');
    assert.equal(await js('window.escapes'), 0); ok('Esc sale sin cerrar la conversación');

    uo.alternarEscribir(); await modo('escribir'); await espera(200);
    await tecla('b', ['control']);
    await hasta(() => js('getComputedStyle(document.querySelector("#side").parentElement).display!=="none"'), 'lista visible');
    ok('Ctrl+B muestra la lista de chats');
    await tecla('b', ['control']);
    const antes = uo.estado().ventana.getBounds();
    await tecla('Up', ['alt']); await espera(200);
    assert.equal(uo.estado().ventana.getBounds().y, antes.y - 15); ok('Alt+flechas mueve la ventana');

    uo.siguiente(); await hasta(() => uo.estado().actual === 'otro', 'panel 2');
    await hasta(() => js('document.activeElement.id==="caja"'), 'cursor en el panel 2');
    ok('cambia de panel');
    uo.cerrar(); await modo('oculto');
    await conFoco('el foco vuelve al juego al cerrar');

    uo.estado().config.mostrarAlLlegarMensajeSegundos = 1;
    await js('document.title="(2) WhatsApp"'); await modo('ver'); await modo('oculto');
    ok('aviso temporal al llegar un mensaje');
    await uo.estado().ventana.webContents.executeJavaScript('localStorage.setItem("sesion","si")');
    uo.cerrarSinUso(); assert.deepEqual(uo.estado().abiertos, ['whatsapp', 'otro']); ok('un panel recién usado no se cierra');
    uo.ver('otro'); await modo('ver'); uo.cerrarSinUso(0);
    assert.deepEqual(uo.estado().abiertos, ['whatsapp', 'otro']); ok('un panel a la vista no se cierra');
    uo.cerrar(); await modo('oculto'); uo.estado().config.cerrarPanelesTrasMinutos = 0; uo.cerrarSinUso(0);
    assert.equal(uo.estado().abiertos.length, 2); uo.estado().config.cerrarPanelesTrasMinutos = 5; ok('con 0 minutos no cierra nunca');
    uo.cerrarSinUso(0); assert.deepEqual(uo.estado().abiertos, ['whatsapp']);
    assert.equal(uo.estado().actual, 'whatsapp'); ok('cierra el panel oculto y conserva WhatsApp');
    uo.ver('otro'); await modo('ver');
    await hasta(() => js('!!document.querySelector("#main") && localStorage.getItem("sesion")==="si"'), 'panel reabierto con su sesión'); ok('se vuelve a abrir con la sesión guardada');
    uo.cerrar(); await modo('oculto');

    // respuestas sugeridas
    const clic = async (y) => { // desde abajo de la ventana, sobre la barra
      const wc = uo.estado().ventana.webContents, z = wc.getZoomFactor(), r = await js('(()=>{const f=document.querySelector("footer").getBoundingClientRect();return [innerWidth/2,f.top]})()');
      const p = { x: Math.round(r[0] * z), y: Math.round((r[1] - y) * z), button: 'left', clickCount: 1 };
      wc.sendInputEvent({ type: 'mouseDown', ...p }); wc.sendInputEvent({ type: 'mouseUp', ...p }); await espera(250);
    };
    const enviados = () => js('window.enviados.length');
    responder = (d) => (d.auto ? { ok: true, motivo: '' } : { ok: true, sugerencias: ['Ya salgo', 'Dame 5 minutos', 'Hoy no puedo'] });
    uo.alternarEscribir('whatsapp'); await modo('escribir'); pedidos.length = 0; const n0 = await enviados();
    await js('(()=>{const d=document.createElement("div");d.className="b message-in";d.innerHTML=\'<div data-pre-plain-text="[12:05, 27/12/2026] Ana: "><span class="selectable-text">¿Vienes?</span></div>\';document.querySelector(".m").append(d)})()');
    await hasta(() => pedidos.some((p) => p.mensajes.at(-1).texto === '¿Vienes?'), 'lee lo último del chat');
    assert.deepEqual(pedidos.at(-1).mensajes.at(-1), { mio: false, autor: 'Ana', texto: '¿Vienes?' }); assert.equal(pedidos.at(-1).auto, true); ok('lee lo último del chat y quién lo dijo');
    const win = uo.estado().ventana, ancho = await js('innerWidth');
    const boton = async () => { const wc = win.webContents, z = wc.getZoomFactor(), top = await js('document.querySelector("footer").getBoundingClientRect().top'); const p = { x: Math.round((ancho - 40) * z), y: Math.round((top - 28) * z), button: 'left', clickCount: 1 }; wc.sendInputEvent({ type: 'mouseDown', ...p }); wc.sendInputEvent({ type: 'mouseUp', ...p }); };
    await espera(300); await boton(); await hasta(() => pedidos.at(-1).auto === false, 'el botón pide sugerencias'); await espera(400);
    if (process.env.UO_CAPTURA2) fs.writeFileSync(process.env.UO_CAPTURA2, (await win.webContents.capturePage()).toPNG());
    assert.equal(await enviados(), n0); ok('pedir sugerencias no envía nada');
    assert.ok(await js('document.querySelector(".m").getBoundingClientRect().bottom < document.querySelector("footer").getBoundingClientRect().top - 100')); ok('la barra no tapa la conversación');
    await js('document.querySelector("#main header span").textContent="Luis"'); await clic(75); // justo al cambiar de chat
    assert.equal(await enviados(), n0); ok('si el chat cambió, el clic no envía');
    await js('document.querySelector("#main header span").textContent="Ana"'); await espera(1300); await boton(); await espera(500);
    await clic(75); await hasta(async () => (await enviados()) === n0 + 1, 'un clic envía');
    assert.ok(['Ya salgo', 'Dame 5 minutos', 'Hoy no puedo'].includes(await js('window.enviados.at(-1)'))); ok('un clic envía esa respuesta, una sola vez');
    await hasta(() => uo.estado().modo !== 'escribir', 'vuelve al juego tras enviar'); await espera(400); assert.equal(await enviados(), n0 + 1); ok('tras enviar vuelve al juego');
    uo.cerrar(); await modo('oculto');
    await espera(500);
    assert.equal(JSON.parse(fs.readFileSync(path.join(dir, 'config.json'))).ventana.margenY, 27); ok('la posición queda guardada');
    console.log('\nTODO BIEN'); srv.close(); uo.salir();
  }).catch((e) => { console.error('\nFALLÓ:', e); app.exit(1); });
});
