# v0.4.0 reliability and failure-injection audit

## Evidence versus assumptions

User report: during a second video addition, the Research Manager local service became unreachable and an active download stopped. The screenshot establishes local service loss, **not the precise crash trigger**. No actual Windows process logs were provided. Previous repeated patching changed browser/launch behavior but did not isolate network/downloader work. The exact root cause on that PC remains unverified.

## Changes and protected invariants

1. Network acquisition now runs in a **subprocess**, not inside the HTTP service. Worker stdout is bounded structured messages, stderr goes to per-job local log. A child crash becomes a failed download job; SQLite and HTTP remain in the parent process.
2. yt-dlp's native `.part` and `.ytdl` resumable files survive failed/cancelled/stopped jobs. Downloads have stable video-specific staging names. Existing v0.3.x job-specific partials migrate without overwriting. Explicit cancellation leaves parts intact but does not trigger automatic re-download.
3. On server start, active jobs from a previous crash are marked interrupted and requeued. Finished videos are not re-downloaded if the database already points to a valid media file.
4. A completion marker is atomically written after the download and checksum, before notifying the parent. On restart, the marker's file length and SHA-256 must match before a reference is marked downloaded. The marker is removed after the SQLite update.
5. A completed video remains complete if FFmpeg preview generation fails; errors are logged separately.
6. The new offline update helper selects the same permanent library path as the launcher for backups. Older sibling folders are not overwritten.

## Tests (offline)

- Child process terminates abruptly (`os._exit`), while partial files and SQLite remain intact.
- Child lies about successful download: absent/empty files and inconsistent checksums are rejected.
- Cancellation terminates a stalled child quickly and retains old partials.
- Retry uses same staging folder; previously written `.part` file is observable to the next attempt; successful promotion cleans temporary files.
- A queued second video does not interrupt the first; health responds while first worker is deliberately paused; database `PRAGMA integrity_check` remains OK.
- Server restarts with an old processing job: prior accepted URL is requeued, reference remains intact.
- Server crash after video promotion but before DB commit: completion journal attaches existing file on restart without another network call.
- Legacy v0.3.x incomplete job folder is migrated without overwriting or deleting unrelated files.
- Thumbnail failure after completed video does not overwrite the successful download state.
- Prior v0.3.9 regression suite also covers library recovery, SQLite rollback, HTTP authorization, update staging/rollback, and JSON export.

## Mandatory Windows gates before claiming a fully working release

- Verify actual Windows `.exe` launch, min/restore/sleep/resume, closing with an active download.
- Start a permitted real YouTube download, deliberately disconnect network, restore connection, retry, and verify the `.part` continues without restarting from zero when supported by the video format.
- Paste another video URL during an active download; the first continues, second remains queued, UI/Update/Recovery/Library respond without a connection error.
- Simulate abrupt Python service process death while video is active; verify Windows launcher restart, child cleanup, automatic requeue, and restored frames/bookmarks.
- Check `%LOCALAPPDATA%\ConstructionRealityReferenceManager\Research Library\logs\desktop-launcher.log`, `service-errors.log`, and the `download-<jobid>.log` for any failure. No private media is sent anywhere.
- Confirm in-app and offline upgrades preserve every saved database/video byte and the chosen permanent library.

**No direct access to** `C:\UnrealProjects\PoolConstructionSimulator` **is used or permitted.**
