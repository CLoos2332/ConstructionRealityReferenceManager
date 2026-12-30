# Recovery and future update storage contract

**Stable default:** `%LOCALAPPDATA%\ConstructionRealityReferenceManager\Research Library`.

**Application files:** Installed anywhere else, commonly in Documents or Downloads. Updaters replace only validated application files; they never replace media, SQLite, or logs.

**Legacy discovery:** `crrm.recovery.scan_libraries()` searches bounded depths of user-local Downloads, Documents, Desktop, the app's extracted parent folder, and the AppData CRRM root. It avoids following links and excludes Unreal game paths. It never changes original sources.

**Source selection:** The user picks a listed source or chooses all discovered libraries. Recovery is triggered through a token-protected loopback API. No arbitrary disk paths can be passed to the import endpoint.

**Storage:** `recovery_map` in the persistent SQLite database stores `(source_folder_id, table_name, old_record_id, new_record_id)`. Restoring a source again does not duplicate its entries. A copied identical legacy DB at another location reuses matching IDs/records. New media copies are isolated under managed `media/recovered/...` paths. Existing media and records are not overwritten.

**Atomicity:** Destination SQLite backup before import; source database snapshot read-only; copy and checksum each media file; transactional SQL changes; cleanup newly copied files on failure. The source library is not modified. Operations across many source libraries are independent; a failure for one doesn't erase previously successful copies.

**Limitations:** Missing files, deleted folders and unindexed drives cannot be reconstructed. Actual Windows filesystem/permissions, long-path behavior, live YouTube downloads and native GUI launching require Windows validation. The UI presents missing files rather than silently claiming success.

**Unreal boundary:** No runtime access, dependency or implicit sync. Keep `C:\UnrealProjects\PoolConstructionSimulator` untouched. Deliberate versioned JSON export remains the only interface.

## v0.3.9 reliability improvement

Old-library discovery now runs in a bounded background job; copying large files does not retain a SQLite write lock. Run `RECOVER PREVIOUS VIDEOS.cmd` with the app closed if the local HTTP service is unavailable. Explicit SQLite closure avoids Windows snapshot-file locks. No old source files are changed.
