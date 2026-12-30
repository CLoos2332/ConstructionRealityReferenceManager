//go:build windows

// Native Windows GUI-subsystem launcher: no console, no Unreal integration.
// Starts the existing local Python research service and opens a dedicated Edge/Chrome app window.
// Closing that window sends an authenticated loopback shutdown and releases the backend.
package main

import (
	"bufio"
	"context"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	urlpkg "net/url"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"syscall"
	"time"
	"unsafe"
)

var (
	user32               = syscall.NewLazyDLL("user32.dll")
	messageBox           = user32.NewProc("MessageBoxW")
	kernel32             = syscall.NewLazyDLL("kernel32.dll")
	createMutex          = kernel32.NewProc("CreateMutexW")
	closeHandle          = kernel32.NewProc("CloseHandle")
	enumWindows          = user32.NewProc("EnumWindows")
	getWindowText        = user32.NewProc("GetWindowTextW")
	getWindowTextLength  = user32.NewProc("GetWindowTextLengthW")
	isWindowVisible      = user32.NewProc("IsWindowVisible")
	systemParametersInfo = user32.NewProc("SystemParametersInfoW")
	setWindowPos         = user32.NewProc("SetWindowPos")
	postMessage          = user32.NewProc("PostMessageW")
)

func notify(title, detail string, isError bool) {
	flags := uintptr(0x40) // information icon
	if isError {
		flags = 0x10
	}
	caption, _ := syscall.UTF16PtrFromString(title)
	body, _ := syscall.UTF16PtrFromString(detail)
	messageBox.Call(0, uintptr(unsafe.Pointer(body)), uintptr(unsafe.Pointer(caption)), flags)
}

// Chrome/Edge app-mode windows may be created in a different PID and their
// title may contain a browser suffix. Enumerate actual top-level windows,
// rather than comparing one exact title or following a helper process PID.
// Query only visible CRRM windows; the browser helper PID is not a reliable
// way to identify the actual Chromium app-mode window.
func desktopWindowHandles() []uintptr {
	handles := []uintptr{}
	callback := syscall.NewCallback(func(hwnd uintptr, _ uintptr) uintptr {
		visible, _, _ := isWindowVisible.Call(hwnd)
		if visible == 0 {
			return 1
		}
		n, _, _ := getWindowTextLength.Call(hwnd)
		if n == 0 || n > 1024 {
			return 1
		}
		buf := make([]uint16, n+2)
		chars, _, _ := getWindowText.Call(hwnd, uintptr(unsafe.Pointer(&buf[0])), uintptr(len(buf)))
		if chars == 0 {
			return 1
		}
		title := strings.ToLower(syscall.UTF16ToString(buf))
		if strings.Contains(title, "construction reality") && strings.Contains(title, "reference manager") {
			handles = append(handles, hwnd)
		}
		return 1
	})
	enumWindows.Call(callback, 0)
	return handles
}

func desktopWindowPresent() bool { return len(desktopWindowHandles()) > 0 }

// Distinguish this launcher's window from other simultaneously opened older
// CRRM versions. Only windows created after the start snapshot belong here.
func launchedDesktopWindowHandles(before map[uintptr]bool) []uintptr {
	found := []uintptr{}
	for _, hwnd := range desktopWindowHandles() {
		if !before[hwnd] {
			found = append(found, hwnd)
		}
	}
	return found
}

type winRect struct{ Left, Top, Right, Bottom int32 }

func primaryWorkArea() desktopGeometry {
	var area winRect
	ret, _, _ := systemParametersInfo.Call(0x0030 /* SPI_GETWORKAREA */, 0, uintptr(unsafe.Pointer(&area)), 0)
	if ret == 0 || area.Right <= area.Left || area.Bottom <= area.Top {
		return quarterScreenGeometry(0, 0, 1600, 1000)
	}
	return quarterScreenGeometry(int(area.Left), int(area.Top), int(area.Right-area.Left), int(area.Bottom-area.Top))
}

// Apply initial geometry once to the NEW CRRM browser window, not every tick.
// This respects any later user resizing and does not move stale windows.
func applyStartupGeometry(before map[uintptr]bool, size desktopGeometry) bool {
	for _, hwnd := range desktopWindowHandles() {
		if before[hwnd] {
			continue
		}
		result, _, _ := setWindowPos.Call(hwnd, 0, uintptr(size.X), uintptr(size.Y), uintptr(size.Width), uintptr(size.Height), 0x0004 /* SWP_NOZORDER */)
		if result != 0 {
			return true
		}
	}
	return false
}

