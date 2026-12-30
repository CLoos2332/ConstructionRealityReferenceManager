# v0.3.9 — Background library discovery and recovery integrity repair

- Background discovery and live progress prevent synchronous scan from blocking the UI.
- Media copies/checksums outside write transactions; separate recovery workers.
- Explicit closing of all recovery/source SQLite connections.
- Improved rollback handling and safe zero-byte file restoration.
- Independent offline video recovery and diagnostic commands.
- Launcher requires authenticated closing, not old heartbeat timeouts.
- No changes to the versioned game JSON contract, pool game, dark UI theme, or YouTube download UI.
