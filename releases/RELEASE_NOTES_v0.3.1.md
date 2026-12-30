# CRRM 0.3.1 — safer desktop updates

- Set initial Edge/Chrome app window size to **820 × 610** (user-resizable).
- Replace generic Windows shortcut/EXE icon with a custom pool-construction + video research icon.
- Add visible **Update** button in the top bar and Exports & Tools.
- Users select a newer official CRRM ZIP; no manual extraction required for future updates.
- Verify SHA-256 manifest, ZIP path allowlist, versions and security-sensitive paths; stage in Research Library.
- Consistent SQLite backup before staging; native out-of-process update helper takes over after window closure.
- Copy backups of old application code; rollback on write or hash failure; restart desktop launcher and record results.
- No photo UI reintroduced, no changes to video analysis behavior, no Unreal integration or modifications.

**Known limitation:** no publisher-hosted online update feed has been configured, so a downloaded newer ZIP is still needed. Only the ZIP installation is automatic. Real Windows end-to-end upgrade must be verified on the user's machine.
