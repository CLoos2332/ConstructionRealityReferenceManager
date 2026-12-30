# Construction Reality Reference Manager — v0.4.3 Source Integrated

**Code status:** PR #2 merged into main on December 30, 2026. Windows-hosted CI passed 78 Python regressions, Go launcher/updater tests, JavaScript UI checks, a disposable live backend startup, Windows x64 builds, archive validation, and a real-ZIP upgrade preserving sample research files.

**Distribution status:** There is **no official signed GitHub Release yet**. The app on the user's computer has not been upgraded. The signed-only release pipeline is prepared, but trusted publisher credentials and final on-device testing remain external requirements. The successful CI build is not proof of SmartScreen trust or a complete desktop install.

**Not a published Windows release.** This source combines v0.4.3 launch-time update checks and Game UI Research; both are merged into the same repository. Production distribution still requires a trusted publisher signature, owner approval, and native Windows verification. **Do not upload your personal Research Library or private media.**

## Game UI Research (merged source; release pending)

The additive Game UI Research screens and review metadata use the existing permanent Research Library. See `docs/GAME_UI_RESEARCH_DEV_REVIEW.md`; any gameplay UI reference is for study only, not a copyable production asset.

# v0.4.3 — Launch-time checks (signed distribution pending)

Opening the Desktop EXE now checks the pinned official CRRM release channel automatically **while the application opens**. If a newer release is available and verifiable, the existing updater stages it and installs it after download jobs finish, then restarts the application. If offline, no release exists, or validation fails, your installed app opens normally without any downgrade or data loss. The current release channel is **not published**, so there is currently nothing for this startup check to download. This package is unsigned and may still trigger Windows SmartScreen. See `docs/SMARTSCREEN_SIGNING_AND_LAUNCH_UPDATES.md` for the publisher-signing requirements; do not disable Windows security.

**Not production-published:** Both feature sets are integrated in source, but no signed public desktop release is available. Preserve `%LOCALAPPDATA%\ConstructionRealityReferenceManager\Research Library`. The working Windows build can only be considered verified after actual Windows launch, release download, signing, update, rollback and Research Library preservation tests.

---

# v0.4.2 — One-click automatic updates (release channel pending publication)

Click **Update** to start checking the dedicated official GitHub Release channel automatically. When a newer verified release exists, the app downloads it, verifies the GitHub-published SHA-256 digest and every archive file, makes a research database backup, waits for active video downloads to finish, then closes, installs and reopens via its existing native update helper. **No ZIP picker or manual extraction in the app.**

**Historical v0.4.2 context:** The dedicated GitHub repository has since been created, but an official signed Windows release has not been published. Until it exists, the button correctly reports that automatic updates are **unavailable**, not that the software is current. See `docs/PUBLISH_AUTOMATIC_UPDATES.md` to activate the one-time release channel. The first v0.4.1 → v0.4.2 update requires the separate offline installer because v0.4.1 has no automatic-download code.

The full stable Research Library, downloadable videos, notes, bookmarks, dark mode, smaller desktop window, and complete independence from Unreal Engine are preserved.

---

# v0.4.1 — Download controls next to progress

The **YouTube download activity** card now places Stop/Cancel, Resume or Review directly beside the download percentage. Active downloads show **Stop**, queued downloads show **Cancel**, interrupted/failed/stopped downloads show **Resume**, and completed downloads show **Review**. The progress bar stretches to available width without pushing the controls off-screen. The individual video detail dialog uses the same layout. Resume immediately queues the same video URL without requiring another modal. No downloaded files or research data are overwritten by this UI update.

This is an incremental UI update to the working v0.4.0 downloader. Use the verified release ZIP from the application's **Update** button, or the separate offline recovery installer if the Update button is not responding. Close the app before running the offline installer. Existing Research Library remains under `%LOCALAPPDATA%\ConstructionRealityReferenceManager\Research Library`; don't delete old research libraries during upgrades.

# Construction Reality Reference Manager v0.4.1 — Visible Download Controls

This is the **standalone Windows video-research application** for your Pool Construction Simulator. It remains separate from `C:\UnrealProjects\PoolConstructionSimulator`. The dark interface, quarter-screen startup window, video downloading, timestamped research notes, workers/construction catalog, and versioned JSON exports remain available.

## Previously introduced v0.4.0 protections

- **Isolated downloader process.** The local HTTP interface runs separately from the yt-dlp download process. If the child process exits/crashes, the parent stays available and records a retryable job failure. A second video can be queued without stopping the current download.
- **Resumable partial downloads.** Files under `incoming/yt-<YouTube-ID>` are retained when a transfer fails or is cancelled, rather than deleted. Existing `incoming/yt-<old-job-id>` fragments are moved to the video-specific folder when recognizable, without overwriting. If a previous release already deleted a partial fragment, it cannot be recreated.
- **Interrupted jobs resume on next app launch.** Previously accepted queued/processing YouTube downloads are requeued in the background. Explicitly cancelled jobs are not auto-restarted. Only one download runs at a time; other videos wait in the queue.
- **Crash journal for completed files.** If the child finished saving a video but the server died before updating the SQLite record, a locally verified completion marker lets a restarted service attach the saved file without downloading it again.
- **Accurate completion.** Successful video acquisition is considered complete even if optional thumbnail/frame sampling fails. Only a locally present, size- and checksum-verified file counts as successfully downloaded.
- **Crash evidence.** A failed child writes its error to the job record; child stderr is retained as `Research Library\logs\download-<jobid>.log` (local only). The existing desktop launcher/service logs remain available.
- **Stable storage and update path.** The default research library remains `%LOCALAPPDATA%\ConstructionRealityReferenceManager\Research Library`; the offline updater now selects the same stable folder for backups instead of silently switching to a sibling release folder.

