// YouTube Music dentro de ULTRON. Es una página web con su propia sesión, sin acceso al núcleo. Sigue sonando aunque cambies de sección o cierres la ventana.
const { WebContentsView, session, shell } = require('electron');
const path = require('path');
const URL_BASE = 'https://music.youtube.com/', PROPIAS = /(^|\.)(youtube|google)\.com$/;
const ANUNCIOS = ['*://*.doubleclick.net/*', '*://*.googlesyndication.com/*', '*://*.googleadservices.com/*', '*://*.youtube.com/pagead/*', '*://*.youtube.com/api/stats/ads*', '*://*.youtube.com/get_midroll_info*'];
const SIN_CUENTA = 'Google no deja iniciar sesión dentro de apps como esta. Sin cuenta funciona igual: para tu lista, compártela como «no listada» y pega aquí su enlace.';
let aviso = { t: '', hasta: 0 }; const cuenta = (u) => { const si = /^https:\/\/accounts\.google\.com\//.test(u); if (si) aviso = { t: SIN_CUENTA, hasta: Date.now() + 25000 }; return si; };
let vista = null, duena = null, ultima = null;
const espera = (ms) => new Promise((r) => setTimeout(r, ms));

function crear() {
  if (vista) return vista;
  const s = session.fromPartition('persist:youtube-music');
  s.setUserAgent(s.getUserAgent().replace(/ (Electron|ultron[\w-]*|ULTRON ?PRIME)\/\S+/gi, ''));
  s.setPermissionRequestHandler((_w, _p, cb) => cb(false)); s.setPermissionCheckHandler(() => false);
  s.webRequest.onBeforeRequest({ urls: ANUNCIOS }, (_d, cb) => cb({ cancel: true }));
  vista = new WebContentsView({ webPreferences: { preload: path.join(__dirname, 'musica_previa.js'), partition: 'persist:youtube-music', contextIsolation: true, sandbox: true, nodeIntegration: false, spellcheck: false, backgroundThrottling: false, autoplayPolicy: 'no-user-gesture-required' } });
  vista.setBackgroundColor('#030303');
  const wc = vista.webContents, propia = (u) => { try { const x = new URL(u); return x.protocol === 'https:' && PROPIAS.test(x.hostname); } catch { return false; } };
  wc.setWindowOpenHandler(({ url }) => { if (cuenta(url)) return { action: 'deny' }; if (propia(url)) wc.loadURL(url).catch(() => {}); else if (/^https:/.test(url)) shell.openExternal(url); return { action: 'deny' }; });
  wc.on('will-navigate', (e, url) => { if (cuenta(url)) return e.preventDefault(); if (!propia(url)) { e.preventDefault(); if (/^https:/.test(url)) shell.openExternal(url); } });
  wc.on('will-prevent-unload', (e) => e.preventDefault()); // «¿salir de la página?» bloquearía la orden siguiente
  wc.on('render-process-gone', cerrar);
  return vista;
}
const enPagina = (f, ...a) => vista.webContents.executeJavaScript(`(${f})(...${JSON.stringify(a)})`, true);
function abrir() { if (vista) return; crear().webContents.loadURL(URL_BASE).catch(() => {}); }
function ocultar() { if (vista && duena && !duena.isDestroyed()) duena.contentView.removeChildView(vista); duena = null; }
function mostrar(w, b) {
  if (!b || ![b.x, b.y, b.width, b.height].every(Number.isFinite) || b.width < 50 || b.height < 50) return ocultar();
  abrir(); if (duena !== w) { ocultar(); duena = w; w.contentView.addChildView(vista); }
  vista.setBounds({ x: Math.round(b.x), y: Math.round(b.y), width: Math.round(b.width), height: Math.round(b.height) });
}
function cerrar() { const v = vista; if (!v) return; ocultar(); vista = null; if (!v.webContents.isDestroyed()) v.webContents.close(); }

async function estado() {
  if (!vista || !vista.webContents.getURL()) return { abierta: false };
  const fin = espera(1500).then(() => null);
  const e = await Promise.race([enPagina(() => { const v = document.querySelector('video'), m = navigator.mediaSession.metadata; return { titulo: m?.title || '', artista: m?.artist || '', sonando: !!v && !v.paused && !v.ended && v.readyState > 2, segundo: v?.currentTime || 0 }; }).catch(() => null), fin]);
  return { abierta: true, aviso: Date.now() < aviso.hasta ? aviso.t : '', titulo: '', artista: '', sonando: false, ...e };
}
const suena = async (antes, s = 15) => { for (let i = 0; i < s * 2; i++) { const e = await estado(); if (e.sonando && e.titulo && e.titulo !== antes) return e; await espera(500); } return null; };
const di = (e) => `${e.titulo}${e.artista ? ', de ' + e.artista : ''}`;

/** Un enlace de YouTube o YouTube Music, a una canción o a una lista pública o no listada. */
function enlace(t) {
  let u; try { u = new URL(t); } catch { return null; }
  if (!/(^|\.)(youtube\.com|youtu\.be)$/.test(u.hostname)) return null;
  const v = u.hostname.endsWith('youtu.be') ? u.pathname.slice(1) : u.searchParams.get('v'), l = u.searchParams.get('list'), ok = (x) => /^[\w-]{5,80}$/.test(x || '');
  return !ok(v) && !ok(l) ? null : `${URL_BASE}watch?` + new URLSearchParams({ ...(ok(v) && { v }), ...(ok(l) && { list: l }) });
}
async function poner(texto) {
  crear(); const antes = (await estado()).titulo, directo = enlace(texto);
  if (directo) {
    await vista.webContents.loadURL(directo).catch((e) => { if (e.errno !== -3) throw Error('No pude abrir YouTube Music. ¿Hay internet?'); });
    const e = await suena('', 20); if (e) return `Suena ${di(e)}.`; throw Error('Ese enlace no empezó a sonar. Si es tu lista, comprueba que sea pública o no listada.');
  }
  await vista.webContents.loadURL(`${URL_BASE}search?q=${encodeURIComponent(texto)}`).catch((e) => { if (e.errno !== -3) throw Error('No pude abrir YouTube Music. ¿Hay internet?'); });
  for (let i = 0; i < 30; i++) { // el mejor resultado; si no hay, el primero de la lista
    const ok = await enPagina(() => {
      const b = ['ytmusic-card-shelf-renderer ytmusic-play-button-renderer', 'ytmusic-card-shelf-renderer yt-button-renderer button', 'ytmusic-responsive-list-item-renderer ytmusic-play-button-renderer'].map((s) => document.querySelector(s)).find(Boolean);
      if (b) b.click(); return !!b;
    }).catch(() => false);
    if (ok) { const e = await suena('', 15); if (e) return `Suena ${di(e)}.`; throw Error('Encontré resultados, pero no empezó a sonar. Míralo en la sección Música.'); }
    await espera(500);
  }
  throw Error(`No encontré «${texto}» en YouTube Music${antes ? '' : ', o pide que aceptes algo en la sección Música'}.`);
}
async function orden({ accion, texto }) {
  if (accion === 'poner') return poner(String(texto));
  if (accion === 'abrir') { abrir(); return 'YouTube Music está abierto en la sección Música.'; }
  if (accion === 'cerrar') { const habia = !!vista; cerrar(); return habia ? 'Cerré YouTube Music.' : 'YouTube Music ya estaba cerrado.'; }
  if (!vista) throw Error('YouTube Music está cerrado.');
  const e = await estado(); if (!e.titulo) throw Error('No hay ninguna canción puesta.');
  if (accion === 'pausa') { await enPagina(() => { const v = document.querySelector('video'); v.paused ? v.play() : v.pause(); }); return e.sonando ? 'Música en pausa.' : `Sigue ${di(e)}.`; }
  if (!['siguiente', 'anterior'].includes(accion)) throw Error('No conozco esa orden.');
  if (accion === 'anterior') { await enPagina(() => { document.querySelector('video').currentTime = 0; }); await espera(700); } // si va avanzada, YouTube solo la reinicia
  await enPagina((c) => document.querySelector(`ytmusic-player-bar .${c}`)?.click(), accion === 'siguiente' ? 'next-button' : 'previous-button');
  const n = await suena(e.titulo, 8); if (!n) throw Error(accion === 'anterior' ? 'No hay una canción anterior.' : 'No cambió de canción.'); return `Suena ${di(n)}.`;
}
/** El núcleo deja la orden en su estado; se cumple una vez y se le contesta con lo que pasó de verdad. */
async function atender(o, responder) {
  if (ultima === null) ultima = o && Date.now() / 1000 - o.ts < 10 ? o.n - 1 : o?.n || 0;
  if (!o || o.n <= ultima) return; ultima = o.n;
  let r; try { r = { ok: true, texto: await orden(o) }; } catch (e) { r = { ok: false, texto: e.message }; }
  await responder({ ...(await estado()), hecha: o.n, ...r });
}
module.exports = { enlace, mostrar, ocultar, abrir, cerrar, estado, orden, atender, get vista() { return vista; } };
