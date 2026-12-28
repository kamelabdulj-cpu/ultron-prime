// Informa a ULTRON del modo y del número de mensajes sin leer. Solo manda texto del chat al pedir respuestas sugeridas.
// Solo actúa si ULTRON inició este programa; por separado, el overlay funciona igual que siempre.
const bus = process.env.ULTRON_BUS;
const token = process.env.ULTRON_MODULO_TOKEN;
let ultimo = '';
let datos = null;
let jugando = false;
let alEmpezar = () => {};

function enviar() {
  if (!bus || !token || !datos) return;
  fetch(`${bus}/bus/evento`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Modulo-Token': token },
    body: JSON.stringify({ id: crypto.randomUUID(), tipo: 'estado', datos }),
    signal: AbortSignal.timeout(3000)
  }).then((r) => r.json()).then((r) => {
    const antes = jugando;
    jugando = r.jugando === true; // ULTRON responde a cada latido si hay una partida en curso
    if (jugando && !antes) alEmpezar();
  }).catch(() => {});
}

async function sugerir(servicio, d) {
  if (!bus || !token) return { motivo: 'Las sugerencias necesitan ULTRON abierto.' };
  const mensajes = (Array.isArray(d?.mensajes) ? d.mensajes : []).slice(-12).map((m) => ({ mio: m.mio === true, autor: String(m.autor || '').slice(0, 40), texto: String(m.texto || '').slice(0, 400) }));
  try {
    const r = await fetch(`${bus}/bus/evento`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Modulo-Token': token },
      body: JSON.stringify({ id: crypto.randomUUID(), tipo: 'sugerir', datos: { servicio, mensajes, auto: d.auto === true } }),
      signal: AbortSignal.timeout(120000) // encender la IA local tarda
    });
    const j = await r.json();
    return { sugerencias: j.sugerencias || [], motivo: j.motivo || j.error || '' };
  } catch { return { motivo: 'ULTRON no responde.' }; }
}

module.exports = {
  sugerir,
  alEmpezarPartida(f) { alEmpezar = f; },
  informar(modo, panel, noLeidos) {
    datos = { modo, panel, sinLeer: Object.fromEntries(noLeidos) };
    const texto = JSON.stringify(datos);
    if (texto !== ultimo) { ultimo = texto; enviar(); }
  }
};
if (bus && token) setInterval(enviar, 10000).unref(); // latido: ULTRON detecta si se cerró
