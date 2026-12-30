package main

import (
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestReadyLine(t *testing.T) {
	cases := []struct {
		line  string
		valid bool
	}{
		{"App URL: http://127.0.0.1:40522/", true},
		{"    App URL: http://127.0.0.1:1/    ", true},
		{"App URL: https://127.0.0.1:8055/", false},
		{"App URL: http://localhost:8055/", false},
		{"App URL: http://127.0.0.1:0/", false},
		{"App URL: http://127.0.0.1:65536/", false},
		{"App URL: http://127.0.0.1:80/admin", false},
		{"Fake App URL: http://127.0.0.1:80/", false},
		{"App URL: http://evil.example/", false},
	}
	for _, c := range cases {
		_, ok := parseReady(c.line)
		if ok != c.valid {
			t.Errorf("%q valid=%v expected %v", c.line, ok, c.valid)
		}
	}
}
func TestGameSeparation(t *testing.T) {
	for _, s := range []string{`C:\UnrealProjects\PoolConstructionSimulator`, `c:/unrealprojects/POOLCONSTRUCTIONSIMULATOR/Content`} {
		if !insideGameProject(s) {
			t.Errorf("should reject %s", s)
		}
	}
	for _, s := range []string{`C:\UnrealProjects\PoolConstructionSimulator2`, `C:\Users\user\Documents\CRRM`} {
		if insideGameProject(s) {
			t.Errorf("false positive %s", s)
		}
	}
}
func TestStableLibraryAcrossUpdates(t *testing.T) {
	base := t.TempDir()
	app := filepath.Join(base, "app")
	os.MkdirAll(app, 0755)
	local := filepath.Join(base, "AppData")
	expected := filepath.Join(local, "ConstructionRealityReferenceManager", "Research Library")
	got, err := chooseLibrary(app, local, "")
	if err != nil || got != expected {
		t.Fatalf("got %s %v", got, err)
	}
	old := filepath.Join(app, "Research Library")
	os.MkdirAll(old, 0755)
	got, err = chooseLibrary(app, local, "")
	if err != nil || got != expected {
		t.Fatalf("release-local library must not override the permanent library: %s %v", got, err)
	}
}

func TestDetachedWindowWaitsForRealClose(t *testing.T) {
	sequence := []bool{false, false, true, true, true, false}
	checks, pauses := 0, 0
	present := func() bool {
		if checks >= len(sequence) {
			return false
		}
		v := sequence[checks]
		checks++
		return v
	}
	if !observeWindowClosure(present, func() { pauses++ }, 16) {
		t.Fatal("detached Chromium window not detected")
	}
	if checks != len(sequence) {
		t.Fatalf("supervisor stopped before the window closed: %d probes", checks)
	}
	if pauses < 3 {
		t.Fatal("did not wait through actual window lifetime")
	}
}
func TestWindowNeverOpenedExitsCleanly(t *testing.T) {
	checks := 0
	if observeWindowClosure(func() bool { checks++; return false }, func() {}, 4) {
		t.Fatal("phantom browser window")
	}
	if checks != 4 {
		t.Fatalf("expected four startup checks, got %d", checks)
	}
}

func TestDesktopServerNotKilledByChromiumHandoff(t *testing.T) {
	// The exact failure visible in the user screenshot: browser helper
	// exits but authenticated UI heartbeats continue in a detached window.
	active := browserObservation{BrowserProcessExited: true, LeaseSeen: true, LeaseIdle: 5 * time.Second, Elapsed: time.Minute}
	if stopDesktopBackend(active) {
		t.Fatal("browser process exit killed live UI")
	}
	active.WindowEver = true
	active.WindowPresent = true
	if stopDesktopBackend(active) {
		t.Fatal("live window was mistaken for a closed app")
	}
	active.WindowPresent = false
	active.WindowMisses = 10
	active.LeaseIdle = 6 * time.Second
	if stopDesktopBackend(active) {
		t.Fatal("fresh heartbeat should override missing-window detection")
	}
	active.LeaseIdle = 21 * time.Second
	active.LeaseClosing = true
	if !stopDesktopBackend(active) {
		t.Fatal("closed observed window should shut down")
	}
}
func TestDetachedWindowLifecycleFallback(t *testing.T) {
	p := browserObservation{BrowserProcessExited: true, LeaseSeen: true, LeaseIdle: 110 * time.Second, Elapsed: 4 * time.Minute}
	if stopDesktopBackend(p) {
		t.Fatal("should not time out a backgrounded window too early")
	}
	p.LeaseIdle = 15*time.Minute + time.Second
	if stopDesktopBackend(p) {
		t.Fatal("a stale lease alone must not shut down a possibly visible research window")
	}
	p.WindowEver = true
	p.WindowMisses = 6
	p.LeaseIdle = 21 * time.Second
	p.LeaseClosing = true
	if !stopDesktopBackend(p) {
		t.Fatal("authenticated closing signal must work")
	}
	p.LeaseSeen = false
	p.WindowEver = false
	p.WindowMisses = 0
	p.LeaseClosing = false
	p.Elapsed = 30 * time.Second
	if stopDesktopBackend(p) {
		t.Fatal("startup must not stop before webview has time to load")
	}
	p.Elapsed = 121 * time.Second
	if !stopDesktopBackend(p) {
		t.Fatal("failed initial browser launch should eventually stop")
	}
}

func TestSleepResumeCannotKillVisibleApp(t *testing.T) {
	p := browserObservation{BrowserProcessExited: true, WindowEver: true, WindowPresent: true,
		LeaseSeen: true, LeaseIdle: 6 * time.Hour, Elapsed: 8 * time.Hour, LeaseClosing: true}
	if stopDesktopBackend(p) {
		t.Fatal("visible application was killed on sleep/resume")
	}
}

func TestAutomaticInstallWaitsForDownloads(t *testing.T) {
	cases := []struct{ requested, downloading, canClose bool }{
		{false, false, false}, {false, true, false}, {true, true, false}, {true, false, true},
	}
	for _, item := range cases {
		if automaticInstallMayClose(item.requested, item.downloading) != item.canClose {
			t.Errorf("auto install policy failed for %+v", item)
		}
	}
}
