const { app, BrowserWindow, globalShortcut, ipcMain, Menu, Tray, nativeImage, screen, shell, dialog } = require('electron');
const fs = require('fs');
const os = require('os');
const path = require('path');
const almacen = require('./config');
const foco = require('./foco');
const estilos = require('./estilos');
const ultron = require('./ultron');

// Modos: 'oculto' | 'ver' (fija, los clics la atraviesan) | 'escribir' (tiene el teclado)
let config;
let modo = 'oculto';
let modoAnterior = 'oculto';
let actual = null; // id del panel actual
let ventanaPrevia = null; // ventana del juego
let temporizadorAviso = null;
let tray = null;
let saliendo = false;
const ventanas = new Map();
const noLeidos = new Map();
const usados = new Map(); // última vez que cada panel estuvo a la vista

// El preload corre aislado y no puede cargar otros archivos: se le une sugerencias.js en uno solo.
let preload = null;
function rutaPreload() {
  if (preload) return preload;
  const lee = (f) => fs.readFileSync(path.join(__dirname, f), 'utf8');
  preload = path.join(app.getPath('userData'), 'preload.gen.js');
  fs.mkdirSync(path.dirname(preload), { recursive: true });
  fs.writeFileSync(preload, lee('preload.js').replace('/* SUGERENCIAS */', () => `const crearSugerencias = (() => { const module = {};\n${lee('sugerencias.js')}\nreturn module.exports; })();`));
  return preload;
}

const panel = (id) => config.paneles.find((p) => p.id === id);
const ventana = () => ventanas.get(actual);

// ---------- Ventanas ----------
function crear(p) {
  if (ventanas.has(p.id)) return ventanas.get(p.id);
  const opciones = { cajaDeTexto: p.cajaDeTexto || [], enterVacioCierra: config.enterVacioCierra, mensajes: p.mensajes || almacen.PREDETERMINADA.paneles.find((x) => x.id === p.id)?.mensajes };
  const win = new BrowserWindow({
    ...limites(),
    show: false,
    frame: false,
    thickFrame: false,
    resizable: false,
    minimizable: false,
    maximizable: false,
    fullscreenable: false,
    skipTaskbar: true,
    alwaysOnTop: true,
    backgroundColor: '#111b21',
    title: `Ultron Overlay - ${p.nombre}`,
    ...(process.platform === 'win32' ? { type: 'toolbar' } : {}),
    webPreferences: {
      preload: rutaPreload(),
      partition: `persist:${p.id}`,
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      spellcheck: false,
      additionalArguments: [`--uo=${encodeURIComponent(JSON.stringify(opciones))}`]
    }
  });
  ventanas.set(p.id, win);
  usados.set(p.id, Date.now());
  win.on('hide', () => usados.set(p.id, Date.now()));
  win.setAlwaysOnTop(true, 'screen-saver');
  if (config.ventana.opacidad < 1) win.setOpacity(Math.max(0.3, config.ventana.opacidad));

  const wc = win.webContents;
  const permitidos = new Set(['clipboard-sanitized-write']);
  if (config.notificacionesWindows) permitidos.add('notifications');
  if (config.permitirMicrofono) permitidos.add('media');
  wc.session.setPermissionRequestHandler((_w, permiso, cb) => cb(permitidos.has(permiso)));
  wc.session.setPermissionCheckHandler((_w, permiso) => permitidos.has(permiso));

  const externo = (url) => { if (/^https?:/.test(url)) shell.openExternal(url); };
  wc.setWindowOpenHandler(({ url }) => { externo(url); return { action: 'deny' }; });
  wc.on('will-navigate', (e, url) => {
    if (new URL(url).hostname !== new URL(p.url).hostname) { e.preventDefault(); externo(url); }
  });
  wc.on('dom-ready', () => {
    wc.setZoomFactor(p.zoom || 1);
    wc.insertCSS(estilos.BASE + (p.compacto ? estilos.COMPACTO : '') + (p.css || ''));
    if (p.id === actual) wc.send('uo:modo', modo);
  });
  wc.on('did-fail-load', (_e, codigo, _d, _u, principal) => {
    if (principal && codigo !== -3) setTimeout(() => !win.isDestroyed() && wc.loadURL(p.url), 10000);
  });
  wc.on('render-process-gone', () => setTimeout(() => !win.isDestroyed() && wc.reload(), 2000));
  wc.on('before-input-event', (e, t) => atajosInternos(e, t, p, wc));

  win.on('page-title-updated', (e, titulo) => { e.preventDefault(); contar(p, titulo); });
  win.on('blur', () => {
    if (modo === 'escribir' && p.id === actual && config.clicFueraCierra) salirDeEscribir(false);
  });
  win.on('close', (e) => {
    if (!saliendo) { e.preventDefault(); if (p.id === actual) cerrar(); }
  });

  wc.loadURL(p.url).catch(() => {});
  return win;
}

