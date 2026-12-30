# v0.4.3 — Launch-time checks and publisher signing path (unsigned test candidate)

- Native desktop launcher automatically starts a background official-release check when opened from the Desktop icon.
- Newer releases are downloaded, hash-verified and staged by the existing updater; installation waits for running downloads, preserves the permanent Research Library and uses the existing rollback helper.
- Offline/unavailable release status is nonfatal; the UI stays responsive instead of blocking startup.
- Added targeted Go tests covering staged install, unavailable/current/error cases, endpoint authorization and cancellation.
- Added publisher-controlled signing script and SmartScreen/signing documentation. There is **no signing certificate or official release channel yet**. Do not claim SmartScreen is fixed in an unsigned development ZIP.
- This candidate is based on v0.4.2 and deliberately separate from the unreleased Game UI Research patch.
