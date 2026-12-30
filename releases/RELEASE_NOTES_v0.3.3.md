# v0.3.3 — Update connection status and browser lifecycle

Fixes: an unavailable local updater service now displays a helpful neutral dialog with Retry, not duplicate red `Failed to fetch` toasts. A connected updater reports whether a release ZIP has been staged, without confusing that with online latest-version status (no release feed is configured). The Windows launcher now uses a unique browser profile per launch to avoid Edge/Chrome process reuse prematurely stopping the backend while leaving a stale app window visible.

Preserved: local video research and YouTube workflows, SQLite library and media, icon, smaller startup window, updater safeguards, manual versioned JSON exports, independent Unreal project.

Verification: Python, JavaScript UI tests, Go unit tests, Windows-target cross-compilation, manifest validation, and disposable-library update testing. Real Windows window lifecycle and update behavior remain to be verified on a Windows PC.
