# Construction Reality Reference Manager — Windows Desktop v0.3.0

**New:** A real cross-compiled Windows x64 **GUI-subsystem `.exe`** launcher, Windows application icon embedded in the executable, and a one-click desktop shortcut generator. Reuses existing video-first interface and Python/SQLite storage without Unreal interaction.

**Startup:** silent Python backend (Python 3.11+ required for distributed ZIP), dedicated Edge/Chrome app-mode window, bounded startup health-check, one-instance-per-library lock, user-profile application data directory, durable diagnostic log, authenticated loopback shutdown when the window closes. Backend can optionally be replaced with a fully bundled PyInstaller binary by the included Windows GitHub Actions job.

**Preservation:** old research must be copied rather than moved to the new folder; existing `Research Library` beside EXE takes priority over fresh `%LOCALAPPDATA%` library. No original photos/notes deleted. No direct Unreal project reads or writes.

**Verification performed here:** 17 Python tests (HTTP, SQLite, data integrity, video download simulator, permission checks, secure shutdown), 7 JavaScript UI view templates, Go desktop logic tests, Windows x64 PE32+ executable format, resource section metadata and ICO/icon payload. A live native Windows app launch, Desktop shortcut test and live YouTube download are **not yet verified**.

**Security:** neither the new `.exe` nor ZIP is signed. Downloads require express permission; downloader tooling only starts on user action. Keep extracted binaries together in a writable Documents folder. Do not place any files inside `C:\UnrealProjects\PoolConstructionSimulator`.
