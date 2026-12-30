# v0.4.2 — One-click automatic updates

- Removed the manual ZIP selection interface from the Update button.
- Check the dedicated official GitHub release channel, compare versions, and download an update in the background.
- Verify the publisher's GitHub SHA-256 release-asset digest **and** every file in the package manifest. Reject untrusted URLs, incorrect versions, truncated downloads and corrupt files.
- Back up the research database, stage the update in the permanent Research Library, and ask the existing Windows update helper to install/rollback after the app closes.
- Automatic closure and restart through the Windows supervisor, after active YouTube downloads finish.
- Accurate states for current, unavailable, downloading, verifying, ready, and error. Never claim up to date without a successful live release check.
- Keep the v0.4.1 download controls, v0.4.0 isolation/resumption, dark theme, compact window, and fully separate Unreal project.

The dedicated GitHub release repository must be created and a real release published before live automatic updates can succeed. The app does not contain a manually entered download URL, bundled GitHub credentials, or any unknown-source fallback.
