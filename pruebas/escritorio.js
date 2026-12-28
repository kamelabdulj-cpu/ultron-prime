// Prueba de extremo a extremo de la aplicación de escritorio (Linux, mismo código que en Windows).
const { _electron } = require('playwright'), { execSync } = require('child_process'), fs = require('fs'), path = require('path'), os = require('os');
const RAIZ = path.resolve(__dirname, '..'), D = fs.mkdtempSync(path.join(os.tmpdir(), 'ultron-')), PUERTO = '8755', base = `http://127.0.0.1:${PUERTO}`;
const espera = (ms) => new Promise((r) => setTimeout(r, ms)); let mal = 0;
const ok = (t, v) => { if (!v) mal++; console.log(v ? '  OK ' : '  MAL', t); };
const hasta = async (f, s = 25) => { const fin = Date.now() + s * 1000; while (Date.now() < fin) { try { const v = await f(); if (v) return v; } catch {} await espera(250); } return false; };
const salud = () => fetch(base + '/salud').then((r) => r.ok, () => false);
const cred = () => JSON.parse(fs.readFileSync(path.join(D, 'datos/nucleo.json')));
const api = (r, d) => fetch(`${base}/api/${r}`, { method: d ? 'POST' : 'GET', headers: { 'X-Tron': cred().token }, body: d && JSON.stringify(d) }).then((r) => r.json());
const env = { ...process.env, NODE_OPTIONS: '', TRON_DATOS: D + '/datos', ULTRON_TRABAJO: D + '/trabajo', TRON_PORT: PUERTO, ULTRON_NUCLEO: RAIZ, ULTRON_PYTHON: 'python3', ULTRON_OVERLAY_DATOS: D + '/overlay', ULTRON_LEAGUE_ARGS: '--demo' };
(async () => {
  const lanzar = () => _electron.launch({ executablePath: process.env.ELECTRON, args: ['--no-sandbox', `--user-data-dir=${D}/ui`, path.join(RAIZ, 'escritorio')], env });
  let a = await lanzar(), w = await a.firstWindow(); const E = []; w.on('pageerror', (e) => E.push(e.message));
  ok('arranca el núcleo sin terminal', await hasta(salud)); ok('muestra la interfaz', await hasta(() => w.url().startsWith(base))); await w.waitForSelector('#nav button');
  ok('barra de título propia', await w.isVisible('[data-v=minimizar]'));
  await espera(1500); await w.screenshot({ path: '/tmp/e1.png' });
  await w.fill('#texto', 'muestra whatsapp'); await w.keyboard.press('Enter');
  ok('ULTRON abre el Overlay y este informa «a la vista»', await hasta(async () => (await api('state')).modulos.find((m) => m.id === 'overlay').datos.modo === 'ver', 40));
  await espera(1200); ok('la orden de ocultar se confirma', (await api('command', { text: 'oculta whatsapp' })).text === 'Oculto.');
  { const t = (await api('command', { text: 'muestra discord' })).text; ok('cambia de servicio: ' + t, /Discord está a la vista/.test(t)); }
  const pid = cred().pid; await w.click('[data-v=cerrar]').catch(() => {}); /* la ventana desaparece durante el clic */ await espera(1200);
  ok('cerrar la ventana no detiene el núcleo', await salud() && cred().pid === pid); ok('y libera la ventana', a.windows().length === 0);
  await a.evaluate(({ app }) => app.emit('second-instance', {}, [])); w = await hasta(() => a.windows()[0]); await w.waitForSelector('#nav button'); ok('se vuelve a abrir', true);
  process.kill(pid, 'SIGKILL'); await espera(300); ok('avisa si el núcleo cae', await hasta(() => w.getByText('El núcleo no responde').first().isVisible(), 8));
  ok('recupera el núcleo solo', await hasta(async () => await salud() && cred().pid !== pid, 30)); ok('y la interfaz se reconecta', await hasta(async () => /En línea/.test(await w.textContent('#estado')), 15));
  await a.evaluate(({ globalShortcut }) => globalShortcut.isRegistered('Control+Alt+U')).then((v) => ok('atajo del panel flotante', v));
  await w.click('[data-v=compacto]'); const f = await hasta(() => a.windows().find((x) => x.url().includes('compacto'))); ok('panel flotante', !!f); ok('siempre visible', await a.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().some((x) => x.isAlwaysOnTop())));
  ok('League se conecta', (await api('modulo', { id: 'league', accion: 'activar' })).ok && await hasta(async () => (await api('state')).modulos.find((m) => m.id === 'league').estado === 'conectado'));
  const mb = await a.evaluate(({ app }) => Math.round(app.getAppMetrics().reduce((s, m) => s + m.memory.workingSetSize, 0) / 1024)); console.log('  memoria con dos ventanas abiertas:', mb, 'MB');
  ok('sin errores en la interfaz', !E.length || console.log(E)); await f.evaluate(() => window.ultron.apagar()).catch(() => {});
  ok('apagar detiene núcleo y módulos', await hasta(async () => !(await salud()), 20) && await hasta(() => !execSync(`ps ax -o args | grep -E "${D}|puente.py" | grep -v grep || true`).toString().trim(), 10));
  ok('y recuerda qué módulos estaban abiertos', JSON.parse(fs.readFileSync(D + '/datos/config.json')).modulos.overlay.activo === true); await a.close().catch(() => {}); console.log(mal ? `${mal} FALLOS` : 'TODO BIEN'); process.exit(mal ? 1 : 0);
})().catch((e) => { console.log('ERROR', e); try { console.log(fs.readFileSync(D + '/datos/nucleo.log', 'utf8')); } catch {} process.exit(1); });
