# Official automatic updates and signed Windows releases

Official public repository: https://github.com/CLoos2332/ConstructionRealityReferenceManager

## Source review versus official distribution

Source-only pull requests run Windows CI. These never publish binaries to GitHub Releases and never touch user Research Libraries. A passed CI check demonstrates test execution and compiling on an ephemeral hosted Windows runner; it does **not** prove real on-device SmartScreen behavior or desktop UI operation.

The pinned updater checks the **published stable GitHub Releases API** at:
https://api.github.com/repos/CLoos2332/ConstructionRealityReferenceManager/releases/latest

An empty release feed is correctly reported as *not configured*, not *up to date*. No automatic update is currently downloadable until a trusted signed release is published.

## Required first official release

1. Review and merge source PR #2 after Windows CI passes and safeguards are inspected. The source version currently prepared is v0.4.3.
2. Choose a trusted Windows Authenticode publisher certificate or Microsoft Store distribution. For the included Win32 release workflow, obtain a certificate that can be used by SignTool and configure the encrypted certificate material as repository/environment secrets `CRRM_SIGNING_PFX_B64` and `CRRM_SIGNING_PFX_PASSWORD`. Never commit keys, PFX, tokens, or user data.
3. Set a GitHub **signed-release environment** with required reviewers, restrict the release workflow to reviewed tags, and check final permissions.
4. Once the exact release commit is approved, create its matching `v0.4.3` Git tag. Do not create a tag against unreviewed code. From the GitHub Actions tab, manually run **Publish trusted signed CRRM Windows release** *on the tag* with `publish_release=true`. Ordinary branch pushes and tags alone do not publish anything.
5. The workflow verifies version/release notes, runs Python/Go/JS/media tests, launches a disposable Windows Python backend, builds all 3 native launchers, signs and validates all Authenticode signatures, packages the SHA-256-manifested ZIP, tests a real native update using that ZIP with sample data, and publishes **only after these checks succeed**.
6. Verify the public release asset name `ConstructionRealityReferenceManager_v0.4.3_Windows_Desktop.zip` and its GitHub SHA-256 digest. The updater rejects any asset without a matching official SHA-256 digest and manifest.
7. On a Windows PC, test from a non-production installation: desktop icon, startup release check, download, verification, installing after exit, restart, rollback after induced failure, offline launch, and byte-for-byte preservation of old database/media files. Do **not** overwrite the user's existing working installation or permanent library during tests.

## Important safety constraints

- Keep the user Research Library at `%LOCALAPPDATA%\ConstructionRealityReferenceManager\Research Library`; never move, delete, or redistribute original videos, notes, transcripts, databases, logs, or credentials.
- Keep the Unreal game and Development Studio completely separate.
- Trusted signing identifies a publisher. Windows SmartScreen reputation is independent; a signed app may still display warnings initially. Never disable/bypass SmartScreen or claim Windows trust from a Linux cross-compile.
- The first install of an older v0.4.2 launcher may require a one-time controlled migration to v0.4.3 because the *old* EXE lacks launch-time auto-update code.
- Future versions must bump `crrm/__init__.py`, update release notes, and repeat the signed release process. A verified GitHub stable release then enables one-click update checks on app launch.
