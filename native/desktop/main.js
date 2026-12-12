"use strict";

const { app, BrowserWindow, clipboard, dialog, ipcMain, Menu, screen, session, shell } = require("electron");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const qrcode = require("qrcode-generator");

const DEFAULT_URL = "http://localhost:8080";
const HEALTH_PATH = "/api/health";
const PROBE_TIMEOUT_MS = 1800;
const WINDOW_STATE_FILE = "window-state.json";
const CONNECTIVITY_INTERVAL_MS = 25000;

// Where a Fryday server commonly runs on the same machine.
const LOCAL_URLS = [
  "http://localhost:8080",
  "http://127.0.0.1:8080",
  "http://localhost:8000",
  "http://127.0.0.1:8000",
];

let mainWindow = null;
let serverUrl = null;
let intendedUrl = null;
let lastDiscovery = { url: null, candidates: [], at: null };
let saveStateTimer = null;
let connectivityTimer = null;
let updateChecked = false;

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

function isLocalUrl(url) {
  try {
    const host = new URL(url).hostname;
    return host === "localhost" || host === "127.0.0.1" || host === "::1";
  } catch {
    return false;
  }
}

function sameServerOrigin(url) {
  try {
    return new URL(url).origin === new URL(serverUrl).origin;
  } catch {
    return false;
  }
}

function storedUrl() {
  try {
    const stored = fs.readFileSync(path.join(app.getPath("userData"), "server-url.txt"), "utf8");
    return normalizeUrl(stored);
  } catch {
    return null;
  }
}

function bundledConfig() {
  try {
    return JSON.parse(fs.readFileSync(path.join(__dirname, "config.json"), "utf8"));
  } catch {
    return {};
  }
}

function bundledUrl() {
  return normalizeUrl(bundledConfig().server_url);
}

function saveServerUrl(url) {
  const clean = normalizeUrl(url);
  if (!clean) return false;
  if (storedUrl() === clean) {
    serverUrl = clean;
    return true;
  }
  fs.mkdirSync(app.getPath("userData"), { recursive: true });
  fs.writeFileSync(path.join(app.getPath("userData"), "server-url.txt"), clean, "utf8");
  serverUrl = clean;
  return true;
}

function candidateUrls() {
  const list = [];
  const add = (url) => {
    if (url && !list.includes(url)) list.push(url);
  };
  add(storedUrl());
  add(normalizeUrl(process.env.FRYDAY_URL));
  const baked = bundledUrl();
  add(baked);
  // Only look around this computer when the app is not pinned to a remote workspace.
  if (!baked || isLocalUrl(baked)) {
    for (const url of LOCAL_URLS) add(url);
  }
  return list;
}

async function probe(url) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), PROBE_TIMEOUT_MS);
  try {
    const response = await fetch(`${url}${HEALTH_PATH}`, {
      signal: controller.signal,
      cache: "no-store",
      redirect: "follow",
    });
    return response.ok;
  } catch {
    return false;
  } finally {
    clearTimeout(timer);
  }
}

function lanUrls() {
  if (!serverUrl || !isLocalUrl(serverUrl)) return [];
  let scheme = "http";
  let port = "";
  try {
    const parsed = new URL(serverUrl);
    scheme = parsed.protocol.replace(":", "") || "http";
    port = parsed.port ? `:${parsed.port}` : "";
  } catch {
    return [];
  }
  // Virtual adapters (WSL, Hyper-V, VirtualBox…) are not reachable from the
  // team's devices, so prefer real network interfaces.
  const virtualAdapter = /(vethernet|wsl|virtualbox|vmware|hyper-?v|docker|loopback|bluetooth)/i;
  const rank = (ip) => {
    if (ip.startsWith("192.168.")) return 0;
    if (ip.startsWith("10.")) return 1;
    if (/^172\.(1[6-9]|2\d|3[01])\./.test(ip)) return 2;
    return 3;
  };
  const real = [];
  const all = [];
  for (const [name, addresses] of Object.entries(os.networkInterfaces())) {
    for (const address of addresses || []) {
      if (address.family !== "IPv4" || address.internal) continue;
      all.push(address.address);
      if (!virtualAdapter.test(name)) real.push(address.address);
    }
  }
  const pool = real.length ? real : all;
  return [...new Set(pool)].sort((a, b) => rank(a) - rank(b)).map((ip) => `${scheme}://${ip}${port}`);
}

