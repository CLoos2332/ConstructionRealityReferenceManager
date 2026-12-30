# Direct GitHub Windows Updates — approved development direction

The app stays independently installable on Windows. No Microsoft Store or paid publisher identity is required for this route. The app checks the pinned stable GitHub Releases feed at https://api.github.com/repos/CLoos2332/ConstructionRealityReferenceManager/releases/latest, with a prominent **Check for Updates** button.

**Important:** An unsigned EXE can still trigger Microsoft Defender SmartScreen's **Unknown publisher** warning. No code or security setting can guarantee removal of that warning without appropriate publisher trust. Never ask users to disable Defender.

## Data safety and automatic updates

- Only stable newer releases matching the expected owner, repository, URL and exact versioned ZIP filename are accepted.
- The app streams the archive, compares it with the GitHub asset's SHA-256 digest, then checks every packaged file against a SHA-256 release manifest.
- Before installation, the Research Library's SQLite database is backed up to an atomic snapshot and checked using `PRAGMA quick_check`. A failed backup cancels the update.
- Saved research videos, bookmarks, comments, notes, frames, transcripts, and library files remain in the permanent Research Library; they are not copied into app release ZIPs or moved by the updater.
- Active downloads defer installation. The separate Windows helper waits for the app to exit, re-verifies the release, backs up old application code, verifies each installed file, and restores old code on failure.
- Rollback and previous release archives are not automatically pruned.

## Releases require explicit user authorization

This branch is **not a public application release**. No release or user's live installation may be changed without approval. The GitHub Actions **CRRM direct GitHub release** workflow runs manually from the reviewed `main` branch only; the operator must explicitly enable both `publish_release` and `acknowledge_unsigned_windows_warning`. After Windows tests and real ZIP upgrade verification pass, it creates the exact version tag on that tested commit and publishes the release. It refuses overwriting any published release or reusing a tag belonging to another commit.

The initial installation of v0.4.3 may require a one-time update from an older launcher. Subsequent official updates can be checked on app startup or from the in-app Check for Updates button once a GitHub release exists.

## Native Windows verification before completion

The PR's Windows GitHub Actions job tests Python/Go/JS, launches the local backend with disposable research, builds the real Windows launcher and helpers, verifies the ZIP and runs a real packaged update against disposable video/database records. The test ZIP is retained as a short-lived **Actions artifact, not a public release**.

Before declaring production complete, an actual Windows desktop installation must be tested for icon, launch, download, backup, active-download deferral, update, restart, file preservation, and injected rollback. A hosted Windows test is strong evidence but not proof of behavior on the user's installed PC.

Do not modify the user's existing Research Library, the Unreal project, or Development Studio.
