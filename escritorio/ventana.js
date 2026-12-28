const { app, BrowserWindow, Tray, Menu, Notification, ipcMain, globalShortcut, nativeImage, session, screen, shell } = require('electron');
const { spawn } = require('child_process');
const fs = require('fs');
const path = require('path');
const musica = require('./musica'), red = require('./red');

const RAIZ = process.resourcesPath, W = process.platform === 'win32';
const NUCLEO = process.env.ULTRON_NUCLEO || path.join(RAIZ, 'nucleo');
const PYTHON = process.env.ULTRON_PYTHON || path.join(RAIZ, 'python', 'python.exe');
const DATOS = process.env.TRON_DATOS || path.join(process.env.LOCALAPPDATA || app.getPath('userData'), 'ULTRON', 'datos');
const PUERTO = Number(process.env.TRON_PORT || 8717), URL_NUCLEO = `http://127.0.0.1:${PUERTO}`;
const ICONO = path.join(__dirname, W ? 'icono.ico' : 'icono.png');
let principal = null, flotante = null, tray = null, saliendo = false, escuchando = false, detenido = false, estado = null;
let ultimoAviso = null, fallos = 0, arranques = [], arrancando = 0;

// ---------- preferencias de ventana ----------
const PREF = path.join(app.getPath('userData'), 'ventana.json');
let pref = {}; try { pref = JSON.parse(fs.readFileSync(PREF, 'utf8')); } catch { /* primera vez */ }
const guardarPref = () => { try { fs.writeFileSync(PREF, JSON.stringify(pref)); } catch { /* no es crítico */ } };

// ---------- núcleo ----------
const credencial = () => { try { return JSON.parse(fs.readFileSync(path.join(DATOS, 'nucleo.json'), 'utf8')); } catch { return null; } };
async function salud() {
  try { const r = await fetch(`${URL_NUCLEO}/salud`, { signal: AbortSignal.timeout(2500) }); return (await r.json()).programa === 'ultron'; } catch { return false; }
}
async function api(ruta, datos) {
  const c = credencial(); if (!c) throw Error('sin credencial');
  const r = await fetch(`${URL_NUCLEO}/api/${ruta}`, { method: datos ? 'POST' : 'GET', headers: { 'X-Tron': c.token, 'Content-Type': 'application/json' }, body: datos && JSON.stringify(datos), signal: AbortSignal.timeout(6000) });
  if (!r.ok) throw Error(`error ${r.status}`); return r.json();
}
function arrancarNucleo() {
  arrancando = Date.now(); arranques = [...arranques.filter((t) => t > Date.now() - 600000), Date.now()];
  fs.mkdirSync(DATOS, { recursive: true });
  const log = fs.openSync(path.join(DATOS, 'nucleo.log'), 'w');
  const p = spawn(PYTHON, ['tron.py', '--sin-ventana'], {
    cwd: NUCLEO, detached: true, windowsHide: true, stdio: ['ignore', log, log],
    env: { ...process.env, TRON_DATOS: DATOS, PYTHONIOENCODING: 'utf-8', PYTHONDONTWRITEBYTECODE: '1', ULTRON_EXE: process.execPath,
      ULTRON_EXE_ARGS: JSON.stringify(app.isPackaged ? [] : [...(W ? [] : ['--no-sandbox']), app.getAppPath()]),
      ...(W && { ULTRON_WHISPER: path.join(RAIZ, 'whisper', 'whisper-cli.exe'), SSL_CERT_FILE: path.join(RAIZ, 'python', 'cacert.pem') }) }
  });
  p.on('error', () => {}); p.unref(); fs.closeSync(log);
}
async function vigilar() {
  if (saliendo) return;
  if (await salud()) {
    fallos = 0; arrancando = 0;
    if (principal && !principal.webContents.getURL().startsWith(URL_NUCLEO)) principal.loadURL(URL_NUCLEO).catch(() => {});
    try { estado = await api('state'); avisar(estado); enlazar(estado); } catch { estado = null; }
  } else {
    estado = null; fallos++;
    if (!detenido && !(arrancando && Date.now() - arrancando < 20000) && fallos >= 2) {
      if (arranques.filter((t) => t > Date.now() - 600000).length < 4) arrancarNucleo();
      else { detenido = true; mostrarError(); }
    }
  }
  menu();
}
/** Lo que solo puede hacer la ventana por encargo del núcleo: la música y dejar entrar al celular. */
async function enlazar(s) {
  try {
    const m = s.movil || {}, r = red.ajustar(!!m.activo, m.puerto); await api('ventana', { musica: await musica.estado(), red: r });
    musica.atender(s.musica?.orden, (d) => api('ventana', { musica: d })).catch(() => {});
  } catch { /* se repite en la próxima vuelta */ }
}
function mostrarError() {
  let log = ''; try { log = fs.readFileSync(path.join(DATOS, 'nucleo.log'), 'utf8').slice(-1500); } catch { /* sin registro */ }
  principal?.loadFile(path.join(__dirname, 'espera.html'), { query: { error: log || 'El núcleo no llegó a arrancar.' } });
}
function reiniciarNucleo() {
  detenido = false; arranques = []; arrancando = 0;
  api('apagar', {}).catch(() => {}).finally(() => setTimeout(arrancarNucleo, 900));
}

