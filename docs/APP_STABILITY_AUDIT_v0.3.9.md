# v0.3.9 Reliability Audit — Source Findings and Validation

## Reported failure

The v0.3.8 **Find and recover old videos** action displayed *Reference Manager connection unavailable* on the user's Windows machine. The actual failure mode of that installation cannot be proved without its local launcher/service logs. Earlier tests used small directories and a short offline media fixture; those tests did not exercise large real Downloads trees or Windows file locks.

## Confirmed code-level hazards addressed

- `GET /api/recovery/sources` used to walk up to 18,000 folders synchronously, with potentially slow disk/network-backed directory entries. Replaced with an explicit background scan and instant status endpoint, with a folder/time budget.
- The recovery import copied videos under `BEGIN IMMEDIATE`. Replaced with copy-and-checksum **before** DB write transaction.
- The recovery scanner/source snapshot used `with sqlite3.connect(...)`, which manages a transaction but **does not close the connection**. Converted to explicit `contextlib.closing` for reliable Windows file release.
- A failure after DB commit could reach a file cleanup handler. Now committed media is never deleted because of a later progress/cleanup error.
- Media and recovery competed for one worker. They now use separate bounded queues.
- A stale browser heartbeat / detached Edge process could contribute to premature shutdown. Shutdown now requires a confirmed closing signal and absent app window (except a failed browser startup).
- If the local server is unavailable, a standalone Python recovery command requires no HTTP service and can restore the old library from familiar user folders.
- Recovery actions have bounded persistent error logs; diagnostics can be collected without exposing research notes or video content.

## Test matrix

- HTTP API: health, references, jobs and updater respond while a simulated slow recovery scan is paused.
- SQLite: other writes remain responsive during simulated slow video copy; integrity and foreign-key checks after recovery.
- Failure injection: simulated disk write failure rolls back records and removes newly staged media only.
- Interrupted operation: cancellation before commit produces no partial recovered records; original source unchanged.
- Committed media: callback failure after commit cannot remove restored files.
- Recovery: same video imported twice is deduplicated, zero-byte destination repaired without overwriting older file; source SHA-256 unchanged.
- Offline mode: a Python subprocess recovers old media and bookmarks without any HTTP server.
- Chromium: small-window dark UI, URL-only download form, real local API with offline media fixture, library discovery and restored video visible.
- Windows binaries: cross-compile, inspect 64-bit PE, icon resource, validate release manifest, simulate upgrade from an older folder and check old database/media unchanged.

## Verification boundaries

No access to the user's installed Windows file system, Edge runtime, browser profile, or live YouTube download responses is available in this build environment. A local first-run Windows test is required before marking those experiences verified. If connection failures recur, collect `desktop-launcher.log`, `service-errors.log` and a `health-report-*.json` from the permanent Research Library without deleting or merging existing libraries by hand.

## Project isolation

All operations are scoped to user application folders and the explicit Research Library. No Unreal project files are imported, indexed, updated, or touched. The game receives only manually exported, schema-versioned JSON when deliberately requested.
