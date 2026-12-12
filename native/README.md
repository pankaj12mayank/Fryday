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

The URL is baked into the desktop `config.json` at build time. On launch the desktop app:

1. uses the workspace URL saved by the user, if any;
2. probes the baked URL and, when it is local or unset, the usual local addresses
   (`http://localhost:8080`, `http://127.0.0.1:8080`, then ports `8000`);
3. opens the first healthy workspace directly, so users normally never see a server field.

If no workspace answers, the app shows a setup screen with **Search again** and an optional
**Connect to a team workspace** field. Once connected, **Workspace → Change workspace…** reopens it.
Everyone on a team connects to the same workspace address so accounts, data and audit history stay in sync.

On later launches the desktop app opens the last workspace directly, even when the server is
unreachable: the Fryday service worker serves the cached app shell, cached reads stay available and
queued operational updates sync when the connection returns. The setup screen retries the search
automatically, so a server that starts a moment later is picked up without restarting the app.

When a workspace runs on this computer, the setup screen also shows the LAN address and a QR code
that team members can use to join from their own devices. The window title shows the connection
state, **Workspace → Sync now** flushes queued changes, and the app offers an update when the
server publishes a newer Windows installer.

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

### SignPath (free for open source)

The release workflow can also sign through [SignPath](https://signpath.io) after a `v*` tag push. This repo is MIT, so the [SignPath Foundation](https://signpath.org) can provide signing for free once the project is approved (apply on their site first).

Configure in GitHub → Settings → Secrets and variables → Actions:

| Kind | Name | Purpose |
|---|---|---|
| Variable | `SIGNPATH_ORGANIZATION_ID` | Your SignPath organization ID |
| Variable | `SIGNPATH_PROJECT_SLUG` | SignPath project for Fryday |
| Variable | `SIGNPATH_SIGNING_POLICY_SLUG` | Release signing policy |
| Variable | `SIGNPATH_ARTIFACT_CONFIGURATION_SLUG` | Artifact config targeting `Fryday-Setup-Windows.exe` |
| Secret | `SIGNPATH_API_TOKEN` | SignPath REST API token |

When `SIGNPATH_ORGANIZATION_ID` is set, the signed installer replaces the unsigned one in the GitHub release. Use either SignPath or `CSC_LINK`, not both for the same build.

## CI

`.github/workflows/native-build.yml` builds the Windows desktop package and publishes it to the GitHub release for tags like `v1.4.0`. Set a repository secret `FRYDAY_URL` before running the workflow; add `CSC_LINK` / `CSC_KEY_PASSWORD` or the SignPath settings to sign it.

The download dialog checks `/api/app/downloads`; unpublished platforms show as unavailable instead of linking to a missing file.