// ---------- avisos de Windows ----------
function avisar(s) {
  const lista = s.avisos || [], max = lista[0]?.id || 0;
  if (ultimoAviso !== null) for (const a of lista.filter((x) => x.id > ultimoAviso && x.mostrar).slice(0, 3).reverse()) {
    const enUso = principal?.isVisible() && principal.isFocused();
    if (!enUso && Notification.isSupported()) { const n = new Notification({ title: a.titulo, body: a.texto, silent: s.jugando && a.prioridad !== 'urgente', icon: ICONO }); n.on('click', abrir); n.show(); }
  }
  ultimoAviso = max;
}

// ---------- ventanas ----------
const WEB = { preload: path.join(__dirname, 'puente.js'), contextIsolation: true, sandbox: true, nodeIntegration: false, spellcheck: false, backgroundThrottling: false };
function proteger(w) {
  w.webContents.setWindowOpenHandler(({ url }) => { if (/^https:/.test(url)) shell.openExternal(url); return { action: 'deny' }; });
  w.webContents.on('will-navigate', (e, url) => { if (!url.startsWith(URL_NUCLEO + '/')) e.preventDefault(); });
  w.webContents.on('render-process-gone', () => setTimeout(() => !w.isDestroyed() && w.reload(), 1000));
}
const visible = (b) => b && screen.getAllDisplays().some((d) => b.x < d.workArea.x + d.workArea.width - 80 && b.x + b.width > d.workArea.x + 80 && b.y >= d.workArea.y - 10 && b.y < d.workArea.y + d.workArea.height - 60) ? b : {};
function abrir() {
  if (principal) { if (principal.isMinimized()) principal.restore(); principal.show(); principal.focus(); return; }
  principal = new BrowserWindow({ width: 1320, height: 820, ...visible(pref.limites), minWidth: 480, minHeight: 540, frame: false, show: false, backgroundColor: '#040303', title: 'ULTRON PRIME', icon: ICONO, webPreferences: WEB });
  proteger(principal);
  if (pref.maximizada) principal.maximize();
  principal.once('ready-to-show', () => principal?.show());
  principal.webContents.on('did-start-loading', () => musica.ocultar());
  principal.on('close', (e) => {
    musica.ocultar(); // la vista no es de la ventana: sigue sonando
    pref.maximizada = principal.isMaximized(); pref.limites = principal.getNormalBounds(); guardarPref();
    if (saliendo) return;
    if (escuchando) { e.preventDefault(); principal.hide(); } // sigue oyendo desde la bandeja; si no, se libera la memoria
    if (!pref.explicado && Notification.isSupported()) { pref.explicado = true; guardarPref(); new Notification({ title: 'ULTRON sigue en marcha', body: 'Está en la bandeja, junto al reloj. Desde ahí puedes apagarlo.', icon: ICONO }).show(); }
  });
  principal.on('closed', () => { principal = null; });
  salud().then((ok) => { if (!principal) return; if (ok) principal.loadURL(URL_NUCLEO).catch(() => {}); else if (detenido) mostrarError(); else principal.loadFile(path.join(__dirname, 'espera.html')); });
}
function alternarFlotante() {
  if (flotante) { flotante.close(); return; }
  const a = screen.getDisplayNearestPoint(screen.getCursorScreenPoint()).workArea;
  flotante = new BrowserWindow({ width: 400, height: 540, x: a.x + a.width - 420, y: a.y + a.height - 560, ...visible(pref.flotante), minWidth: 320, minHeight: 360, frame: false, show: false, alwaysOnTop: true, skipTaskbar: true, backgroundColor: '#040303', title: 'ULTRON', icon: ICONO, webPreferences: WEB });
  proteger(flotante); flotante.setAlwaysOnTop(true, 'floating');
  flotante.once('ready-to-show', () => { flotante?.show(); flotante?.focus(); });
  flotante.on('close', () => { pref.flotante = flotante.getBounds(); guardarPref(); }); flotante.on('closed', () => { flotante = null; });
  flotante.loadURL(`${URL_NUCLEO}/?v=compacto`).catch(() => flotante?.loadFile(path.join(__dirname, 'espera.html')));
}

