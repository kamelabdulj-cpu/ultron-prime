const $ = (i) => document.getElementById(i), error = new URLSearchParams(location.search).get('error');
if (error) { $('t').textContent = 'El núcleo no arranca'; $('p').textContent = 'Lo intenté varias veces. Pulsa Reconectar para probar de nuevo. Si vuelve a fallar, copia este texto:'; $('e').textContent = error; $('e').hidden = $('b').hidden = false; $('l').hidden = true; }
$('r').onclick = () => { $('t').textContent = 'Reconectando'; $('b').hidden = $('e').hidden = true; window.ultron.reiniciar(); }; $('c').onclick = () => window.ultron.ventana('cerrar');
