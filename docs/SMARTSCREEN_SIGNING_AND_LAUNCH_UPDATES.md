# Desktop automatic updates and Windows SmartScreen — v0.4.3 candidate

## What the screenshot means

Windows Defender SmartScreen warns about `Construction Reality Reference Manager.exe` because the desktop executable is currently distributed without a trusted Windows Authenticode publisher identity, and/or has not established Windows application reputation. The popup is **not an app-generated dialog** and cannot be suppressed by changing the app's UI or desktop shortcut. Do not disable Defender, SmartScreen, Smart App Control, Windows security policy or antivirus to hide it.

Microsoft's documented remedies are (a) publish a Microsoft Store-distributed MSIX build, which is signed by Microsoft after certification, or (b) sign *every* released Windows executable with a publicly trusted Authenticode code-signing identity and build publisher reputation. **Signing does not guarantee immediate SmartScreen acceptance** on new builds; EV certificates no longer guarantee bypass. Self-signed certificates do not solve this. See:

- https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation
- https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options
- https://learn.microsoft.com/en-us/windows/security/application-security/application-control/smart-app-control

### Release signing work now prepared

After using `go build` for the launcher/update helpers and `desktop/embed_icon_pe.py` for the main icon, a publisher with a valid certificate can run:

`powershell.exe -NoProfile -File tools\sign_windows_release.ps1 -CertificateThumbprint <your 40-character certificate thumbprint>`

The signing utility verifies the same certificate signed all three files and refuses missing/expired/non-code-signing certificates, missing SignTool, and invalid signatures. **Do not store a PFX or password in the source/release ZIP.** Confirm certificate trust on a separate Windows machine before describing SmartScreen as resolved.

The existing GitHub build/publish workflow still requires a publisher's signing integration and review. Do not publish the unsigned preview candidate as a trusted update. Public GitHub Releases cannot be used until the user has approved a dedicated standalone CRRM release repository and Windows signing has been set up.

## What now happens when the desktop shortcut is clicked

1. The existing `Construction Reality Reference Manager.exe` opens the local Python backend from its install folder and verifies that it uses the expected permanent Research Library.
2. **In parallel with opening the UI**, the native Go launcher makes a single authenticated POST to `/api/update/start` on the verified loopback backend. There is no external URL input or browser script needed.
3. The existing Python updater checks `CLoos2332/ConstructionRealityReferenceManager` GitHub Releases, downloads **only** a newer version, checks the official asset digest plus every archived file hash, backs up SQLite, and writes a staged update request in the separate Research Library `updates` directory.
4. The launch supervisor requests the existing update helper to install after active downloads finish and the window closes. The helper independently checks the archive, keeps a rollback backup, and restarts the app.
5. **Offline or no release:** No installation is attempted, and the current app continues to function normally. An unavailable release channel must never be shown as “up to date.”

Research remains at `%LOCALAPPDATA%\ConstructionRealityReferenceManager\Research Library` with no deletion/replacement of `media`, `research.sqlite3`, metadata, observations or notes. It must not be moved into versioned app folders. No Unreal project writes.

## Actual blockers to full hands-off updates

- This account's connected repositories did not expose `CLoos2332/ConstructionRealityReferenceManager` or a published Windows release at the time of this candidate. Without that one-time publishing setup there is nothing to download automatically.
- No publicly trusted signing identity has been supplied to this environment. This candidate's EXEs are **unsigned** and may show the same SmartScreen warning. The project should not misrepresent an unsigned ZIP as a verified publisher build.
- Test the cross-compiled EXE on actual Windows, and publish a version newer than the installed version as a verified GitHub Release. Check download, checksum, backup, install, restart, no data loss, and code signing with `Get-AuthenticodeSignature`.
- The separate unreleased Game UI Research development patch must be reconciled before combining features. Do not overwrite that parallel development branch/files or the user's installed v0.4.2.

## Windows acceptance checklist

1. Back up the complete permanent Research Library to separate storage before any first live update attempt.
2. Test the v0.4.3 candidate in a new disposable installation folder, not over the user's existing app.
3. Confirm the desktop icon launches the new EXE, which opens and remains usable with the network disconnected.
4. Inspect `Research Library\logs\desktop-launcher.log` to confirm the startup update check completed or reported a harmless unavailable status.
5. Configure a trusted signed official release endpoint; publish a test release to the approved channel, then double-click the Desktop icon and confirm launch-time download and install without selecting a ZIP.
6. Confirm active downloads are not interrupted, the app restarts at the correct version, the updater's rollback behaves correctly on injected failure, and all existing videos/notes/SQLite records remain intact.
7. Check signed publisher display and whether SmartScreen still warns on a fresh Windows device. Never claim the warning is gone based on a successful signature check alone.
