# v0.3.8 — Permanent library and old video recovery

- Fixed startup data selection: always use `%LOCALAPPDATA%\ConstructionRealityReferenceManager\Research Library` by default; release-local folders are discovered as recovery sources, never automatically selected as active destinations.
- Added in-app, explicit discovery and non-destructive recovery of older video libraries from user Downloads/Documents/Desktop plus local AppData.
- Recovers videos, thumbnails, transcript files, timecoded bookmarks, research observations, sampled frames, game implementation tasks and worker activities, with SQLite backup, file checksum verification, duplicate tracking, and no source deletion.
- Corrected sidebar/footer version to match running backend.
- Preserved v0.3.7 launcher stability, YouTube workflow, dark theme, quarter-screen sizing, desktop icon, update helper, standalone offline repair, and versioned manual JSON exports.
- Never writes the Unreal Engine game project.
