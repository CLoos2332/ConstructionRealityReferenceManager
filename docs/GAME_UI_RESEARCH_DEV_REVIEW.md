# Construction Reality Reference Manager — Game UI Research Expansion

**Status: DEVELOPMENT COPY ONLY — NOT RELEASED OR INSTALLED**  
**Baseline:** existing v0.4.2 Windows application source package  
**Scope:** same standalone application and same permanent Research Library  
**Release decision:** requires explicit user approval; no publication, merge, user-machine installation or Unreal changes have occurred.

## Workflow

1. **Import** permitted local video or use the pre-existing supported YouTube URL workflow. The same `reference` records, SHA-256 deduplication, media folder, local playback, resumable downloader, and permanent library are used.
2. **Categorize** from Video Library → open a reference → **Game / research classification**. Set source game, feature, multiple categories, and review status. Old real pool-construction references default to **Real Pool Construction** without rewriting their records.
3. **Watch** from the existing local video player. Under **Game UI Review**, use playback-speed selection and approximate ±1/30-second frame stepping where browser codec/timing permit. Video timecodes remain in milliseconds.
4. **Capture** a frame using the pre-existing local screenshot endpoint. Select a captured frame in the UI observation form and drag over its image to highlight a UI region. Captured originals and source-media identifiers are retained.
5. **Analyze** each menu, toolbar, HUD, popup, panel, camera interaction, placement tool or transition. Record what it does, what works or fails, adaptation ideas, an *original* visual/interaction direction, priority, tags, reviewer notes, and status. Several observations may belong to one video.
6. **Compare** two selected captured frames side by side and save a comparative observation. Frames are referenced by existing IDs; copying/re-encoding them for comparison is unnecessary.
7. **Approve** a proposal intentionally. Proposals stay pending until a reviewer makes that decision; **Create game task** is available only for approved proposals and is idempotent under concurrent requests.
8. **Export** a manual-only `game-ui-handoff` ZIP containing `game_ui_handoff_v1.json`, notes, source references, timestamps, categories, approvals, design proposals and comparisons. Metadata-only is the default. The separate screenshot option includes a frame only when the observation expressly permits it **and** a linked proposal was approved; independent legal permission remains necessary.

## Taxonomy

Ten top-level reference categories: Real Pool Construction, Game UI & HUD, Main Menus, In-Game Menus, Building & Placement Systems, Camera Controls, Construction & Management Gameplay, Tutorials & Onboarding, Animations & Transitions, Other Game References. Multiple categories per video are supported.

The built-in Tropico-style *study areas* are: top status information, task tracking, construction actions, information panels, game speed controls, and contextual menus. They are prompts for original designs, **not** copies of Tropico's artwork, exact layouts, icons, brands, or proprietary UI.

## Data model, migration and rollback

- **Permanent location remains unchanged:** `%LOCALAPPDATA%\ConstructionRealityReferenceManager\Research Library` on Windows by default, as selected by the existing launcher. The new code does not move a single existing file.
- **Same SQLite database** (`research.sqlite3`); this is an **additive schema v2 → v3 migration**, not a second library or replacement database.
- New tables: `research_profile`, `ui_observation`, `ui_proposal`, `ui_comparison`; foreign keys use the pre-existing `reference`, `frame` and `game_task` IDs. All SQL uses bound parameters.
- Before first migration, the existing `Store.backup()` copies the original SQLite DB to a timestamped file inside `Research Library/backups`. The schema statements and version bump are in a single write transaction; an SQL failure rolls them back. Existing media bytes are not rewritten.
- Migration is idempotent and the original base schema initialization no longer resets schema version 3 to version 2.
- **Recovery if migration fails:** stop the app; preserve both the existing `Research Library` and backup; diagnose before touching any data. An administrator may restore the pre-migration backup, but should not overwrite newer saved research. No automatic destructive rollback is attempted.
- Existing video download/resume/stop/cancel/recovery/update code is not replaced by this feature.

## API and handoff contract

- `GET /api/game-research/taxonomy`
- `GET /api/game-research/references?game=&category=&feature=&status=&q=`
- `GET/POST /api/game-research/profile/<reference_id>` (GET profile, POST save)
- `GET/POST /api/game-research/observations`, `PATCH /api/game-research/observations/<id>`
- `GET/POST /api/game-research/proposals`, `PATCH /api/game-research/proposals/<id>`
- `POST /api/game-research/proposals/<id>/create-task` (approved proposals only)
- `GET /api/game-research/frames`
- `GET/POST /api/game-research/comparisons`
- `POST /api/game-research/export` with `include_screenshots: false|true`

All changes retain existing loopback host, origin and session-token protections. Export JSON identifies itself as `com.poolconstructionsimulator.reference-manager.game-ui`, **schema version 1.0.0**, integration `manual/offline`. It is not an Unreal plugin, watcher, sync service or import command. The old `game_reference_v1.json` export contract is left unchanged.

## Tests and limitations

The separate results report records exact test outcomes. Automated tests use temporary libraries and local synthetic/encoded media. They cover migration backups, repeat migrations, SQL-failure rollback, foreign-key and integrity checks, duplicate media, annotations and cross-video frame validation, concurrent handoff-task creation, screenshot eligibility, API auth and input validation, valid local MP4 decoding, and the original Python/JavaScript regression suite. Chromium DOM tests interact with the actual Python API through a bridge because direct browser HTTP navigation is blocked by the test environment.

**Not tested in this environment:** launching the Windows `.exe`, native Edge/Chrome codecs, the final Windows workflow at the user's monitor settings, or live downloads from YouTube. None is claimed verified. The feature does not perform AI inference, edit existing videos, automatically approve ideas, or implement anything in Unreal. Frame stepping is approximate, not guaranteed exact across variable-frame-rate media.

## Pending approval

The application source is staged for review. Before a Windows release, get the user's approval to: choose a new release version, build a Windows candidate, verify it on Windows with a copied Research Library, and, separately, approve publication/installation. GitHub Actions publication was changed to require an explicit manual `workflow_dispatch` input; pushing to `main` alone will no longer publish.
