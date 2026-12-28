// ULTRON PRIME: widget para iPhone. Se usa dentro de la app Scriptable.
// Solo lee el estado de tu PC en tu Wi-Fi: no puede dar órdenes. La llave se guarda en el llavero del iPhone.
const LLAVE = "ultron_llave", URL_PC = "ultron_direccion", CACHE = "ultron_ultimo";
const DE_FABRICA = "__DIRECCION__";
const ROJO = new Color("#f0202d"), BRASA = new Color("#ff8b80"), BLANCO = new Color("#f6f1f1"), GRIS = new Color("#aa9d9f"), VIA = new Color("#33272a");
const leer = (k) => Keychain.contains(k) ? Keychain.get(k) : "";
const direccion = () => leer(URL_PC) || (DE_FABRICA.startsWith("http") ? DE_FABRICA : "");

async function pedir(ruta, llave, cuerpo) {
  const r = new Request(direccion() + ruta);
  r.timeoutInterval = 8;
  if (llave) r.headers = { "X-Widget": llave };
  if (cuerpo) { r.method = "POST"; r.headers = { "Content-Type": "application/json" }; r.body = JSON.stringify(cuerpo); }
  const d = await r.loadJSON();
  if (r.response.statusCode === 403) { const e = new Error("sin permiso"); e.permiso = true; throw e; }
  if (r.response.statusCode >= 400) throw new Error(d.error || "El PC no respondió bien.");
  return d;
}

async function conectar(aviso) {
  const a = new Alert();
  a.title = "Conectar con ULTRON";
  a.message = (aviso ? aviso + "\n\n" : "") + "En tu PC abre ULTRON, Dispositivos, «Conectar un celular», y escribe aquí el código de 8 cifras. Usa la misma Wi-Fi.";
  a.addTextField("Dirección del PC", direccion() || "http://192.168.1.10:8720");
  const codigo = a.addTextField("Código");
  codigo.setNumberPadKeyboard();
  a.addAction("Conectar");
  a.addCancelAction("Cancelar");
  if (await a.presentAlert() < 0) return false;
  Keychain.set(URL_PC, a.textFieldValue(0).trim().replace(/\/+$/, ""));
  try {
    const d = await pedir("/emparejar", "", { codigo: a.textFieldValue(1), nombre: Device.name(), widget: true });
    Keychain.set(LLAVE, d.llave);
    return true;
  } catch (e) {
    return conectar(e.permiso ? "El PC no aceptó la conexión. Activa «Permitir el celular en mi Wi-Fi»." : e.message);
  }
}

// Devuelve los datos de ahora o, si el PC no contesta, los últimos que hubo, marcados como antiguos.
async function datos() {
  const llave = leer(LLAVE);
  if (!llave) return { falta: "Abre Scriptable y ejecuta ULTRON para conectarlo" };
  try {
    const d = await pedir("/api/widget", llave);
    d.visto = Date.now();
    Keychain.set(CACHE, JSON.stringify(d));
    return d;
  } catch (e) {
    if (e.permiso) return { falta: "El PC no reconoce este widget. Ejecuta ULTRON en Scriptable para conectarlo" };
    const v = leer(CACHE);
    return v ? Object.assign(JSON.parse(v), { apagado: true }) : { falta: "No llego a tu PC. Usa la misma Wi-Fi y ten ULTRON abierto" };
  }
}

const grande = (d) => d.apagado ? "Sin conexión" : d.parada ? "Parada activa" : d.haciendo || (d.jugando ? "Jugando" : "En línea");
const num = (x) => String(x).replace(".", ",");
const pct = (x) => x == null ? "—" : `${Math.round(x)} %`;
const horas = (h) => h < 1 ? `${Math.round(h * 60)} min` : h < 48 ? `${Math.round(h)} h` : `${Math.floor(h / 24)} días`;

function texto(p, t, tam, color, peso) {
  const x = p.addText(String(t));
  x.font = peso === "n" ? Font.boldSystemFont(tam) : peso === "m" ? Font.mediumSystemFont(tam) : Font.systemFont(tam);
  x.textColor = color || BLANCO; x.lineLimit = 1; x.minimumScaleFactor = .7;
  return x;
}

function barra(p, valor, ancho, apagado) {
  const c = new DrawContext(), alto = 5;
  c.size = new Size(ancho, alto); c.opaque = false; c.respectScreenScale = true;
  c.setFillColor(VIA); c.fillRect(new Rect(0, 0, ancho, alto));
  c.setFillColor(apagado ? GRIS : valor >= 90 ? BRASA : ROJO); c.fillRect(new Rect(0, 0, ancho * Math.min(100, valor || 0) / 100, alto));
  const i = p.addImage(c.getImage()); i.imageSize = new Size(ancho, alto);
}

function medida(p, nombre, valor, ancho, d, extra) {
  const f = p.addStack(); f.layoutVertically();
  const l = f.addStack(); l.size = new Size(ancho, 0); l.bottomAlignContent();
  texto(l, nombre, 12, GRIS); l.addSpacer(); texto(l, extra || pct(valor), 13, BLANCO, "m");
  f.addSpacer(3); barra(f, valor, ancho, d.apagado);
}