function limites() {
  const v = config.ventana;
  const a = screen.getDisplayNearestPoint(screen.getCursorScreenPoint()).bounds;
  const width = Math.min(Math.round(v.ancho), a.width);
  const height = Math.min(Math.round(v.alto), a.height);
  const izq = v.esquina.endsWith('izquierda');
  const arriba = v.esquina.startsWith('arriba');
  const x = izq ? a.x + v.margenX : a.x + a.width - width - v.margenX;
  const y = arriba ? a.y + v.margenY : a.y + a.height - height - v.margenY;
  return {
    x: Math.round(Math.max(a.x, Math.min(x, a.x + a.width - width))),
    y: Math.round(Math.max(a.y, Math.min(y, a.y + a.height - height))),
    width, height
  };
}

// ---------- Modos ----------
function aplicar(nuevo) {
  modo = nuevo;
  clearTimeout(temporizadorAviso);
  ventana()?.webContents.send('uo:modo', modo);
  prioridad(modo === 'escribir');
  actualizarTray();
}

function escribir(id = actual) {
  const win = crear(panel(id));
  if (modo !== 'escribir') {
    modoAnterior = modo;
    ventanaPrevia = foco.actual();
  }
  const vieja = id !== actual ? ventana() : null;
  actual = id;
  aplicar('escribir');
  win.setBounds(limites());
  win.setIgnoreMouseEvents(false);
  win.show();
  win.focus();
  win.webContents.focus();
  vieja?.hide();
}

function ver(id = actual) {
  if (modo === 'escribir') {
    if (id !== actual) escribir(id);
    modoAnterior = 'ver';
    return salirDeEscribir(true);
  }
  const win = crear(panel(id));
  const vieja = id !== actual ? ventana() : null;
  actual = id;
  aplicar('ver');
  win.setBounds(limites());
  win.setIgnoreMouseEvents(true);
  win.showInactive(); // No roba el foco del juego.
  vieja?.hide();
}

// devolverFoco=false cuando el usuario ya hizo clic en el juego.
function salirDeEscribir(devolverFoco) {
  const win = ventana();
  const destino = modoAnterior;
  aplicar(destino);
  win.setIgnoreMouseEvents(true);
  const devuelto = devolverFoco && foco.devolver(ventanaPrevia);
  if (destino === 'oculto') {
    win.hide();
  } else {
    if (devolverFoco && !devuelto) { win.hide(); win.showInactive(); }
    setTimeout(() => { if (modo === 'ver' && !win.isDestroyed()) win.moveTop(); }, 150);
  }
}

function cerrar() {
  if (modo === 'escribir') {
    modoAnterior = 'oculto';
    return salirDeEscribir(true);
  }
  aplicar('oculto');
  ventana()?.hide();
}

