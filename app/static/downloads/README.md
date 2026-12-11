# Native packages

Published desktop packages are served from this directory and discovered through
`GET /api/app/downloads`.

Expected filenames:

- `Fryday-Setup-Windows.exe`
- `Fryday-macOS.dmg`

Mobile (Android/iOS) uses the installable PWA and needs no package here. Build
instructions live in [`native/README.md`](../../../native/README.md). The PWA install path
works without any file in this directory.