// ---------- bandeja ----------
let firma = '';
function menu() {
  const e = estado, f = JSON.stringify([!!e, e?.perfil, e?.parada, detenido, inicio()]); if (f === firma || !tray) return; firma = f;
  tray.setToolTip(`ULTRON PRIME: ${e ? (e.parada ? 'parada de emergencia' : 'en línea') : detenido ? 'el núcleo no responde' : 'iniciando'}`);
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: 'Abrir ULTRON', click: abrir }, { label: 'Panel flotante', accelerator: 'Ctrl+Alt+U', click: alternarFlotante }, { type: 'separator' },
    { label: 'Perfil', enabled: !!e, submenu: Object.entries(e?.perfiles || {}).map(([id, n]) => ({ label: n, type: 'radio', checked: id === e.perfil, click: () => api('perfil', { perfil: id }).then(vigilar, () => {}) })) },
    { label: e?.parada ? 'Reanudar acciones' : 'Parada de emergencia', enabled: !!e, click: () => api('parada', { activa: !e.parada }).then(vigilar, () => {}) },
    { label: 'Reiniciar núcleo', click: reiniciarNucleo }, { type: 'separator' },
    { label: 'Iniciar con Windows', type: 'checkbox', enabled: W, checked: inicio(), click: (m) => ponerInicio(m.checked) },
    { label: 'Cerrar la interfaz (el núcleo sigue)', click: () => { saliendo = true; app.quit(); } }, { label: 'Apagar ULTRON', click: apagarTodo }
  ]));
}
const ARG = { args: ['--oculto'] };
const inicio = () => W && app.getLoginItemSettings(ARG).openAtLogin;
const ponerInicio = (si) => { if (W) app.setLoginItemSettings({ ...ARG, openAtLogin: si }); menu(); };
async function apagarTodo() { saliendo = true; try { await api('apagar', {}); } catch { /* ya estaba apagado */ } setTimeout(() => app.quit(), 400); }

// ---------- órdenes desde la interfaz ----------
const legitimo = (e) => { const u = e.senderFrame?.url || ''; return e.senderFrame === e.sender.mainFrame && (u.startsWith(URL_NUCLEO + '/') || u.startsWith('file:')); };
const manejar = (n, f) => ipcMain.handle(n, (e, ...a) => { if (!legitimo(e)) throw Error('origen no permitido'); return f(BrowserWindow.fromWebContents(e.sender), ...a); });
manejar('ventana', (w, a) => ({ minimizar: () => w.minimize(), maximizar: () => (w.isMaximized() ? w.unmaximize() : w.maximize()), cerrar: () => w.close(), compacto: () => { if (w === flotante) { w.close(); abrir(); } else { alternarFlotante(); w.minimize(); } } })[a]?.());
manejar('escucha', (w, si) => { if (w === principal) escuchando = !!si; });
manejar('musica', (w, b) => { if (w === principal) musica.mostrar(w, b); });
manejar('info', () => ({ version: app.getVersion(), inicio: inicio() }));
manejar('inicio', (_w, si) => ponerInicio(!!si));
manejar('reiniciar', reiniciarNucleo);
manejar('apagar', apagarTodo);

// ---------- arranque ----------
const DESDE_INSTALADOR = process.argv.includes('--apagar');
if (!app.requestSingleInstanceLock()) app.quit();
else if (DESDE_INSTALADOR) app.whenReady().then(apagarTodo);
else {
  app.setAppUserModelId('local.ultron.prime');
  app.on('second-instance', (_e, argv) => (argv.includes('--apagar') ? apagarTodo() : abrir()));
  app.on('window-all-closed', () => {}); // sigue en la bandeja
  app.on('before-quit', () => { saliendo = true; }); app.on('will-quit', () => globalShortcut.unregisterAll());
  app.whenReady().then(() => {
    Menu.setApplicationMenu(null);
    if (W && !process.env.ULTRON_NUCLEO) { // Windows solo muestra avisos si el acceso directo lleva el identificador de la app
      const l = path.join(app.getPath('appData'), 'Microsoft/Windows/Start Menu/Programs/ULTRON PRIME.lnk');
      try { if (fs.existsSync(l)) shell.writeShortcutLink(l, 'update', { target: process.execPath, appUserModelId: 'local.ultron.prime' }); } catch { /* sin avisos, pero funciona */ }
    }
    const permitir = (p, u) => p === 'media' && (u || '').startsWith(URL_NUCLEO);
    session.defaultSession.setPermissionRequestHandler((wc, p, cb, d) => cb(permitir(p, wc.getURL()) && !(d.mediaTypes || []).includes('video')));
    session.defaultSession.setPermissionCheckHandler((_w, p, o) => permitir(p, o));
    tray = new Tray(nativeImage.createFromPath(path.join(__dirname, 'icono.png')).resize({ width: 32, height: 32 })); tray.on('click', abrir); menu();
    try { globalShortcut.register('Control+Alt+U', alternarFlotante); } catch { /* ocupada */ }
    if (!process.argv.includes('--oculto')) abrir();
    salud().then((ok) => { if (!ok) arrancarNucleo(); });
    setInterval(vigilar, 2500); setTimeout(vigilar, 900);
  });
}
module.exports = { get principal() { return principal; }, get flotante() { return flotante; }, alternarFlotante, abrir, salud, apagarTodo, get estado() { return estado; } };
