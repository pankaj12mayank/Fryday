"use strict";

const { app, BrowserWindow, ipcMain, shell } = require("electron");
const fs = require("node:fs");
const path = require("node:path");

const DEFAULT_URL = "http://localhost:8000";
let mainWindow = null;
let serverUrl = DEFAULT_URL;

function normalizeUrl(value) {
  const clean = String(value || "").trim().replace(/\/+$/, "");
  if (!/^https?:\/\/[^\s]+$/i.test(clean)) return null;
  try {
    const parsed = new URL(clean);
    if (!["http:", "https:"].includes(parsed.protocol)) return null;
    return parsed.href.replace(/\/+$/, "");
  } catch {
    return null;
  }
}

function sameServerOrigin(url) {
  try {
    return new URL(url).origin === new URL(serverUrl).origin;
  } catch {
    return false;
  }
}

function readServerUrl() {
  const fromEnv = normalizeUrl(process.env.FRYDAY_URL);
  if (fromEnv) return fromEnv;
  try {
    const bundled = JSON.parse(fs.readFileSync(path.join(__dirname, "config.json"), "utf8"));
    const normalized = normalizeUrl(bundled.server_url);
    if (normalized) return normalized;
  } catch {
    // fall through
  }
  try {
    const stored = fs.readFileSync(path.join(app.getPath("userData"), "server-url.txt"), "utf8");
    const normalized = normalizeUrl(stored);
    if (normalized) return normalized;
  } catch {
    // fall through
  }
  return DEFAULT_URL;
}

function saveServerUrl(url) {
  const clean = normalizeUrl(url);
  if (!clean) return false;
  fs.mkdirSync(app.getPath("userData"), { recursive: true });
  fs.writeFileSync(path.join(app.getPath("userData"), "server-url.txt"), clean, "utf8");
  serverUrl = clean;
  return true;
}

function showOffline() {
  if (!mainWindow) return;
  mainWindow.loadFile(path.join(__dirname, "offline.html"));
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 920,
    minWidth: 1024,
    minHeight: 700,
    backgroundColor: "#0f1115",
    title: "Fryday",
    show: false,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      spellcheck: false,
    },
  });

  mainWindow.once("ready-to-show", () => mainWindow.show());
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith("http:") || url.startsWith("https:")) shell.openExternal(url);
    return { action: "deny" };
  });
  mainWindow.webContents.on("will-navigate", (event, url) => {
    if (!sameServerOrigin(url)) {
      event.preventDefault();
      if (url.startsWith("http:") || url.startsWith("https:")) shell.openExternal(url);
    }
  });
  mainWindow.webContents.on("did-fail-load", (_event, code, description, url, isMainFrame) => {
    if (isMainFrame && !url.startsWith("file:") && code !== -3) showOffline();
  });

  mainWindow.loadURL(serverUrl);
}

app.whenReady().then(() => {
  serverUrl = readServerUrl();
  createWindow();
  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") app.quit();
});

ipcMain.handle("fryday:set-server", (_event, url) => {
  if (!saveServerUrl(url)) return { ok: false, message: "Enter a valid http(s) server URL." };
  if (mainWindow) mainWindow.loadURL(serverUrl);
  return { ok: true };
});

ipcMain.handle("fryday:current-server", () => serverUrl);
ipcMain.handle("fryday:reload", () => {
  if (mainWindow) mainWindow.loadURL(serverUrl);
});