func getMutex(library string) (uintptr, bool, error) {
	digest := sha256.Sum256([]byte(strings.ToLower(library)))
	name, _ := syscall.UTF16PtrFromString(`Local\CRRM_` + hex.EncodeToString(digest[:8]))
	handle, _, err := createMutex.Call(0, 0, uintptr(unsafe.Pointer(name)))
	if handle == 0 {
		return 0, false, fmt.Errorf("cannot acquire application lock: %w", err)
	}
	return handle, syscall.GetLastError() == syscall.Errno(183), nil
}

func hidden(cmd *exec.Cmd) *exec.Cmd {
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000 /* CREATE_NO_WINDOW */}
	return cmd
}

func pythonLaunch(appDir string) (string, []string, error) {
	bundled := filepath.Join(appDir, "backend", "CRRMBackend.exe")
	if pathExists(bundled) {
		return bundled, nil, nil
	}
	script := filepath.Join(appDir, "run.py")
	if !pathExists(script) {
		return "", nil, errors.New("missing research backend; reinstall the full application folder")
	}
	portable := filepath.Join(appDir, "runtime", "python.exe")
	choices := [][]string{}
	if pathExists(portable) {
		choices = append(choices, []string{portable})
	}
	choices = append(choices, []string{"py", "-3"}, []string{"python"})
	for _, choice := range choices {
		ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		args := append(append([]string{}, choice[1:]...), "-c", "import sys,sqlite3; assert sys.version_info >= (3,11)")
		check := hidden(exec.CommandContext(ctx, choice[0], args...))
		err := check.Run()
		cancel()
		if err == nil {
			return choice[0], append(append([]string{}, choice[1:]...), script), nil
		}
	}
	return "", nil, errors.New("Python 3.11 or newer was not found. Your earlier Python 3.12.10 installation should work; verify py --version in PowerShell")
}

func browserPath() string {
	for _, base := range []string{os.Getenv("PROGRAMFILES(X86)"), os.Getenv("PROGRAMFILES"), os.Getenv("LOCALAPPDATA")} {
		if base == "" {
			continue
		}
		for _, relative := range []string{`Microsoft\Edge\Application\msedge.exe`, `Google\Chrome\Application\chrome.exe`} {
			candidate := filepath.Join(base, relative)
			if pathExists(candidate) {
				return candidate
			}
		}
	}
	for _, exe := range []string{"msedge.exe", "chrome.exe"} {
		if result, e := exec.LookPath(exe); e == nil {
			return result
		}
	}
	return ""
}

func randomSecret() (string, error) {
	b := make([]byte, 32)
	if _, err := rand.Read(b); err != nil {
		return "", err
	}
	return hex.EncodeToString(b), nil
}

func logFile(library string) (*os.File, error) {
	logs := filepath.Join(library, "logs")
	if err := os.MkdirAll(logs, 0700); err != nil {
		return nil, err
	}
	file := filepath.Join(logs, "desktop-launcher.log")
	if info, e := os.Stat(file); e == nil && info.Size() > 2*1024*1024 {
		_ = os.Rename(file, file+".old")
	}
	return os.OpenFile(file, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0600)
}

func startBackend(appDir, library, secret, uiToken string, requestedPort int, log io.Writer) (*exec.Cmd, string, <-chan error, error) {
	program, prefix, err := pythonLaunch(appDir)
	if err != nil {
		return nil, "", nil, err
	}
	args := append(prefix, "--no-browser", "--port", strconv.Itoa(requestedPort), "--data-dir", library)
	cmd := hidden(exec.Command(program, args...))
	cmd.Dir = appDir
	cmd.Env = append(os.Environ(), "PYTHONUNBUFFERED=1", "CRRM_DESKTOP_SHUTDOWN_SECRET="+secret, "CRRM_DESKTOP_UI_TOKEN="+uiToken)
	reader, err := cmd.StdoutPipe()
	if err != nil {
		return nil, "", nil, err
	}
	cmd.Stderr = log
	ready := make(chan string, 1)
	exited := make(chan error, 1)
	if err := cmd.Start(); err != nil {
		return nil, "", nil, fmt.Errorf("backend launch failed: %w", err)
	}
	go func() {
		scanner := bufio.NewScanner(reader)
		scanner.Buffer(make([]byte, 4096), 1024*1024)
		sent := false
		for scanner.Scan() {
			line := scanner.Text()
			fmt.Fprintln(log, line)
			if !sent {
				if url, ok := parseReady(line); ok {
					ready <- url
					sent = true
				}
			}
		}
		if err := scanner.Err(); err != nil {
			fmt.Fprintln(log, "Backend output error:", err)
		}
	}()
	go func() { exited <- cmd.Wait() }()
	timer := time.NewTimer(40 * time.Second)
	defer timer.Stop()
	select {
	case url := <-ready:
		return cmd, url, exited, nil
	case err := <-exited:
		return nil, "", nil, fmt.Errorf("backend quit during startup (%v); see Research Library\\logs\\desktop-launcher.log", err)
	case <-timer.C:
		_ = cmd.Process.Kill()
		return nil, "", nil, errors.New("startup timed out; see Research Library\\logs\\desktop-launcher.log")
	}
}

