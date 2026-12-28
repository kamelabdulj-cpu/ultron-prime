// Se ejecuta antes que la página: quita los anuncios de lo que YouTube manda al reproductor. Si alguno se cuela, lo salta.
const { contextBridge } = require('electron');
contextBridge.executeInMainWorld({ func: () => {
  const FUERA = ['adPlacements', 'adSlots', 'playerAds', 'adBreakHeartbeatParams'];
  const limpiar = (o) => { try { for (const x of Array.isArray(o) ? o : [o]) if (x && typeof x === 'object') { for (const k of FUERA) if (k in x) delete x[k]; if (x.playerResponse && typeof x.playerResponse === 'object') limpiar(x.playerResponse); } } catch { /* se deja como vino */ } return o; };
  const parse = JSON.parse, json = Response.prototype.json;
  JSON.parse = function (...a) { return limpiar(parse.apply(this, a)); };
  Response.prototype.json = async function () { return limpiar(await json.call(this)); };
  let inicial; Object.defineProperty(window, 'ytInitialPlayerResponse', { configurable: true, get: () => inicial, set: (v) => { inicial = limpiar(v); } });
} });
let silenciado = false;
setInterval(() => {
  const v = document.querySelector('video'), anuncio = document.querySelector('.ad-showing, .ad-interrupting');
  if (anuncio && v) {
    if (!silenciado) { silenciado = !v.muted; v.muted = true; }
    document.querySelector('.ytp-ad-skip-button, .ytp-ad-skip-button-modern, .ytp-skip-ad-button')?.click();
    if (Number.isFinite(v.duration) && v.currentTime < v.duration - .2) v.currentTime = v.duration - .1;
  } else if (silenciado && v) { v.muted = false; silenciado = false; }
}, 300);
addEventListener('DOMContentLoaded', () => { const e = document.createElement('style'); e.textContent = 'ytmusic-mealbar-promo-renderer,ytmusic-statement-banner-renderer,ytmusic-popup-container ytmusic-upsell-dialog-renderer{display:none!important}'; document.head.append(e); });
