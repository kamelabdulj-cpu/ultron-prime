// Recuerda qué ventana tenía el foco (el juego) y se lo devuelve.
// Solo usa dos funciones públicas de Windows sobre el identificador de la ventana.
// No abre el proceso del juego, no lee su memoria y no le envía teclas.
let api = null;
if (process.platform === 'win32') {
  try {
    const koffi = require('koffi');
    const user32 = koffi.load('user32.dll');
    api = {
      get: user32.func('intptr __stdcall GetForegroundWindow()'),
      set: user32.func('bool __stdcall SetForegroundWindow(intptr hWnd)'),
      valida: user32.func('bool __stdcall IsWindow(intptr hWnd)')
    };
  } catch (e) {
    console.warn('[foco] koffi no disponible, se usa el método alternativo:', e.message);
  }
}

module.exports = {
  disponible: () => !!api,
  actual: () => (api ? api.get() : null),
  devolver(hwnd) {
    if (!api || !hwnd || !api.valida(hwnd)) return false;
    return api.set(hwnd);
  }
};