function qrSvg(text) {
  if (!text) return "";
  try {
    const qr = qrcode(0, "M");
    qr.addData(text);
    qr.make();
    return qr.createSvgTag({ cellSize: 4, margin: 2, scalable: true });
  } catch {
    return "";
  }
}

function addressInfo() {
  const lan = lanUrls();
  return { url: serverUrl, lan_urls: lan, qr_svg: qrSvg(lan[0] || "") };
}

async function findWorkspace() {
  const candidates = candidateUrls();
  const results = await Promise.all(
    candidates.map(async (url) => ({ url, ok: await probe(url) })),
  );
  const found = results.find((result) => result.ok);
  lastDiscovery = { url: found ? found.url : null, candidates, at: Date.now() };
  if (found) serverUrl = found.url;
  return { url: found ? found.url : null, candidates, ...addressInfo() };
}

function setupPagePath() {
  return path.join(__dirname, "offline.html");
}

function showSetup() {
  if (!mainWindow) return;
  mainWindow.loadFile(setupPagePath());
  mainWindow.setTitle("Fryday · Connect workspace");
}

function showWorkspace() {
  if (!mainWindow || !serverUrl) return;
  // Only this explicitly chosen URL is ever persisted; redirect targets are not.
  intendedUrl = serverUrl;
  mainWindow.loadURL(serverUrl);
  mainWindow.setTitle("Fryday");
}

function isTrustedSender(event) {
  try {
    const frameUrl = event.senderFrame?.url || "";
    if (frameUrl.startsWith("file:")) return frameUrl.includes("offline.html");
    if (!serverUrl) return false;
    return new URL(frameUrl).origin === new URL(serverUrl).origin;
  } catch {
    return false;
  }
}

function trustedHandler(handler) {
  return (event, ...args) => {
    if (!isTrustedSender(event)) throw new Error("Untrusted IPC sender.");
    return handler(event, ...args);
  };
}

function windowStatePath() {
  return path.join(app.getPath("userData"), WINDOW_STATE_FILE);
}

function readWindowState() {
  try {
    const state = JSON.parse(fs.readFileSync(windowStatePath(), "utf8"));
    return state && typeof state === "object" ? state : {};
  } catch {
    return {};
  }
}

function persistWindowState() {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  try {
    const bounds = mainWindow.getNormalBounds();
    fs.mkdirSync(app.getPath("userData"), { recursive: true });
    fs.writeFileSync(
      windowStatePath(),
      JSON.stringify({ ...bounds, maximized: mainWindow.isMaximized() }),
      "utf8",
    );
  } catch {
    // Window state is a convenience; never block the app on it.
  }
}

function scheduleWindowStateSave() {
  clearTimeout(saveStateTimer);
  saveStateTimer = setTimeout(persistWindowState, 400);
}

async function refreshConnectivity() {
  if (!mainWindow || mainWindow.isDestroyed() || !serverUrl) return;
  if (!/^https?:/i.test(mainWindow.webContents.getURL())) return;
  const up = await probe(serverUrl);
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.setTitle(up ? "Fryday" : "Fryday · Offline");
  }
}

function startConnectivityWatch() {
  clearInterval(connectivityTimer);
  connectivityTimer = setInterval(refreshConnectivity, CONNECTIVITY_INTERVAL_MS);
  setTimeout(refreshConnectivity, 1200);
}

function syncNow() {
  if (!mainWindow || !/^https?:/i.test(mainWindow.webContents.getURL())) return;
  // The web workspace flushes its offline queue on the browser "online" event.
  mainWindow.webContents.executeJavaScript("window.dispatchEvent(new Event('online')); true").catch(() => {});
}

function parseVersion(value) {
  return String(value || "")
    .replace(/^v/i, "")
    .split(/[.+-]/)
    .map((part) => parseInt(part, 10) || 0);
}

