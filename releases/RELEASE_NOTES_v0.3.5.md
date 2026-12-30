# v0.3.5 — Edge browser handoff / local-service connection fix

- Replace fragile exact-title window detection with `EnumWindows` partial-title enumeration.
- Add X-CRRM-Token authenticated browser heartbeats and pagehide-close signals.
- Supervise based on actual UI lease rather than Edge/Chrome child-process lifetime. Browser helper exit no longer shuts down an active local server.
- Keep research data outside application files, preserve update staging, and leave Unreal Engine unchanged.
- Test invalid lease tokens, browser handoff, background fallback, and `eWRv_AfR8FQ&t=175s` through a real Chromium DOM plus Python API with local video fixture.
- Live YouTube content/network and native Win32 GUI behaviors are **not** verified from this environment.