var localHTTP = &http.Client{Transport: &http.Transport{Proxy: nil}, Timeout: 4 * time.Second}

func verifyBackend(baseURL, library string) error {
	resp, err := localHTTP.Get(baseURL + "api/health")
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	if resp.StatusCode != 200 {
		return fmt.Errorf("backend health status %d", resp.StatusCode)
	}
	var data struct {
		Ok      bool   `json:"ok"`
		DataDir string `json:"data_dir"`
		Version string `json:"version"`
	}
	if err := json.NewDecoder(io.LimitReader(resp.Body, 65536)).Decode(&data); err != nil {
		return err
	}
	if !data.Ok || !strings.EqualFold(filepath.Clean(data.DataDir), filepath.Clean(library)) {
		return errors.New("backend library does not match the selected local research folder")
	}
	return nil
}

// The UI's authenticated lease, not Edge's helper process PID, determines
// whether the user-facing application is still alive.
type desktopLease struct {
	Seen             bool   `json:"seen"`
	Count            int64  `json:"count"`
	IdleMS           *int64 `json:"idle_ms"`
	Closing          bool   `json:"closing"`
	InstallRequested bool   `json:"install_requested"`
	DownloadsActive  bool   `json:"downloads_active"`
}

func readDesktopLease(baseURL string) (desktopLease, error) {
	var state desktopLease
	resp, err := localHTTP.Get(baseURL + "api/desktop/lease")
	if err != nil {
		return state, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != 200 {
		return state, fmt.Errorf("lease service status %d", resp.StatusCode)
	}
	err = json.NewDecoder(io.LimitReader(resp.Body, 16384)).Decode(&state)
	return state, err
}

func shutdownBackend(baseURL, secret string) {
	req, err := http.NewRequest("POST", baseURL+"_desktop/close", strings.NewReader(""))
	if err != nil {
		return
	}
	req.Header.Set("X-CRRM-Desktop-Secret", secret)
	if resp, err := localHTTP.Do(req); err == nil {
		io.Copy(io.Discard, resp.Body)
		resp.Body.Close()
	}
}
func exitBackend(cmd *exec.Cmd, exited <-chan error, baseURL, secret string) {
	if cmd == nil {
		return
	}
	if baseURL != "" {
		shutdownBackend(baseURL, secret)
	}
	select {
	case <-exited:
	case <-time.After(7 * time.Second):
		_ = cmd.Process.Kill()
		select {
		case <-exited:
		case <-time.After(2 * time.Second):
		}
	}
}

func main() {
	runtime.LockOSThread() // Windows GUI ownership remains in the primary OS thread.
	exe, err := os.Executable()
	if err != nil {
		notify("Reference Manager", err.Error(), true)
		return
	}
	appDir := filepath.Dir(exe)
	library, err := chooseLibrary(appDir, os.Getenv("LOCALAPPDATA"), os.Getenv("CRRM_DATA_DIR"))
	if err != nil {
		notify("Reference Manager — Invalid Library", err.Error(), true)
		return
	}
	if err = os.MkdirAll(library, 0700); err != nil {
		notify("Reference Manager — Storage Error", err.Error(), true)
		return
	}
	mutex, already, err := getMutex(library)
	if err != nil {
		notify("Reference Manager", err.Error(), true)
		return
	}
	defer closeHandle.Call(mutex)
	if already {
		notify("Reference Manager", "The Reference Manager is already running. Switch to the existing window.", false)
		return
	}
	logger, err := logFile(library)
	if err != nil {
		notify("Reference Manager", err.Error(), true)
		return
	}
	defer logger.Close()
	fmt.Fprintln(logger, "--- Starting CRRM Desktop", time.Now().Format(time.RFC3339), "---")
	browser := browserPath()
	if browser == "" {
		notify("Reference Manager — Browser Missing", "Microsoft Edge or Google Chrome is required to display the app window. Install Edge/Chrome and retry.", true)
		return
	}
	secret, err := randomSecret()
	if err != nil {
		notify("Reference Manager", err.Error(), true)
		return
	}
	uiToken, err := randomSecret()
	if err != nil {
		notify("Reference Manager", "Unable to create desktop session: "+err.Error(), true)
		return
	}
	backend, url, exited, err := startBackend(appDir, library, secret, uiToken, 0, logger)
	if err != nil {
		fmt.Fprintln(logger, err)
		notify("Reference Manager — Cannot Start", err.Error(), true)
		return
	}
	defer func() {
		if backend != nil {
			exitBackend(backend, exited, url, secret)
		}
	}()
	if err := verifyBackend(url, library); err != nil {
		fmt.Fprintln(logger, err)
		notify("Reference Manager — Startup Check Failed", err.Error(), true)
		return
	}
	// A desktop launch initiates a verified official-release check in parallel
	// with opening the research UI. A missing feed/offline network is nonfatal.
	// The check never bypasses Windows SmartScreen or downloads unknown apps.
	updateContext, cancelUpdate := context.WithCancel(context.Background())
	defer cancelUpdate()
	go func() {
		if checkErr := runLaunchUpdateCheck(updateContext, url, uiToken, localHTTP, 750*time.Millisecond); checkErr != nil && updateContext.Err() == nil {
			fmt.Fprintln(logger, "Automatic startup update check ended:", checkErr)
		}
	}()
	profileRoot := os.Getenv("LOCALAPPDATA")
	if profileRoot == "" {
		profileRoot = library
	}
	// A unique per-launch browser profile is critical. With one persistent
	// profile, Edge can reuse a previously running process: the new child then
	// exits immediately and we incorrectly shut down the local research server
	// while its UI window remains visible ("Failed to fetch").
	profile := filepath.Join(profileRoot, "ConstructionRealityReferenceManager", "BrowserSessions", fmt.Sprintf("session-%d-%s", os.Getpid(), secret[:12]))
	if err := os.MkdirAll(profile, 0700); err != nil {
		notify("Reference Manager", err.Error(), true)
		return
	}
	size := primaryWorkArea()
	existingWindows := map[uintptr]bool{}
	for _, hwnd := range desktopWindowHandles() {
		existingWindows[hwnd] = true
	}
	browserCmd := exec.Command(browser, "--app="+url,
		fmt.Sprintf("--window-size=%d,%d", size.Width, size.Height),
		fmt.Sprintf("--window-position=%d,%d", size.X, size.Y),
		"--user-data-dir="+profile, "--no-first-run", "--no-default-browser-check", "--disable-background-mode")
	fmt.Fprintf(logger, "Initial window: %dx%d at (%d,%d)\n", size.Width, size.Height, size.X, size.Y)
	browserStart := time.Now()
	if err := browserCmd.Start(); err != nil {
		fmt.Fprintln(logger, err)
		notify("Reference Manager — Window Failed", err.Error(), true)
		return
	}
	// Chromium sometimes immediately detaches the browser window into a
	// different process. We do NOT close the local server on Cmd.Wait().
	browserDone := make(chan error, 1)
	go func() { browserDone <- browserCmd.Wait() }()
	browserGone := false
	windowEver := false
	missedWindows := 0
	leaseEver := false
	initialGeometryApplied := false
	tick := time.NewTicker(2 * time.Second)
	defer tick.Stop()
	fmt.Fprintln(logger, "Desktop supervisor active: browser handoff cannot stop the local server; waiting for authenticated UI lease.")
monitor:
	for {
		select {
		case exitErr := <-exited:
			backend = nil // Process already exited: do not wait twice.
			fmt.Fprintln(logger, "Unexpected local research server exit:", exitErr)
			// Restart on the SAME port and with the SAME UI token, so the
			// existing browser window can reconnect without losing its work.
			previous, parseErr := urlpkg.Parse(url)
			port := 0
			if parseErr == nil {
				port, _ = strconv.Atoi(previous.Port())
			}
			recovered := false
			if port > 0 {
				for attempt := 1; attempt <= 3; attempt++ {
					time.Sleep(time.Duration(attempt) * time.Second)
					fmt.Fprintf(logger, "Backend recovery attempt %d on port %d\n", attempt, port)
					candidate, newURL, candidateExited, startErr := startBackend(appDir, library, secret, uiToken, port, logger)
					if startErr != nil {
						fmt.Fprintln(logger, "Recovery startup failed:", startErr)
						continue
					}
					if newURL != url {
						exitBackend(candidate, candidateExited, newURL, secret)
						continue
					}
					if err := verifyBackend(newURL, library); err != nil {
						exitBackend(candidate, candidateExited, newURL, secret)
						continue
					}
					backend = candidate
					exited = candidateExited
					recovered = true
					fmt.Fprintln(logger, "Local server recovered on original port")
					break
				}
			}
			if recovered {
				continue
			}
			notify("Reference Manager — Local Service Stopped", "The server could not be restarted automatically. Close this window and run CRRM Offline Repair.exe to update without depending on the server. Research data is safe.", true)
			return
		case browserErr := <-browserDone:
			browserGone = true
			browserDone = nil
			fmt.Fprintln(logger, "Browser helper process finished (not proof the window closed):", browserErr)
		case <-tick.C:
			present := len(launchedDesktopWindowHandles(existingWindows)) > 0
			if present && !initialGeometryApplied && time.Since(browserStart) < 20*time.Second {
				if applyStartupGeometry(existingWindows, size) {
					initialGeometryApplied = true
					fmt.Fprintln(logger, "Applied quarter-screen initial window geometry")
				}
			}
			if present {
				windowEver = true
				missedWindows = 0
			} else {
				missedWindows++
			}
			lease, leaseErr := readDesktopLease(url)
			if leaseErr != nil {
				// If the server has stopped or is temporarily busy, don't
				// classify this as an application-window-close event.
				fmt.Fprintln(logger, "UI lease check failed:", leaseErr)
				continue
			}
			leaseEver = leaseEver || lease.Seen
			if lease.InstallRequested {
				if !automaticInstallMayClose(lease.InstallRequested, lease.DownloadsActive) {
					fmt.Fprintln(logger, "Auto-update waits for active YouTube downloads to finish")
				} else if present {
					for _, hwnd := range launchedDesktopWindowHandles(existingWindows) {
						postMessage.Call(hwnd, 0x0010 /* WM_CLOSE */, 0, 0)
					}
					fmt.Fprintln(logger, "Verified automatic update requested; closing desktop window before installation")
				} else {
					fmt.Fprintln(logger, "Verified automatic update requested; window already closed")
					break monitor
				}
			}
			elapsed := time.Since(browserStart)
			observation := browserObservation{
				WindowEver: windowEver, WindowPresent: present,
				WindowMisses: missedWindows, BrowserProcessExited: browserGone,
				LeaseSeen: lease.Seen, LeaseClosing: lease.Closing,
				Elapsed: elapsed,
			}
			if lease.IdleMS != nil {
				observation.LeaseIdle = time.Duration(*lease.IdleMS) * time.Millisecond
			}
			if stopDesktopBackend(observation) {
				fmt.Fprintln(logger, "Desktop window ended or authenticated UI heartbeat expired; stopping backend. Lease previously seen:", leaseEver)
				break monitor
			}
		}
	}
	exitBackend(backend, exited, url, secret)
	// Session-only browser data is safe to remove after shutdown.
	if err := os.RemoveAll(profile); err != nil {
		fmt.Fprintln(logger, "Browser session cleanup postponed:", err)
	}

	backend = nil
	if pathExists(filepath.Join(library, "updates", "pending.json")) {
		if err := launchUpdater(appDir, library, logger); err != nil {
			fmt.Fprintln(logger, "Update launch failed:", err)
			notify("Reference Manager — Update Could Not Start", err.Error()+"\nYour library has not been changed.", true)
		}
	}
}

// Launch the update helper from Research Library so it can replace its own
// original binary and the application EXE after this process exits.
func launchUpdater(appDir, library string, log io.Writer) error {
	source := filepath.Join(appDir, "CRRM Update Helper.exe")
	if !pathExists(source) {
		return errors.New("update helper is missing from installation; research files are safe")
	}
	target := filepath.Join(library, "updates", fmt.Sprintf("CRRM-Updater-%d.exe", os.Getpid()))
	src, err := os.Open(source)
	if err != nil {
		return err
	}
	defer src.Close()
	dst, err := os.OpenFile(target, os.O_CREATE|os.O_TRUNC|os.O_WRONLY, 0600)
	if err != nil {
		return err
	}
	if _, err = io.Copy(dst, src); err != nil {
		dst.Close()
		return err
	}
	if err = dst.Close(); err != nil {
		return err
	}
	cmd := exec.Command(target, "--app", appDir, "--library", library, "--parent", strconv.Itoa(os.Getpid()))
	cmd.Dir = library
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000}
	if err = cmd.Start(); err != nil {
		return err
	}
	fmt.Fprintln(log, "Update helper started; will install after desktop process exits.")
	return cmd.Process.Release()
}
