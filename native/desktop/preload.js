"use strict";

const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("frydayDesktop", {
  isDesktop: true,
  platform: process.platform,
  workspaceState: () => ipcRenderer.invoke("fryday:workspace-state"),
  discover: () => ipcRenderer.invoke("fryday:discover"),
  open: () => ipcRenderer.invoke("fryday:open"),
  setServerUrl: (url) => ipcRenderer.invoke("fryday:set-server", url),
  reload: () => ipcRenderer.invoke("fryday:reload"),
  quit: () => ipcRenderer.invoke("fryday:quit"),
});
