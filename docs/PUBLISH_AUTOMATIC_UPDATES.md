> **v0.4.3 signing gate:** For tagged public updates, configure `CRRM_SIGNING_PFX_B64` and `CRRM_SIGNING_PFX_PASSWORD` as GitHub Actions secrets for a publicly trusted Authenticode signing certificate. Without these credentials the workflow intentionally refuses to publish a tag, rather than distribute an unsigned EXE as a trusted update. Releases now publish **only from explicit version tags** (not ordinary pushes to `main`). Store signing material in GitHub Secrets, never in source/ZIP. See `SMARTSCREEN_SIGNING_AND_LAUNCH_UPDATES.md` for details. A signature is not a guaranteed instantaneous SmartScreen reputation bypass.

# Set up true automatic releases — one-time project publishing

## Current blocker

The new public repository `CLoos2332/ConstructionRealityReferenceManager` now exists, but it has **no official verified Windows release**. The app's one-click updater expects the official public release endpoint:

`https://api.github.com/repos/CLoos2332/ConstructionRealityReferenceManager/releases/latest`

A 404/missing release correctly reports **"automatic updates not available yet"**, not **"up to date"**. The app cannot download a release which has not been published. This is an external publishing requirement, not a Windows or Python issue.

## One-time setup

1. **Completed:** Create the public standalone `CLoos2332/ConstructionRealityReferenceManager` repository. Keep it separate from Unreal and the other applications.
2. Upload/push the **CRRM source tree**, excluding `Research Library` and its downloaded media. `.gitignore` excludes research files. The repository must contain `.github/workflows/windows-exe.yml`, `crrm`, `desktop`, `assets`, `tools`, and required tests.
3. Push the source to the default `main` branch. The workflow runs tests, builds Windows binaries, assembles a SHA-256-manifested ZIP, verifies it, and automatically publishes a GitHub Release named `v0.4.3` with exact asset name `ConstructionRealityReferenceManager_v0.4.2_Windows_Desktop.zip`.
4. Check that GitHub lists the release asset and SHA-256 digest, e.g. `sha256:<64 hex characters>`. On a public release, the updater needs no GitHub login and users never pick a file.
5. For each future version, bump `crrm/__init__.py`, add `releases/RELEASE_NOTES_vX.Y.Z.md`, pass Windows tests, sign the binaries, and **explicitly approve** the release workflow. The installed application then compares the latest published stable version, downloads, checks the digest, backs up data, installs and reopens.

An older installation may still require the offline updater once, because the old version had no online-checking code. After the dedicated release channel is published, the Update button no longer asks for a ZIP.

## Security / architecture

- Pinned public GitHub **owner and repo**. Does not accept arbitrary URLs from the app UI.
- Requires TLS, restricts redirects to official GitHub asset hosting domains, verifies GitHub's published SHA-256 digest and then every archive file against its internal release manifest.
- Rejects older/same version, unexpected asset names, missing digest, zip-slip entries, collisions, symlinks, and changes to Research Library. Downloading happens in a separate background thread.
- No GitHub token/password stored in the app. Never publish personal videos, research.sqlite3, backups, or logs.
- Never modifies `C:\UnrealProjects\PoolConstructionSimulator` or adds Unreal dependencies.
- Native updater waits until downloaded files are verified and the app window is closed. It maintains a rollback backup and a durable update result.
- Running downloads delay auto-install until those jobs finish.

## Release verification checklist

Verify a real release on a Windows PC: latest-version detection, download progress, checksum validation, research database backup, app close and restart, retention of downloaded videos/notes, and correct installed version. Simulated tests don't replace this end-to-end check.