function cabecera(w, d, tam) {
  const l = w.addStack(); l.centerAlignContent();
  texto(l, "ULTRON", 12, ROJO, "n"); l.addSpacer();
  if (d.apagado) { const r = l.addDate(new Date(d.visto)); r.applyRelativeStyle(); r.font = Font.systemFont(11); r.textColor = GRIS; r.rightAlignText(); r.lineLimit = 1; }
  else texto(l, d.perfil, 11, GRIS);
  w.addSpacer(3); texto(w, grande(d), tam, d.apagado ? GRIS : d.parada ? BRASA : BLANCO, "n");
}

function filas(d) {
  const f = [["IA local", d.ia], ["League", { conectado: "Conectado", "esperando League": "Cerrado", apagado: "Apagado" }[d.league] || d.league]];
  if (d.mensajes != null) f.push(["Mensajes sin leer", d.mensajes]);
  if (d.auriculares != null) f.push(["Auriculares", pct(d.auriculares)]);
  if (d.bateria != null) f.push(["Batería del PC", pct(d.bateria)]);
  f.push(["Disco libre", `${d.disco_libre_gb} GB`]);
  if (d.gpu_temp != null) f.push(["Gráfica", `${d.gpu_temp} °C`]);
  f.push(["Módulos conectados", `${d.modulos} de ${d.modulos_total}`], ["PC encendido", horas(d.encendido_h)]);
  if (d.recordatorio && d.recordatorio * 1000 > Date.now()) f.push(["Próximo recordatorio", new Date(d.recordatorio * 1000).toLocaleTimeString("es", { hour: "2-digit", minute: "2-digit" })]);
  return f;
}

function tabla(p, l, ancho, hueco) {
  l.forEach(([k, v], i) => { if (i) p.addSpacer(hueco); const f = p.addStack(); f.size = new Size(ancho, 0); texto(f, k, 13, GRIS); f.addSpacer(); texto(f, v, 13, BLANCO, "m"); });
}

function crear(d, familia) {
  const w = new ListWidget();
  w.refreshAfterDate = new Date(Date.now() + 5 * 60000);   // iOS decide cuándo; suele tardar algo más
  if (direccion()) w.url = d.falta ? URLScheme.forRunningScript() : direccion();
  if (familia.startsWith("accessory")) {
    if (familia === "accessoryInline") { w.addText(d.falta ? "ULTRON sin conectar" : d.apagado ? "ULTRON sin conexión" : `ULTRON: CPU ${pct(d.cpu)}, RAM ${pct(d.ram)}`); return w; }
    if (familia === "accessoryCircular") { w.addAccessoryWidgetBackground = true; const a = texto(w, d.falta || d.apagado ? "—" : pct(d.ram), 16, Color.white(), "n"), b = texto(w, "RAM", 10, Color.white()); a.centerAlignText(); b.centerAlignText(); return w; }
    texto(w, d.falta ? "ULTRON sin conectar" : grande(d), 15, Color.white(), "n");
    if (!d.falta) { texto(w, `CPU ${pct(d.cpu)}  RAM ${pct(d.ram)}`, 13, Color.white()); texto(w, `IA ${d.ia.toLowerCase()}`, 13, Color.white()); }
    return w;
  }
  w.backgroundColor = new Color("#0b0809"); w.setPadding(familia === "large" ? 16 : 12, 16, familia === "large" ? 16 : 12, 16);
  if (d.falta) { texto(w, "ULTRON", 12, ROJO, "n"); w.addSpacer(6); const t = texto(w, d.falta, 14, BLANCO); t.lineLimit = 5; w.addSpacer(); return w; }
  const util = { small: 0, medium: 1, large: 1 }[familia] ? Math.min(Device.screenSize().width, Device.screenSize().height) - 32 - 20 - 32 : 122;
  if (familia === "small") {
    cabecera(w, d, 17); w.addSpacer();
    medida(w, "CPU", d.cpu, util, d); w.addSpacer(5); medida(w, "RAM", d.ram, util, d); w.addSpacer(5);
    if (d.vram != null) medida(w, "Gráfica", d.vram, util, d); else texto(w, `IA ${d.ia.toLowerCase()}`, 12, GRIS);
    return w;
  }
  const col = Math.floor((util - 22) / 2);
  cabecera(w, d, familia === "large" ? 24 : 19); w.addSpacer();
  const medidas = (p, a, h) => { medida(p, "Procesador", d.cpu, a, d); p.addSpacer(h); medida(p, "Memoria", d.ram, a, d); p.addSpacer(h); medida(p, "Memoria gráfica", d.vram, a, d); };
  if (familia === "medium") {
    const c = w.addStack(), i = c.addStack(); i.layoutVertically(); medidas(i, col, 5); c.addSpacer(22);
    const j = c.addStack(); j.layoutVertically(); tabla(j, filas(d).slice(0, 4), col, 6); return w;
  }
  medidas(w, util, 10); w.addSpacer(); tabla(w, filas(d), util, 6);
  return w;
}

if (config.runsInApp && (!leer(LLAVE) || !direccion())) await conectar();
let d = await datos();
if (config.runsInApp && d.falta && await conectar(d.falta)) d = await datos();
const w = crear(d, config.widgetFamily || "medium");
if (config.runsInApp) await w.presentMedium(); else Script.setWidget(w);
Script.complete();
