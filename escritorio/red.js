// Deja entrar al celular solo por la red de casa. No interpreta nada: pasa la conexión al núcleo, que decide quién puede qué.
const net = require('net'), os = require('os');
const PRIVADA = /^(192\.168|10|172\.(1[6-9]|2\d|3[01]))\./, VIRTUAL = /vpn|radmin|hamachi|tailscale|zerotier|virtual|vethernet|vmware|wsl|docker|loopback/i;
const abiertos = new Map(); let error = '';
const num = (ip) => ip.split('.').reduce((a, b) => a * 256 + Number(b), 0);
function direcciones(redes = os.networkInterfaces()) { return Object.entries(redes).flatMap(([n, l]) => VIRTUAL.test(n) ? [] : l.filter((x) => x.family === 'IPv4' && !x.internal && PRIVADA.test(x.address))); }
function vecina(ip, d) { const m = num(d.netmask), x = String(ip).replace(/^::ffff:/, ''); return net.isIPv4(x) && ((num(x) & m) >>> 0) === ((num(d.address) & m) >>> 0); }
function ajustar(activo, puerto) {
  const quiero = activo ? direcciones() : [], ips = quiero.map((d) => d.address);
  for (const [ip, s] of abiertos) if (!ips.includes(ip)) { abiertos.delete(ip); s.vivas.forEach((c) => c.destroy()); s.close(); }
  for (const d of quiero) {
    if (abiertos.has(d.address)) continue;
    const s = net.createServer((c) => {
      if (!vecina(c.remoteAddress, d) || s.vivas.size > 60) return c.destroy();
      const n = net.connect(puerto, '127.0.0.1'); s.vivas.add(c); c.on('close', () => { s.vivas.delete(c); n.destroy(); }); n.on('close', () => c.destroy());
      c.on('error', () => n.destroy()); n.on('error', () => c.destroy()); c.setTimeout(400000, () => c.destroy()); c.pipe(n); n.pipe(c);
    });
    s.vivas = new Set(); s.on('listening', () => { error = ''; }); s.on('error', (e) => { error = e.message; if (abiertos.get(d.address) === s) abiertos.delete(d.address); }); abiertos.set(d.address, s); s.listen(puerto, d.address);
  }
  return { ips: [...abiertos].filter(([, s]) => s.listening).map(([ip]) => ip), error };
}
module.exports = { ajustar, direcciones, vecina };
