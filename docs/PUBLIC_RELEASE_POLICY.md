# Public release policy — Construction Reality Reference Manager

This public repository serves application *source* and **future reviewed, signed** Windows release artifacts.

- PRs run source-only Windows tests and do not publish any binaries.
- Plain pushes to `main` build/test but do not publish updates.
- Only explicitly triggered, approved workflows on the matching version tag may sign and publish a stable Windows release.
- Signing credentials belong in GitHub Actions secrets, never in source, ZIP files, logs, or issue comments.
- Verify publisher identity and signatures of all distributed native EXEs. Signing alone does not guarantee SmartScreen reputation immediately.
- Preserve the permanent Research Library and use backup/rollback verification. Native Windows testing and real update downloads must pass before a stable release is announced.
- Never commit any user's original downloaded construction videos, SQLite database, transcripts, screenshots, private notes, tokens or keys.
- Source code from the separate Game UI Research prototype remains unreleased until reviewed and integrated safely.

The launch-time updater uses a fixed repository and GitHub Releases API; it must not accept arbitrary network update endpoints from a UI field. It should fail open (launch installed application) if the release channel is offline.