function isNewerVersion(remote, current) {
  const a = parseVersion(remote);
  const b = parseVersion(current);
  for (let i = 0; i < Math.max(a.length, b.length); i += 1) {
    if ((a[i] || 0) > (b[i] || 0)) return true;
    if ((a[i] || 0) < (b[i] || 0)) return false;
  }
  return false;
}

async function checkForUpdate(force = false) {
  if (updateChecked && !force) return;
  updateChecked = true;
  if (!serverUrl) return;
  try {
    const res = await fetch(`${serverUrl}/api/app/downloads`, { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    const win = data.platforms?.windows;
    if (!win?.available) {
      if (force) {
        await dialog.showMessageBox(mainWindow, {
          type: "info",
          title: "Fryday update",
          message: "No Windows package is published on this workspace yet.",
          buttons: ["OK"],
        });
      }
      return;
    }
    if (!isNewerVersion(win.version, app.getVersion())) {
      if (force) {
        await dialog.showMessageBox(mainWindow, {
          type: "info",
          title: "Fryday update",
          message: `You are running the latest Fryday app (${app.getVersion()}).`,
          buttons: ["OK"],
        });
      }
      return;
    }
    const choice = dialog.showMessageBoxSync(mainWindow, {
      type: "info",
      buttons: ["Download update", "Later"],
      defaultId: 0,
      cancelId: 1,
      title: "Fryday update",
      message: `A newer Fryday app is available (${app.getVersion()} → ${win.version}).`,
      detail:
        "Your workspace data stays on the server. Downloading the new installer only updates this app.",
    });
    if (choice === 0) shell.openExternal(`${serverUrl}${win.url}`);
  } catch {
    if (force) {
      await dialog.showMessageBox(mainWindow, {
        type: "warning",
        title: "Fryday update",
        message: "Could not check for updates while the workspace is unreachable.",
        buttons: ["OK"],
      });
    }
  }
}

function buildMenu() {
  const template = [
    {
      label: "Workspace",
      submenu: [
        { label: "Change workspace…", click: () => showSetup() },
        { label: "Reconnect", click: () => showWorkspace() },
        {
          label: "Copy workspace address",
          click: () => {
            if (serverUrl) clipboard.writeText(serverUrl);
          },
        },
        { label: "Sync now", click: () => syncNow() },
        { type: "separator" },
        { label: "Check for updates…", click: () => checkForUpdate(true) },
        { type: "separator" },
        { role: "quit" },
      ],
    },
    { role: "viewMenu" },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

function createWindow() {
  const state = readWindowState();
  const width = Math.max(1024, Number(state.width) || 1440);
  const height = Math.max(700, Number(state.height) || 920);
  let x = Number.isFinite(state.x) ? state.x : undefined;
  let y = Number.isFinite(state.y) ? state.y : undefined;
  if (x !== undefined && y !== undefined) {
    // A monitor may have been disconnected since the bounds were saved.
    const visible = screen.getAllDisplays().some(({ workArea }) => {
      return x + width > workArea.x + 80 && x < workArea.x + workArea.width - 80 && y + height > workArea.y + 80 && y < workArea.y + workArea.height - 80;
    });
    if (!visible) {
      x = undefined;
      y = undefined;
    }
  }
  mainWindow = new BrowserWindow({
    width,
    height,
    x,
    y,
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

  if (state.maximized) mainWindow.maximize();
  mainWindow.once("ready-to-show", () => mainWindow.show());
  mainWindow.on("resize", scheduleWindowStateSave);
  mainWindow.on("move", scheduleWindowStateSave);
  mainWindow.on("close", persistWindowState);
  mainWindow.on("closed", () => {
    mainWindow = null;
  });
  // The shell owns the window title so it can show connection state.
  mainWindow.on("page-title-updated", (event) => event.preventDefault());

  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith("http:") || url.startsWith("https:")) shell.openExternal(url);
    return { action: "deny" };
  });
  const guardNavigation = (event, url) => {
    if (sameServerOrigin(url)) return;
    event.preventDefault();
    if (url.startsWith("http:") || url.startsWith("https:")) shell.openExternal(url);
  };
  mainWindow.webContents.on("will-navigate", guardNavigation);
  // Server-side redirects bypass will-navigate; keep the workspace pinned.
  mainWindow.webContents.on("will-redirect", guardNavigation);
  mainWindow.webContents.on("did-finish-load", () => {
    const current = mainWindow ? mainWindow.webContents.getURL() : "";
    if (/^https?:/i.test(current)) {
      startConnectivityWatch();
      setTimeout(() => checkForUpdate(false), 10000);
    }
  });
  mainWindow.webContents.on("did-fail-load", (_event, code, _description, url, isMainFrame) => {
    if (isMainFrame && !url.startsWith("file:") && code !== -3) showSetup();
  });

  return mainWindow;
}

async function boot() {
  buildMenu();
  createWindow();

  // Prefer the last workspace: even when the server is unreachable, the Fryday
  // service worker can serve the cached app shell so queued work stays usable.
  const saved = storedUrl();
  if (saved) {
    serverUrl = saved;
    showWorkspace();
    return;
  }

  const found = await findWorkspace();
  if (found.url) {
    saveServerUrl(found.url);
    showWorkspace();
  } else {
    serverUrl = candidateUrls()[0] || DEFAULT_URL;
    showSetup();
  }
}

const gotSingleInstanceLock = app.requestSingleInstanceLock();
if (!gotSingleInstanceLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (!mainWindow) return;
    if (mainWindow.isMinimized()) mainWindow.restore();
    mainWindow.focus();
  });

  app.whenReady().then(async () => {
    // The workspace needs clipboard writes and notifications; everything else
    // (camera, microphone, geolocation, …) is denied by default.
    const allowedPermissions = new Set(["notifications", "clipboard-sanitized-write"]);
    session.defaultSession.setPermissionRequestHandler((_wc, permission, callback) => {
      callback(allowedPermissions.has(permission));
    });
    session.defaultSession.setPermissionCheckHandler((_wc, permission) => allowedPermissions.has(permission));

    // Drop the HTTP cache so a redeployed workspace UI is never served stale.
    // Service-worker caches are separate and keep the app usable offline.
    await session.defaultSession.clearCache().catch(() => {});
    boot();
    app.on("activate", () => {
      if (BrowserWindow.getAllWindows().length === 0) boot();
    });
  });

  app.on("window-all-closed", () => {
    if (process.platform !== "darwin") app.quit();
  });
}

ipcMain.handle(
  "fryday:workspace-state",
  trustedHandler(() => ({
    current: serverUrl,
    saved: storedUrl(),
    baked: bundledUrl(),
    candidates: candidateUrls(),
    reachable: Boolean(lastDiscovery.url),
    ...addressInfo(),
  })),
);

ipcMain.handle(
  "fryday:discover",
  trustedHandler(async () => {
    const result = await findWorkspace();
    if (result.url) saveServerUrl(result.url);
    return result;
  }),
);

ipcMain.handle(
  "fryday:open",
  trustedHandler(() => {
    showWorkspace();
    return true;
  }),
);

ipcMain.handle(
  "fryday:copy-address",
  trustedHandler(() => {
    if (!serverUrl) return false;
    clipboard.writeText(serverUrl);
    return true;
  }),
);

ipcMain.handle(
  "fryday:set-server",
  trustedHandler(async (_event, url) => {
    const clean = normalizeUrl(url);
    if (!clean) return { ok: false, message: "Enter a valid http(s) workspace address." };
    if (!(await probe(clean))) {
      return {
        ok: false,
        message: `Could not reach ${clean}. Check the address and that the workspace server is running.`,
      };
    }
    saveServerUrl(clean);
    showWorkspace();
    return { ok: true };
  }),
);

ipcMain.handle(
  "fryday:reload",
  trustedHandler(() => {
    showWorkspace();
  }),
);

ipcMain.handle(
  "fryday:quit",
  trustedHandler(() => {
    app.quit();
  }),
);
