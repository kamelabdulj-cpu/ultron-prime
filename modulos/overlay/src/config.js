const fs = require('fs');
const path = require('path');
const { app } = require('electron');

const PREDETERMINADA = require('../config.default.json');
const ruta = () => path.join(app.getPath('userData'), 'config.json');

function mezclar(base, extra) {
  const r = { ...base };
  for (const [k, v] of Object.entries(extra || {})) {
    const objeto = v && typeof v === 'object' && !Array.isArray(v);
    r[k] = objeto && base[k] ? mezclar(base[k], v) : v;
  }
  return r;
}

function leer() {
  if (!fs.existsSync(ruta())) {
    guardar(PREDETERMINADA);
    return { config: structuredClone(PREDETERMINADA), error: null };
  }
  try {
    const texto = fs.readFileSync(ruta(), 'utf8').replace(/^\uFEFF/, '');
    const config = mezclar(PREDETERMINADA, JSON.parse(texto));
    if (!Array.isArray(config.paneles) || !config.paneles.length) throw new Error('"paneles" está vacío');
    for (const p of config.paneles) {
      const u = new URL(p.url);
      const local = u.hostname === 'localhost' || u.hostname === '127.0.0.1';
      if (!p.id || (u.protocol !== 'https:' && !local)) throw new Error(`panel no válido: ${p.id || p.url}`);
    }
    return { config, error: null };
  } catch (e) {
    // No se pisa el archivo del usuario: se arranca con los valores de fábrica y se avisa.
    return { config: structuredClone(PREDETERMINADA), error: e.message };
  }
}

function guardar(config) {
  fs.mkdirSync(path.dirname(ruta()), { recursive: true });
  fs.writeFileSync(ruta(), JSON.stringify(config, null, 2));
}

module.exports = { PREDETERMINADA, leer, guardar, ruta };
