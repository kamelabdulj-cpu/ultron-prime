const { contextBridge, ipcRenderer } = require('electron');
contextBridge.exposeInMainWorld('ultron', {
  ventana: (a) => ipcRenderer.invoke('ventana', String(a)), escucha: (si) => ipcRenderer.invoke('escucha', !!si), info: () => ipcRenderer.invoke('info'),
  musica: (b) => ipcRenderer.invoke('musica', b), inicio: (si) => ipcRenderer.invoke('inicio', !!si), reiniciar: () => ipcRenderer.invoke('reiniciar'), apagar: () => ipcRenderer.invoke('apagar')
});
