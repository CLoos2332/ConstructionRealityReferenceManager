# CRRM 0.3.2 — YouTube playback / download clarity

- Distinguishes `link-only` metadata from a real downloaded video. Embedded YouTube playback is removed from link-only records (the previous iframe suppressed the HTTP referrer, causing Error 153).
- Adds Download this video / Retry action directly inside existing records, preserving database identity, timestamps and notes.
- Displays exact download state and last error in reference view, with automatic status polling and local player after successful download.
- Accepts the test URL `https://www.youtube.com/watch?v=eWRv_AfR8FQ&t=175s` and preserves 175 seconds (02:55) as a bookmark.
- Keeps the smaller Windows app window, excavator desktop icon, in-app updater, versioned JSON export, and separation from `C:\UnrealProjects\PoolConstructionSimulator` unchanged.
- Automated tests cover URL parsing, duplicate recovery, local test video + streaming, permissions and application regression. Live YouTube availability remains unverified due to blocked network/DNS in the development environment.
