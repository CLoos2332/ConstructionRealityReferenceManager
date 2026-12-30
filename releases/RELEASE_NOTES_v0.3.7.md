# v0.3.7 — Self-contained recovery for stranded v0.3.4 installations

- Added a native offline repair executable that can update an existing installation even if its Python backend is unreachable.
- Standalone recovery EXE includes the actual verified v0.3.7 release ZIP; no manual extraction or running server is needed to upgrade.
- Original desktop shortcut is used to locate the old installation; user confirmation is required. Fallback native file picker is provided.
- Uses the existing SHA-256 manifest verifier, code backups, and rollback; also makes an extra research database backup without replacing original data.
- Added a generic `CRRM Offline Repair.exe` to the app package for all future emergencies.
- Launch supervisor no longer treats a visible window as closed because Edge detached or Windows resumed from sleep.
- Unexpected backend termination triggers a bounded restart on the same loopback port and same session token.
- Preserves dark mode, quarter-screen default size, YouTube video-only workflow, and all game JSON exports.

An unsigned GUI executable cross-compiled outside Windows cannot be claimed verified on the user's actual desktop until the user runs it.