**Important:** The improvements are verified by fault-injection and local API tests, not yet by a native Windows run or a live YouTube download on your PC. If the app has already removed part of a video under v0.3.9, it must be downloaded again where permitted. Do not delete older Research Libraries or complete videos.

## What v0.4.0 repairs

1. **Non-blocking previous-library discovery.** Clicking **Recover Previous Videos** now starts a bounded background scan. The HTTP request returns immediately; the dashboard, updates, library, and download status remain responsive while scanning. Scan progress appears in the recovery dialog.
2. **Media copies no longer hold SQLite write transactions.** Long video copying and checksum verification occur before the short database commit. Other operations can continue while videos copy.
3. **Explicit SQLite connection cleanup.** Source databases and temporary snapshots are closed deterministically; this avoids Windows file-locking issues and allows cleanup.
4. **Crash-safe recovery improvements.** Source libraries are never changed. Repeated recovery is duplicate-safe. Existing research is preserved, destination SQLite is backed up, missing/zero-byte videos are re-imported to new paths, and a post-commit notification error cannot erase committed media.
5. **Separated workers and safer app lifecycle.** Video downloads, discovery and recovery use independent bounded worker queues. The desktop launcher no longer treats a stale heartbeat after sleep or long processing as proof that its window closed.
6. **Offline recovery when the local server is unavailable.** Double-click `RECOVER PREVIOUS VIDEOS.cmd` from the app folder. This uses your installed Python, **without the web server or Update button**.
7. **Offline diagnostics.** `DIAGNOSE REFERENCE MANAGER.cmd` creates a local health report containing database integrity, table counts, installed version and log filenames. It doesn't include video contents or research notes.

## Install / upgrade from an older broken version

**Keep your old installation and its Research Library untouched until recovery is verified.** Back up the existing `%LOCALAPPDATA%\ConstructionRealityReferenceManager\Research Library` if it exists.

1. Close all Reference Manager windows.
2. Use the standalone **v0.4.0 Offline Recovery Installer EXE** provided with this release. It does not need the broken in-app Update button. It should detect your desktop shortcut's installation, display the target path, and ask you to confirm the upgrade. If it cannot find the right installation, browse to the existing `Construction Reality Reference Manager.exe`.
3. Once upgraded, reopen Reference Manager and confirm **v0.4.0** in Exports & Tools → Workspace details.
4. Choose **Recover Previous Videos**. Wait until folder scanning finishes, then select **Recover all found libraries**. Do not remove the old folders yet. Check Video Library and the associated bookmarks/observations.
5. **If the Recovery button still cannot connect:** Close Reference Manager completely, navigate to its installation folder in Explorer, and double-click **`RECOVER PREVIOUS VIDEOS.cmd`**. Type `YES` when prompted. This standalone tool scans Downloads, Documents and Desktop and copies the recovered records and media into the permanent library without running the local service. Reopen the application and check the Video Library.

If a video existed as only a YouTube URL (no local file), recovery will preserve that link and any associated notes but cannot recreate a deleted video file. You can download an authorized video again from its reference.

## Permanent video library

Every new installation uses:

`%LOCALAPPDATA%\ConstructionRealityReferenceManager\Research Library`

Your `research.sqlite3` database, `media`, `thumbs`, `frames`, `transcripts`, `backups`, `logs` and export files are stored here. Versioned extracted folders **must not** become new default libraries. Older version-local Research Libraries in Downloads/Documents/Desktop remain untouched and can be recovered.

If automatic scanning doesn't find an old folder, open PowerShell in the new application folder and run:

`py -3 -m crrm.offline_recovery --root "C:\path\to\old\parent-folder"`

The scanner never searches your Unreal Engine project.

## Use and requirements

- Double-click `Construction Reality Reference Manager.exe` on Windows 10/11. The launcher uses Edge or Chrome in a dedicated app window and your installed Python **3.11+** (the user's Python 3.12.10 is compatible).
- To download a permitted YouTube video: paste its URL into the Overview field and click **Download video**. The app reports actual download states; a saved URL alone is not a completed download. First use installs video-downloader dependencies in the app's managed data folder if internet is available.
- The Update button automatically checks the dedicated GitHub release channel and installs its verified releases. It cannot find updates until the standalone repository has been created and releases published. `CRRM Offline Repair.exe` remains an independent recovery path.
- **Do not store the app or data inside** `C:\UnrealProjects\PoolConstructionSimulator`. Unreal access is never required. JSON export remains an intentional, manual, versioned interface.
- No program can guarantee that YouTube will permit every requested download; protected/unavailable media, rights restrictions, changes to YouTube, and local network policies may prevent it.

## Diagnostics & verification

To prepare a report when the app can't connect, double-click `DIAGNOSE REFERENCE MANAGER.cmd` in its installation folder. The report is saved to `Research Library\logs\health-report-*.json`. Detailed launcher events are in `Research Library\logs\desktop-launcher.log` and service errors in `Research Library\logs\service-errors.log`. Those files stay on your PC unless you choose to share them.

Tests include failure-injected service scans, timecoded bookmarks, browser/UI interactions, interrupted media copying, SQLite consistency, repeated library recovery, download workflows with offline MP4 fixtures, package integrity, update/rollback, and Go cross-compilation for Windows x64. **Actual Windows execution and live YouTube network behavior must still be verified on your PC**; a compiled EXE and automated tests do not establish 100% success on every machine.

See `docs/APP_STABILITY_AUDIT_v0.4.0.md`, `docs/RECOVERY_AND_STORAGE.md`, and `docs/WINDOWS_BUILD_AND_CODEX_HANDOFF.md`.
