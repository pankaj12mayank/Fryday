# Fryday native desktop shells

Fryday ships as an installable **PWA** first (Windows, macOS, Android) and includes a thin **Electron** desktop shell for Windows that loads the same deployment:

| Shell | Platforms | Folder | Output |
|---|---|---|---|
| Electron | Windows 10/11 | `native/desktop` | `Fryday-Setup-Windows.exe` |

Mobile and macOS use the PWA: open Fryday in the browser and choose **Install app** / **Add to Home screen** from the login page dialog or the browser menu. No separate package is required.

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

### macOS

Use the PWA: open Fryday in Safari or Chrome on macOS and choose **Install app** from the login page dialog or the browser menu.

### Android

No native Android build is needed. Fryday installs on Android as a PWA:

1. Open the Fryday deployment in Chrome on Android.
2. Tap **Download or install app** on the login page, then **Install now**, or use Chrome's **Install app** menu.
3. Sign in once; the app shell and recent views stay available offline.

## Code signing

The Windows installer is signed when a certificate is provided. electron-builder reads:

```powershell
$env:CSC_LINK = "C:\path\to\certificate.pfx"   # or a base64 value / URL
$env:CSC_KEY_PASSWORD = "certificate-password"
npm run dist:win
```

In CI, add `CSC_LINK` and `CSC_KEY_PASSWORD` as repository secrets. Without a certificate the build is still produced but unsigned, and Windows SmartScreen may warn on first launch. The app icon comes from `native/desktop/assets/icon.ico`, generated from the Fryday logo.

## CI

`.github/workflows/native-build.yml` builds the Windows desktop package and publishes it to the GitHub release for tags like `v1.1.0`. Set a repository secret `FRYDAY_URL` before running the workflow; add `CSC_LINK` / `CSC_KEY_PASSWORD` to sign it.

The download dialog checks `/api/app/downloads`; unpublished platforms show as unavailable instead of linking to a missing file.
