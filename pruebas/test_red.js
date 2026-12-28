// Puerta del celular: solo escucha en la red de casa y solo deja pasar a los vecinos. No abre nada a la red: las direcciones son de este PC.
const net = require('net'), os = require('os'), red = require('../escritorio/red'), a = require('assert');
const d = (address, netmask = '255.255.255.0', o = {}) => ({ address, netmask, family: 'IPv4', internal: false, ...o });
const casa = d('192.168.1.247');
a.deepStrictEqual(red.direcciones({ 'Wi-Fi': [casa, { ...casa, family: 'IPv6' }], 'Radmin VPN': [d('26.9.207.227', '255.0.0.0')], Tailscale: [d('100.64.0.2')], 'vEthernet (WSL)': [d('172.20.0.1')], Internet: [d('8.8.8.8')], lo: [d('127.0.0.1', '255.0.0.0', { internal: true })] }), [casa]);
for (const [ip, si] of [['192.168.1.20', true], ['::ffff:192.168.1.20', true], ['192.168.2.20', false], ['26.1.1.1', false], ['::1', false], [undefined, false]]) a.strictEqual(red.vecina(ip, casa), si, String(ip));
const probar = (netmask) => new Promise((ok) => {
  const nucleo = net.createServer((c) => c.pipe(c)).listen(0, '127.0.0.1', () => {
    const puerto = nucleo.address().port, real = net.Server.prototype.listen; let puerta; // la dirección de casa se cambia por una de este PC
    os.networkInterfaces = () => ({ 'Wi-Fi': [d('192.168.1.247', netmask)] });
    net.Server.prototype.listen = function () { return real.call(this, 0, '127.0.0.1', () => { puerta = this.address().port; }); };
    red.ajustar(true, puerto); net.Server.prototype.listen = real;
    setTimeout(() => {
      a.deepStrictEqual(red.ajustar(true, puerto).ips, ['192.168.1.247']); let t = ''; const c = net.connect(puerta, '127.0.0.1', () => c.write('hola')); c.on('error', () => {}); c.on('data', (x) => { t += x; });
      setTimeout(() => { a.deepStrictEqual(red.ajustar(false, puerto).ips, []); setTimeout(() => { const cortada = c.destroyed; nucleo.close(); ok([t, cortada]); }, 200); }, 300);
    }, 200);
  });
});
(async () => { a.deepStrictEqual(await probar('0.0.0.0'), ['hola', true]); a.deepStrictEqual(await probar('255.255.255.0'), ['', true]); console.log('OK'); process.exit(0); })().catch((e) => { console.error(e); process.exit(1); });
