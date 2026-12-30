package main

import (
	"errors"
	"fmt"
	"net"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"time"
)

// Parse only the loopback address printed by our local research backend.
// Never accept a web address returned by an untrusted process or log line.
var readyLine = regexp.MustCompile(`^App URL:\s*(http://127\.0\.0\.1:[0-9]{1,5}/)\s*$`)

func parseReady(line string) (string, bool) {
	match := readyLine.FindStringSubmatch(strings.TrimSpace(line))
	if len(match) != 2 {
		return "", false
	}
	address, err := url.Parse(match[1])
	if err != nil || address.Path != "/" || address.RawQuery != "" || address.Fragment != "" {
		return "", false
	}
	host, port, err := net.SplitHostPort(address.Host)
	if err != nil || host != "127.0.0.1" {
		return "", false
	}
	n, err := strconv.Atoi(port)
	return address.String(), err == nil && n > 0 && n < 65536
}

func insideGameProject(path string) bool {
	normalized := strings.ToLower(strings.TrimRight(strings.ReplaceAll(strings.TrimSpace(path), "/", `\`), `\`))
	base := `c:\unrealprojects\poolconstructionsimulator`
	return normalized == base || strings.HasPrefix(normalized, base+`\`)
}

// All non-overridden desktop installations now use ONE stable data directory.
// Older per-release sibling libraries remain untouched and are discovered by
// the recovery tool. Never choose an empty release-local folder over old data.
func chooseLibrary(appDir, localAppData, override string) (string, error) {
	var destination string
	if override != "" {
		destination = override
	} else if localAppData != "" {
		destination = filepath.Join(localAppData, "ConstructionRealityReferenceManager", "Research Library")
	} else {
		return "", errors.New("LOCALAPPDATA is required for a permanent Research Library location (or set CRRM_DATA_DIR explicitly)")
	}
	abs, err := filepath.Abs(destination)
	if err != nil {
		return "", fmt.Errorf("invalid research library folder: %w", err)
	}
	if insideGameProject(abs) {
		return "", errors.New("the research library cannot be placed inside the Unreal Engine game project")
	}
	return abs, nil
}

func pathExists(path string) bool { _, err := os.Stat(path); return err == nil }

// observeWindowClosure handles Chromium launchers that detach from the real
// app-mode window. A detached helper process must not shut down the service
// while the real window remains on screen. The probe and sleep callbacks make
// this supervision logic unit-testable on Linux without Win32 APIs.
func observeWindowClosure(probe func() bool, sleep func(), startupChecks int) bool {
	if startupChecks < 1 {
		startupChecks = 1
	}
	present := false
	for i := 0; i < startupChecks; i++ {
		if probe() {
			present = true
			break
		}
		if i+1 < startupChecks {
			sleep()
		}
	}
	if !present {
		return false
	}
	for probe() {
		sleep()
	}
	return true
}

// Browser process exit is NOT the same as user window closure. Edge may
// hand an app-mode window to another process and exit its initial launcher.
// The only strong signals are an authenticated pagehide, or an observed
// window disappearing after heartbeats stop. For browsers that detach before
// Win32 can identify their window, a generous idle fallback avoids orphan
// background servers without prematurely killing an active interface.
type browserObservation struct {
	WindowEver           bool
	WindowPresent        bool
	WindowMisses         int
	BrowserProcessExited bool
	LeaseSeen            bool
	LeaseClosing         bool
	LeaseIdle            time.Duration
	Elapsed              time.Duration
}

func stopDesktopBackend(o browserObservation) bool {
	// The Chromium helper PID and idle browser timers are not lifecycle
	// signals. An active research window may have a stale heartbeat after
	// a download, suspended tab, OS sleep, or a long recovery scan.
	if o.WindowPresent {
		return false
	}
	// Require an explicit authenticated pagehide/close AND confirmation
	// the app window has disappeared before terminating the Python service.
	if o.LeaseClosing && o.LeaseSeen && o.LeaseIdle >= 10*time.Second {
		if o.WindowEver && o.WindowMisses >= 6 {
			return true
		}
		if !o.WindowEver && o.BrowserProcessExited {
			return true
		}
	}
	// Browser failed before displaying even one page. The backend can exit
	// once, and only once, we know it never reached the user interface.
	if o.BrowserProcessExited && !o.WindowEver && !o.LeaseSeen && o.Elapsed >= 2*time.Minute {
		return true
	}
	// Never infer a close merely from a missing title/old heartbeat. This
	// trades potential orphan processes for preservation of active research.
	return false
}

// Window geometry is derived from the usable desktop area rather than an
// arbitrary fixed pixel size. Half the width times half the height is one
// quarter of the screen, while minimums keep the downloader usable on laptops.
type desktopGeometry struct{ X, Y, Width, Height int }

func quarterScreenGeometry(left, top, workWidth, workHeight int) desktopGeometry {
	if workWidth <= 0 || workHeight <= 0 {
		return desktopGeometry{X: left, Y: top, Width: 800, Height: 550}
	}
	width, height := workWidth/2, workHeight/2
	// Do not make the app unusably small on low-resolution displays.
	if width < 700 {
		width = 700
	}
	if height < 430 {
		height = 430
	}
	if width > workWidth-24 {
		width = workWidth - 24
	}
	if height > workHeight-24 {
		height = workHeight - 24
	}
	return desktopGeometry{X: left + (workWidth-width)/2, Y: top + (workHeight-height)/2, Width: width, Height: height}
}

// An update may close the desktop only after queued/in-progress downloads have
// finished. It must not interrupt a user's active video transfer.
func automaticInstallMayClose(installRequested, downloadsActive bool) bool {
	return installRequested && !downloadsActive
}
