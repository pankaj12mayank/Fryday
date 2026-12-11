"use strict";

const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("frydayDesktop", {
  isDesktop: true,
  platform: process.platform,
  setServerUrl: (url) => ipcRenderer.invoke("fryday:set-server", url),
  getServerUrl: () => ipcRenderer.invoke("fryday:current-server"),
  reload: () => ipcRenderer.invoke("fryday:reload"),
});