const alternarEscribir = (id = actual) => (modo === 'escribir' && id === actual ? salirDeEscribir(true) : escribir(id));
const alternarVer = (id = actual) => (modo === 'ver' && id === actual ? cerrar() : ver(id));
function siguiente() {
  const i = config.paneles.findIndex((p) => p.id === actual);
  const id = config.paneles[(i + 1) % config.paneles.length].id;
  modo === 'escribir' ? escribir(id) : ver(id);
}

// ---------- Teclas ----------
function registrarHotkeys() {
  globalShortcut.unregisterAll();
  const fallos = [];
  const registrar = (tecla, accion) => {
    if (!tecla) return;
    let ultima = 0; // Ignora la repetición de Windows si dejas la tecla apretada.
    const f = () => { const t = Date.now(); const ok = t - ultima > 350; ultima = t; if (ok) accion(); };
    let ok = false;
    try { ok = globalShortcut.register(tecla, f); } catch { /* nombre de tecla no válido */ }
    if (!ok) fallos.push(tecla);
  };
  registrar(config.hotkeys.escribir, () => alternarEscribir());
  registrar(config.hotkeys.verFijo, () => alternarVer());
  registrar(config.hotkeys.siguientePanel, siguiente);
  for (const p of config.paneles) registrar(p.hotkey, () => alternarEscribir(p.id));
  return fallos;
}

function atajosInternos(e, t, p, wc) {
  if (t.type !== 'keyDown') return;
  const v = config.ventana;
  if (t.alt && !t.control) {
    const dx = v.esquina.endsWith('izquierda') ? 1 : -1;
    const dy = v.esquina.startsWith('arriba') ? 1 : -1;
    const mover = {
      ArrowRight: () => { v.margenX += 15 * dx; }, ArrowLeft: () => { v.margenX -= 15 * dx; },
      ArrowDown: () => { v.margenY += 15 * dy; }, ArrowUp: () => { v.margenY -= 15 * dy; },
      PageUp: () => { v.alto += 20; }, PageDown: () => { v.alto -= 20; },
      Home: () => { v.ancho += 20; }, End: () => { v.ancho -= 20; }
    }[t.key];
    if (!mover) return;
    e.preventDefault();
    mover();
    v.margenX = Math.max(0, v.margenX);
    v.margenY = Math.max(0, v.margenY);
    v.ancho = Math.max(260, v.ancho);
    v.alto = Math.max(200, v.alto);
    recolocar();
  } else if (t.control && !t.alt) {
    if (t.key.toLowerCase() === 'b' && p.compacto) {
      e.preventDefault();
      wc.send('uo:lista');
    } else if (['+', '=', '-'].includes(t.key)) {
      e.preventDefault();
      p.zoom = Math.min(1.5, Math.max(0.5, Math.round(((p.zoom || 1) + (t.key === '-' ? -0.05 : 0.05)) * 100) / 100));
      wc.setZoomFactor(p.zoom);
      guardar();
    }
  }
}

let guardarPendiente = null;
function guardar() {
  clearTimeout(guardarPendiente);
  guardarPendiente = setTimeout(() => almacen.guardar(config), 400);
}
function recolocar() {
  ventana()?.setBounds(limites());
  guardar();
}

// ---------- Mensajes desde los paneles ----------
const esActual = (e) => modo === 'escribir' && e.sender === ventana()?.webContents;
ipcMain.on('uo:cerrar', (e) => { if (esActual(e)) salirDeEscribir(true); });
ipcMain.on('uo:enviado', (e) => {
  if (!esActual(e) || config.alEnviar === 'quedarse') return;
  if (config.alEnviar === 'ver') modoAnterior = 'ver';
  if (config.alEnviar === 'ocultar') modoAnterior = 'oculto';
  salirDeEscribir(true);
});

// El texto del chat sale de aquí solo hacia ULTRON, que lo usa una vez y no lo guarda.
ipcMain.handle('uo:sugerir', (e, d) => (esActual(e) ? ultron.sugerir(actual, d) : { motivo: '' }));

