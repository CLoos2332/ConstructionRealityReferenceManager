# Offline game-data export — schema v1.0.0

**Contract identifier:** `com.poolconstructionsimulator.reference-manager`  
**Version:** `1.0.0` (semantic major.minor.patch)  
**File:** `game_reference_v1.json`, delivered inside a ZIP from **Exports & Tools → Generate export package**.

This is a **one-way manual file exchange**. Since the v0.2.0 video-only edition, normal game exports contain video references and their linked observations, bookmarks, frames and tasks; old photo records are preserved inside SQLite but not exported. The database uses a separate additive schema v2; the JSON contract remains v1.0.0. Construction Reality Reference Manager **does not know** the Unreal project path, install a plugin, watch the game repository, scan files, spawn Unreal processes, or reference Unreal APIs. Importers for the Pool Construction Simulator should be implemented separately, when needed; their implementation is *not a dependency* of the Reference Manager.

## JSON root

```json
{
  "format": "com.poolconstructionsimulator.reference-manager",
  "schema_version": "1.0.0",
  "generated_at": "2026-12-29T00:00:00+00:00",
  "producer_version": "0.3.0",
  "integration_mode": "manual-offline-export",
  "media_policy": "metadata-only; local relative media paths are not copied",
  "scope": "standalone-research-library",
  "data": {
    "references": [],
    "stages": [],
    "worker_activities": [],
    "observations": [],
    "implementation_tasks": [],
    "bookmarks": [],
    "frame_snapshots": []
  }
}
```

The timestamp above is an illustrative example, not an actual export generated date.

### Records

- `references`: `id`, `media_type`, `category` (`personal|internet|local|youtube`), `title`, `original_name`, `path` (optional, **relative to the private research library**), `sha256` (when local), `source_url`, `attribution`, `rights`, `provenance`, `stage_key`, `notes`, `tags`, `priority`, media dimensions/duration, archive state, creation/update timestamps.
- `stages`: Stable `key`, `title`, `phase`, `sort_order`, `dependencies` (array of other stage keys), `description`, `crew`, `equipment`, `materials`, `quality`, `safety`, `weather`, `audio`, `duration_note`. Branches such as vinyl, fiberglass and concrete have different sequencing; the app's starter catalog is descriptive.
- `worker_activities`: `id`, `title`, `stage_key`, `worker_role`, `actions`, `tools`, `movement`, `teamwork`, `safety`, `animation_notes`, `audio`, optional `source_ref_id`, timestamps.
- `observations`: `id`, `reference_id`, `category`, `time_ms`, `observation`, `game_impact`, `proposed_action`, `confidence`, `status`, timestamps.
- `implementation_tasks`: `id`, `reference_id`, `insight_id`, `title`, `details`, `system`, `status`, `priority`, `acceptance`, timestamps.
- `bookmarks`: `id`, `reference_id`, `time_ms`, `label`, `note`, `created_at`.
- `frame_snapshots`: `id`, `reference_id`, `time_ms`, `path`, `note`, `created_at`.

Record IDs are opaque strings. Prefer IDs, not array index positions. Do not infer source ownership or regulatory compliance from `category`, `provenance` or starter descriptions. `confidence` distinguishes observed/inferred/uncertain notes, but does not constitute independent verification.

### Consumer rules (future game-side importer)

1. Require `format` to exactly match the contract identifier.
2. Reject unknown **major** schema versions; tolerate minor additions with unknown keys ignored.
3. Validate array types and IDs before ingestion; do not execute text or accept referenced paths as absolute game paths.
4. Treat media `path` values as **not portable** metadata. They refer to the separate library, and the export intentionally **does not copy the underlying media**. Treat `source_url` as provenance only.
5. Preserve `reference_id`/`insight_id` relationships, timestamps and evidence status in downstream tasks.
6. No automatic write-back. Any future importer stays within its own explicit game-workflow authorization and must never mutate the research library without separate consent.
7. Do not treat this export as a procedural source of code-compliant construction instructions; real codes and site conditions must be verified independently.

**Compatibility policy:** Additive fields can be introduced under `1.x` with a documented minor bump. Renames/field removals/type changes require `2.0.0` and a distinct `game_reference_v2.json` format. Export schema tests must accompany any change.

The export bundle also contains `research_manifest.json` (legacy, richer metadata-oriented app snapshot), `reference_index.csv`, `observations.csv`, `worker_activities.csv`, `construction_stages.csv`, `unreal_game_tasks.csv`, and `game_research_brief.md`. Existing filenames are preserved for compatibility.
