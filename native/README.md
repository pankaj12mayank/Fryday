# Fryday native desktop shells

Fryday ships as an installable **PWA** first (Windows, macOS, Android) and includes a thin **Electron** desktop shell that loads the same deployment:

| Shell | Platforms | Folder | Output |
|---|---|---|---|
| Electron | Windows 10/11, macOS | `native/desktop` | `Fryday-Setup-Windows.exe`, `Fryday-macOS.dmg` |

Mobile uses the PWA: open Fryday in Chrome/Safari on Android or iOS and choose **Install app** / **Add to Home screen** from the login page dialog or the browser menu. No separate mobile package is required.

All shells load the deployed web workspace, so permissions, API validation, audit logging and the offline service worker stay identical to the browser app. The login page exposes **Download or install app**; it offers the browser install prompt and links native desktop packages when they are published under `app/static/downloads/`.

## Configure the server URL

The desktop and mobile builds must point at the deployment that serves Fryday.

```powershell
$env:FRYDAY_URL = "https://fryday.company.com"
```

The URL is baked into the desktop `config.json` at build time. Desktop users can also change the URL from the built-in reconnect screen if the server moves.

## Build locally

### Windows desktop

```powershell
cd native/desktop
npm install
$env:FRYDAY_URL = "https://fryday.company.com"
npm run dist:win
```

Artifacts land in `native/desktop/release/`. Copy the installer to `app/static/downloads/Fryday-Setup-Windows.exe` so the login download dialog can serve it.

### macOS desktop

Run on macOS:

```bash
cd native/desktop
npm install
FRYDAY_URL=https://fryday.company.com npm run dist:mac
```

Copy `Fryday-macOS.dmg` to `app/static/downloads/`.

### Android

No native Android build is needed. Fryday installs on Android as a PWA:

1. Open the Fryday deployment in Chrome on Android.
2. Tap **Download or install app** on the login page, then **Install now**, or use Chrome's **Install app** menu.
3. Sign in once; the app shell and recent views stay available offline.

## CI

`.github/workflows/native-build.yml` builds Windows and macOS desktop packages and publishes them to the GitHub release for tags like `v1.0.0`. Set a repository secret `FRYDAY_URL` before running the workflow.

The download dialog checks `/api/app/downloads`; unpublished platforms show as unavailable instead of linking to a missing file.
