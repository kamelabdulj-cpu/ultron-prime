// ULTRON PRIME para escritorio. Esta aplicación es solo la ventana: el cerebro es otro proceso y sigue vivo si la cierras.
const { app } = require('electron');
if (process.argv.includes('--overlay')) {
  // El Overlay comparte este ejecutable, pero corre aparte y conserva su propia carpeta de sesión.
  const path = require('path');
  app.setName('Ultron Overlay');
  app.setPath('userData', process.env.ULTRON_OVERLAY_DATOS || path.join(app.getPath('appData'), 'Ultron Overlay'));
  require(path.join(process.env.ULTRON_NUCLEO || path.join(process.resourcesPath, 'nucleo'), 'modulos', 'overlay', 'src', 'main.js'));
} else require('./ventana');
