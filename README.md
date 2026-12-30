# Construction Reality Reference Manager

Standalone Windows desktop video and game-UI research application for Pool Construction Simulator.

**Release status: SETUP IN PROGRESS — no public desktop release has been verified.**
This is the official repository targeted by the application's pinned GitHub Releases updater.

## Safety and data ownership

- The permanent Research Library, downloaded videos, SQLite database, frames, transcripts, logs, caches, and personal notes are local data and must **never** be committed or released.
- The application remains separate from `C:\UnrealProjects\PoolConstructionSimulator` and Pool Construction Development Studio.
- The Windows desktop executable and update helpers must be validated, signed by a trusted publisher, and tested on Windows before any stable automatic-update release is published.
- No release is official merely because a source branch or GitHub Actions artifact exists.
- App updates must verify the official release digest, per-file hashes, preserve the Research Library, and support rollback.
- Do not modify prior installation or merge unreleased Game UI research changes without review.

## Initial development setup

The repository was initialized for the existing application. The tested v0.4.3 launch-update changes and the separate unreleased Game UI research work are **not yet merged into a production release**. A complete source baseline, build workflow, integration tests, independent review, signing credentials, and native Windows validation are the next steps.

This public repository must contain only reviewed application code and public release assets; never upload local user videos or sensitive configuration.
