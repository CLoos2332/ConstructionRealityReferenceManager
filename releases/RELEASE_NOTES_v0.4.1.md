# v0.4.1 — Download controls aligned with percentage

- Moved Stop/Cancel, Resume and Review inline beside each download percentage.
- Progress bar uses remaining horizontal space; compact sizing at the 960 × 540 startup window.
- Resume immediately requeues the previously downloaded reference without reopening the URL dialog.
- Download state and controls are also visible in the video-detail status panel.
- Older stopped/failed jobs that record 100% as a terminal marker show an em dash rather than falsely claiming full completion.
- No changes to actual download engine, database schema, stable storage, launcher behavior, exports or Unreal project.
