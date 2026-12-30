# Construction Reality Reference Manager v0.3.6

## Dark theme and compact window

The original video-only reference workflow and v0.3.5 heartbeat-based Windows backend supervision remain unchanged.

- Dark navy styling added in a dedicated `crrm/static/dark.css` file.
- Local server safely exposes `/dark.css`, and HTML loads it after existing base styles.
- Windows GUI launcher calculates and centers a ~quarter-monitor startup size, with readable minimums.
- One-time native geometry placement addresses Edge/Chrome app-mode window handoff. Resizing later remains under user control.
- Small-window UI rules keep YouTube video download and Update buttons available.
- Version labels and bundled Windows executable updated to v0.3.6.
- Research Library data, video downloads, update rollback and JSON export formats untouched.

### Verification

- Python unittest suite and Go tests; browser DOM checks at quarter-monitor viewports; Windows x64 EXE compile; release ZIP manifest validation.
- Cannot execute native Win32 window placement in this Linux build environment. This is a scoped verification limitation, not a claim of failed behavior.
