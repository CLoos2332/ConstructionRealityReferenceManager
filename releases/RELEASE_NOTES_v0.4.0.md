# v0.4.0 — Isolated, recoverable video downloads

Changes: downloader moved into a separate child process; incomplete video fragments retained for retry; automatic requeue of interrupted authorized jobs after backend restart; recovery of legacy job-scoped partials; completed-media crash journal; checksum and size validation before SQLite completion; noncritical thumbnail failure no longer marks a video as failed; download logs preserved; stable offline updater backup location aligned with main launcher.

Unchanged: dark interface, quarter-screen startup window, in-app Update and offline recovery helper, user's original research database/video files, versioned JSON export, separate Unreal project boundary.

Windows GUI, live YouTube access, and user-specific downloads require verification on a Windows test environment. Do not report them as successful from offline fixtures.
