// El código viene en la dirección del QR, detrás de «#»: esa parte no viaja por la red. Se envía al pulsar Conectar.
const $ = (i) => document.getElementById(i), c = location.hash.slice(1).replace(/\D/g, ''); if (c) { $('codigo').value = c; history.replaceState(null, '', '/'); }
$('nombre').value = /iPad/.test(navigator.userAgent) ? 'iPad' : /iPhone/.test(navigator.userAgent) ? 'iPhone' : 'Celular';
$('f').onsubmit = async (e) => {
  e.preventDefault(); const b = document.querySelector('button'); b.disabled = true; $('error').textContent = '';
  try {
    const r = await fetch('/emparejar', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ codigo: $('codigo').value, nombre: $('nombre').value }) }), d = await r.json();
    if (!r.ok) throw Error(d.error); location.replace('/');
  } catch (x) { $('error').textContent = x.name === 'TypeError' ? 'No llego al PC. Revisa que uses la misma Wi-Fi.' : x.message; b.disabled = false; }
};
