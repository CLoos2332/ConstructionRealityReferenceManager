## v0.4.0 — Background video recovery and permanent library

Default storage is now `%LOCALAPPDATA%\ConstructionRealityReferenceManager\Research Library` for every release folder. An explicitly configured `CRRM_DATA_DIR` remains supported. Older sibling Research Libraries are **not selected as the active database**; the in-app recovery scanner discovers and merges them non-destructively. Never delete the originals before verification. The standalone app does not access the Unreal project.

# Native launcher — implementation and verification

**v0.3.6:** Uses Windows work-area metrics to center the startup window at approximately half the monitor width and half the height (one-quarter area). Small-screen minimums preserve controls. The main window can be resized normally afterward. See `quarterScreenGeometry` in `common.go` and `geometry_test.go`.


`Construction Reality Reference Manager.exe` is a compiled **Windows GUI (not console) executable**. It starts the existing independent Python video-research server and opens a dedicated Microsoft Edge / Chrome app-mode window. It is **not a rewritten native UI** or a Windows installer. The source package needs Python 3.11+ (previously verified on the user's PC: 3.12.10) and Edge/Chrome. A Windows CI build can produce a Python-bundled backend placed at `backend/CRRMBackend.exe`, allowing the same launcher to start without system Python.

- On first run uses `%LOCALAPPDATA%\ConstructionRealityReferenceManager\Research Library` unless `CRRM_DATA_DIR` is explicitly specified. Data is never created in the Unreal project folder.
- Keeps only one desktop process attached to each selected research library using a Windows named mutex.
- Starts the backend with no console, reads its dynamically allocated loopback port from stdout, checks the backend health and active data directory.
- Opens an isolated Edge / Chrome profile. A token-authenticated 5-second page heartbeat, native window enumeration and conservative timeout determine when the user has really closed the window. An Edge subprocess exiting does not stop the local service.
- Does not attempt any YouTube downloads unless the user requests one in the existing application.
- Writes diagnostic startup logs to `Research Library\logs\desktop-launcher.log`. Keeps the previous 2 MB log separately when rotating.
- The 32-byte random shutdown secret lives only in process memory and the backend environment. The HTTP endpoint rejects requests without this secret; it is never exposed in the web UI.
- The included Desktop shortcut script uses the user's redirected Desktop folder, including OneDrive-managed Desktop locations. It requires no administrator privileges.

**Local build:** `cd desktop && go test ./... && GOOS=windows GOARCH=amd64 CGO_ENABLED=0 go build -trimpath -ldflags '-H windowsgui -s -w' -o '../Construction Reality Reference Manager.exe' .` . Requires Go 1.22+; end users do not need Go.

**Still needs real Windows verification:** Explorer icon and shortcut, program window lifecycle with Edge and Chrome, user-data migration, A/V playback, screen scaling, native executable security prompts, download dependencies, and permitted live YouTube download. Linux CI tests cannot verify any of those graphical Windows behaviors.