function contar(p, titulo) {
  const n = Number(/^\((\d+)\)/.exec(titulo)?.[1] || 0);
  const antes = noLeidos.get(p.id) || 0;
  noLeidos.set(p.id, n);
  actualizarTray();
  const s = config.mostrarAlLlegarMensajeSegundos;
  if (s > 0 && n > antes && modo === 'oculto') {
    ver(p.id);
    temporizadorAviso = setTimeout(() => { if (modo === 'ver') cerrar(); }, s * 1000);
  }
}

// ---------- Rendimiento ----------
// Mientras juegas, los procesos de esta app ceden la CPU al juego.
function prioridad(normal) {
  const nivel = normal ? os.constants.priority.PRIORITY_NORMAL : os.constants.priority.PRIORITY_BELOW_NORMAL;
  if (process.platform !== 'win32') return;
  for (const { pid } of app.getAppMetrics()) {
    try { os.setPriority(pid, nivel); } catch { /* el proceso ya terminó */ }
  }
}

// Cada panel es una página entera en memoria. Los que no se precargan se cierran si llevan un rato ocultos.
// Al volver a abrirlos cargan de nuevo, con la sesión iniciada.
function cerrarSinUso(minutos = config.cerrarPanelesTrasMinutos) {
  // 0 = nunca. Con micrófono podría haber una llamada en silencio, y no hay forma segura de saberlo.
  if (!(config.cerrarPanelesTrasMinutos > 0) || config.permitirMicrofono) return;
  for (const [id, win] of [...ventanas]) {
    if (panel(id)?.precargar) continue;
    if (win.isVisible() || win.webContents.isCurrentlyAudible()) usados.set(id, Date.now());
    else if (Date.now() - usados.get(id) >= minutos * 60000) cerrarPanel(id, win);
  }
}
function cerrarPanel(id, win) {
  const s = win.webContents.session;
  s.flushStorageData(); // la sesión iniciada queda guardada en disco
  s.cookies.flushStore().catch(() => {});
  ventanas.delete(id);
  usados.delete(id);
  noLeidos.delete(id); // cerrado no puede contar: mejor sin dato que con uno viejo
  win.destroy();
  if (id === actual) actual = (config.paneles.find((p) => ventanas.has(p.id)) || panel(id)).id; // F8 abre uno ya cargado
  actualizarTray();
}

// ---------- Bandeja ----------
function icono() {
  const n = 32;
  const b = Buffer.alloc(n * n * 4);
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    const d = Math.hypot(x - 15.5, y - 15.5);
    const [r, g, az] = d < 5 ? [255, 255, 255] : [255, 59, 59];
    const a = Math.max(0, Math.min(1, 15.5 - d));
    b.set([az * a, g * a, r * a, 255 * a], (y * n + x) * 4);
  }
  return nativeImage.createFromBitmap(b, { width: n, height: n });
}

function actualizarTray() {
  ultron.informar(modo, actual, noLeidos);
  if (!tray) return;
  const total = [...noLeidos.values()].reduce((a, b) => a + b, 0);
  tray.setToolTip(`Ultron Overlay${total ? ` - ${total} sin leer` : ''}`);
  const v = config.ventana;
  const esquinas = ['arriba-izquierda', 'arriba-derecha', 'abajo-izquierda', 'abajo-derecha'];
  // Dentro de ULTRON PRIME el ejecutable es compartido y necesita --overlay.
  const inicio = process.argv.includes('--overlay') ? { path: process.execPath, args: ['--overlay'] } : app.isPackaged ? {} : { path: process.execPath, args: [app.getAppPath()] };
  tray.setContextMenu(Menu.buildFromTemplate([
    ...config.paneles.map((p) => ({
      label: `${p.nombre}${noLeidos.get(p.id) ? ` (${noLeidos.get(p.id)})` : ''}`,
      type: 'radio', checked: p.id === actual, click: () => escribir(p.id)
    })),
    { type: 'separator' },
    {
      label: 'Posición',
      submenu: esquinas.map((c) => ({
        label: c, type: 'radio', checked: v.esquina === c,
        click: () => { Object.assign(v, { esquina: c, margenX: 12, margenY: 12 }); recolocar(); }
      }))
    },
    {
      label: 'Mostrar 6 s al llegar un mensaje', type: 'checkbox',
      checked: config.mostrarAlLlegarMensajeSegundos > 0,
      click: (m) => { config.mostrarAlLlegarMensajeSegundos = m.checked ? 6 : 0; guardar(); }
    },
    {
      label: 'Iniciar con Windows', type: 'checkbox', enabled: process.platform === 'win32',
      checked: process.platform === 'win32' && app.getLoginItemSettings(inicio).openAtLogin,
      click: (m) => app.setLoginItemSettings({ ...inicio, openAtLogin: m.checked })
    },
    { type: 'separator' },
    { label: 'Abrir configuración', click: () => shell.openPath(almacen.ruta()) },
    { label: 'Reiniciar (aplicar cambios)', click: () => { app.relaunch(); salir(); } },
    { label: 'Salir', click: salir }
  ]));
}
function salir() { saliendo = true; app.quit(); }

