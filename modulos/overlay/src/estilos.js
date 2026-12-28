// Sin animaciones (los eventos de fin se siguen disparando) para que la ventana
// casi nunca tenga que redibujarse mientras juegas.
const BASE = `
*, *::before, *::after {
  animation-duration: .001ms !important; animation-delay: 0s !important;
  animation-iteration-count: 1 !important;
  transition-duration: .001ms !important; transition-delay: 0s !important;
  scroll-behavior: auto !important;
}
html[data-uo-modo="escribir"]::after {
  content: ""; position: fixed; inset: 0; z-index: 2147483647;
  border: 2px solid #ff3b3b; pointer-events: none;
}`;

// WhatsApp en una ventana angosta: con un chat abierto se ve solo el chat;
// sin chat abierto (o con Ctrl+B) se ve solo la lista.
const COMPACTO = `
html, body, #app, #app div:has(#main), #app div:has(#side) { min-width: 0 !important; }
#app header:not(#main header):not(#side header):has(~ div #side) { display: none !important; }
html:not([data-uo-lista]) body:has(#main) #app div:has(#side):not(:has(#main)) { display: none !important; }
html[data-uo-lista] body:has(#main) #app div:has(#main):not(:has(#side)) { display: none !important; }
#app div:has(#main):not(:has(#side)), #app div:has(#side):not(:has(#main)) {
  flex: 1 1 100% !important; width: 100% !important; max-width: 100% !important;
}
#main { width: 100% !important; min-width: 0 !important; }`;

module.exports = { BASE, COMPACTO };
