# Construction Reality Reference Manager v0.2.0 — Video Research Edition

- Changed the navigation and overview to focus exclusively on videos. Retained photo records and files in existing research libraries; removed bundled JPEGs and automatic photo seeding from this distribution.
- Added permission-gated YouTube URL download queue with background progress, cancellation and retry. Normalizes YouTube URL variants and conserves space with single-video and size limits.
- Added on-demand project-local download dependency provisioning, optional official-checksum-verified Deno setup and FFmpeg-based timeline frame extraction.
- Added optional English source caption download/parsing and a searchable timecoded caption view.
- Added manually exported small AI video review ZIPs (sampled frames, captions, metadata, observations) for review in ChatGPT or Codex, without sending video automatically.
- Kept worker activities, construction stages, evidence quality, timecoded research, tasks, database backup, archiving and separate versioned JSON game export.
- Database schema upgraded additively to v2 to add `transcript_path`; unchanged v1.0.0 offline game export contract, now video-only.
- Offline Python tests: 15 passing. Node.js: seven UI templates passing. Real local 10-second FFmpeg poster + six frame extraction verified.
- Still unverified: full real-world YouTube end-to-end on Windows and Windows-native executable. The ZIP is a Python source app, not a compiled .exe.
