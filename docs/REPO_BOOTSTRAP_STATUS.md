# GitHub repository bootstrap and release readiness

Official repository: https://github.com/CLoos2332/ConstructionRealityReferenceManager

## Status — source review only

The repository is initialized with a README and `.gitignore`; the merged v0.4.3 source candidate is **unreleased and not signed**. This branch is for reviewing source only, not for publishing binaries or installing over a Windows Research Library.

The candidate combines:
- v0.4.3 launch-time automatic update checks, using the pinned dedicated GitHub Releases endpoint.
- Unreleased Game UI Research pages and data records with the same permanent Research Library.
- Protected GitHub Actions release publishing: only an explicitly requested workflow dispatch for a version tag with trusted signing credentials can publish. Plain pushes and unsigned builds must not publish a release.

## Current blockers

1. This review branch must be uploaded, independently reviewed and merged without losing the existing updater or Game UI work.
2. Windows release publisher signing identity must be configured outside source control; never commit PFX/private keys.
3. Native Windows EXE, end-to-end update/rollback and Research Library preservation must pass on a safe installation, with logs.
4. The version must be bumped and reviewed release notes created for the eventual official release; the current candidate remains a 0.4.3 development combination.

## Evidence available from local development

- 77 Python unittest tests passed in Linux with temporary DB/media fixtures.
- Go tests passed for desktop launcher and update helper.
- JavaScript UI smoke, update-status and link recovery tests passed.
- No live Windows, SmartScreen reputation or GitHub automatic-release installation has been verified.

## Security

Keep local Research Library media, SQLite files, logs, caches, recordings and signing material off GitHub. Use the source-only review branch. Do not publish an unsigned candidate or an official release from a passing test suite alone.