// ---------- Órdenes desde otros programas (Ultron) ----------
// Ej.: "Ultron Overlay.exe" --ver whatsapp | --escribir discord | --ocultar | --siguiente | --salir
function ordenar(argv) {
  const con = (n) => argv.includes(n);
  // Chromium reordena los argumentos que recibe una app ya abierta, así que el nombre puede no ir justo detrás.
  const id = () => argv.find((x) => panel(x)) || actual;
  if (con('--ver')) ver(id('--ver'));
  else if (con('--escribir')) escribir(id('--escribir'));
  else if (con('--ocultar')) cerrar();
  else if (con('--siguiente')) siguiente();
  else if (con('--salir')) salir();
  else return false;
  return true;
}

// ---------- Arranque ----------
const lectura = almacen.leer();
config = lectura.config;
if (!config.usarGPU) app.disableHardwareAcceleration();
// WhatsApp Web rechaza navegadores que no reconoce; el motor es Chromium y así se identifica.
app.userAgentFallback = app.userAgentFallback.replace(/ (Electron|ultron-overlay|Ultron ?Overlay)\/\S+/gi, '');

if (!app.requestSingleInstanceLock()) {
  app.quit(); // La instancia ya abierta recibe la orden por 'second-instance'.
} else {
  app.on('second-instance', (_e, argv) => { if (!ordenar(argv)) escribir(); });
  app.on('window-all-closed', () => {});
  app.on('before-quit', () => { saliendo = true; });
  app.on('will-quit', () => globalShortcut.unregisterAll());
  app.whenReady().then(() => {
    Menu.setApplicationMenu(null);
    actual = config.paneles[0].id;
    tray = new Tray(icono());
    tray.on('click', () => alternarEscribir());
    actualizarTray();
    for (const p of config.paneles) if (p.precargar) crear(p);
    setTimeout(() => prioridad(modo === 'escribir'), 8000);
    setInterval(() => cerrarSinUso(), 30000);
    ultron.alEmpezarPartida(() => cerrarSinUso(0));
    const fallos = registrarHotkeys();
    const avisos = [];
    if (lectura.error) avisos.push(`config.json tiene un error y se usan los valores de fábrica:\n${lectura.error}`);
    if (fallos.length) avisos.push(`Otro programa ya usa estas teclas: ${fallos.join(', ')}.\nCámbialas en config.json (menú de la bandeja).`);
    if (avisos.length) dialog.showMessageBox({ type: 'warning', title: 'Ultron Overlay', message: avisos.join('\n\n') });
    ordenar(process.argv);
  });
}

module.exports = {
  escribir, ver, cerrar, alternarEscribir, alternarVer, siguiente, salir, cerrarSinUso,
  estado: () => ({ modo, actual, ventana: ventana(), config, abiertos: [...ventanas.keys()] })
};
