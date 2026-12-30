# CRRM v0.3.4 — download form and backend connection repair

Changes: direct URL-to-job dashboard action, URL-only YouTube dialog, removed mandatory permission checkbox and optional metadata fields from the download step, provenance relabeled `youtube-downloaded-user-requested`, neutral local-service error/retry dialog, Windows launcher checks for a still-open app window after browser launcher process detaches, Windows icon retained, existing media/research/export/updater functionality preserved.

Verification: Python tests; Node UI tests; real Chromium DOM with server-backed API bridge and a genuine local MP4 fixture; Go unit tests and Windows x64 cross-compilation; source manifest audit; package update/rollback verification.

Not verified here: direct real-world YouTube download and native Windows Edge/Chrome launcher runtime. This release makes failures explicit; a queued link is not proof of a saved video.
