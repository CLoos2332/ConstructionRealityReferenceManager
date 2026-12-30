//go:build windows

package main

import (
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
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

const launcherFile = "Construction Reality Reference Manager.exe"

var (
	winUser32      = syscall.NewLazyDLL("user32.dll")
	winMessage     = winUser32.NewProc("MessageBoxW")
	winFileDialog  = syscall.NewLazyDLL("comdlg32.dll").NewProc("GetOpenFileNameW")
	winOpenMutex   = syscall.NewLazyDLL("kernel32.dll").NewProc("OpenMutexW")
	winCloseHandle = syscall.NewLazyDLL("kernel32.dll").NewProc("CloseHandle")
)

func ask(head, body string, yesNo bool) int {
	t, _ := syscall.UTF16PtrFromString(head)
	s, _ := syscall.UTF16PtrFromString(body)
	flag := uintptr(0x40)
	if yesNo {
		flag |= 0x3
	} // MB_YESNOCANCEL
	result, _, _ := winMessage.Call(0, uintptr(unsafe.Pointer(s)), uintptr(unsafe.Pointer(t)), flag)
	return int(result)
}

type openFileName struct {
	Size            uint32
	Owner           uintptr
	Instance        uintptr
	Filter          *uint16
	CustomFilter    *uint16
	MaxCustomFilter uint32
	FilterIndex     uint32
	File            *uint16
	MaxFile         uint32
	FileTitle       *uint16
	MaxFileTitle    uint32
	InitialDir      *uint16
	Title           *uint16
	Flags           uint32
	FileOffset      uint16
	FileExtension   uint16
	DefaultExt      *uint16
	CustData        uintptr
	Hook            uintptr
	TemplateName    *uint16
	Reserved        uintptr
	Reserved32      uint32
	FlagsEx         uint32
}

func chooseFile(title string, zipOnly bool) (string, error) {
	// Native Windows file picker; no Python, HTTP, browser, or PowerShell required.
	buf := make([]uint16, 32768)
	filter := "Applications (*.exe)\x00*.exe\x00\x00"
	if zipOnly {
		filter = "Reference Manager releases (*.zip)\x00*.zip\x00\x00"
	}
	// Windows multi-string filters contain embedded NUL characters. The
	// syscall.UTF16PtrFromString helper rejects them, so encode explicitly.
	wideFilter := make([]uint16, 0, len(filter)+1)
	for _, r := range filter {
		wideFilter = append(wideFilter, uint16(r))
	}
	t, _ := syscall.UTF16PtrFromString(title)
	opts := openFileName{File: &buf[0], MaxFile: uint32(len(buf)), Filter: &wideFilter[0], Title: t,
		Flags: 0x00080000 /* OFN_EXPLORER */ | 0x00001000 /* OFN_FILEMUSTEXIST */ | 0x00000800 /* OFN_PATHMUSTEXIST */}
	opts.Size = uint32(unsafe.Sizeof(opts))
	ret, _, _ := winFileDialog.Call(uintptr(unsafe.Pointer(&opts)))
	runtime.KeepAlive(wideFilter)
	if ret == 0 {
		return "", errors.New("File selection cancelled")
	}
	return syscall.UTF16ToString(buf), nil
}

func shortcutTarget() string {
	// Examine ONLY the expected shortcut; never scan or alter arbitrary files.
	// Standard Windows COM shortcut resolution is provided by PowerShell.
	ps := `$desktop=[Environment]::GetFolderPath('DesktopDirectory');$p=Join-Path $desktop 'Construction Reality Reference Manager.lnk';if(Test-Path -LiteralPath $p){$w=New-Object -ComObject WScript.Shell;$s=$w.CreateShortcut($p);Write-Output $s.TargetPath}`
	cmd := exec.Command("powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps)
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000}
	output, err := cmd.Output()
	if err != nil {
		return ""
	}
	path := strings.TrimSpace(string(output))
	if strings.EqualFold(filepath.Base(path), launcherFile) {
		if st, e := os.Stat(path); e == nil && !st.IsDir() {
			return path
		}
	}
	return ""
}
func chooseInstalledApplication() (string, error) {
	path := shortcutTarget()
	if path != "" {
		current := getCurrentVersion(filepath.Dir(path))
		result := ask("Reference Manager - Offline Repair", fmt.Sprintf("The desktop shortcut currently opens:\n\n%s\n\nInstalled version: v%s\n\nUpdate THIS existing installation?\n\nYes: continue | No: browse to another installation | Cancel: stop", path, current), true)
		if result == 2 {
			return "", errors.New("Cancelled")
		}
		if result == 6 {
			return path, nil
		}
	}
	for {
		selected, err := chooseFile("Choose your EXISTING Construction Reality Reference Manager.exe", false)
		if err != nil {
			return "", err
		}
		if strings.EqualFold(filepath.Base(selected), launcherFile) {
			if getCurrentVersion(filepath.Dir(selected)) != "" {
				return selected, nil
			}
		}
		ask("Invalid Application", "Please select your EXISTING Construction Reality Reference Manager.exe, not the updater or the ZIP.", false)
	}
}
func researchLibrary(appDir string) string {
    // Match the actual desktop launcher's permanent library location. The
    // older per-version sibling library is recovered separately, never
    // silently selected as the active database during an update.
    if local := os.Getenv("LOCALAPPDATA"); local != "" {
        return filepath.Join(local, "ConstructionRealityReferenceManager", "Research Library")
    }
    return filepath.Join(appDir, "Research Library")
}
func mutexPresent(lib string) bool {
	sum := sha256.Sum256([]byte(strings.ToLower(lib)))
	n, _ := syscall.UTF16PtrFromString(`Local\CRRM_` + hex.EncodeToString(sum[:8]))
	handle, _, _ := winOpenMutex.Call(0x00100000, 0, uintptr(unsafe.Pointer(n)))
	if handle == 0 {
		return false
	}
	winCloseHandle.Call(handle)
	return true
}
func runOfflineUI(packagePath string) {
	selected, err := chooseInstalledApplication()
	if err != nil {
		return
	}
	appDir, err := filepath.Abs(filepath.Dir(selected))
	if err != nil {
		ask("Repair could not start", err.Error(), false)
		return
	}
	lib := researchLibrary(appDir)
	if insideGame(appDir) || insideGame(lib) {
		ask("Repair blocked", "The Unreal Engine project and its folders cannot be updated by this tool.", false)
		return
	}
	if packagePath == "" {
		packagePath, err = chooseFile("Select the downloaded NEW Reference Manager release ZIP", true)
		if err != nil {
			return
		}
	}
	current := getCurrentVersion(appDir)
	reader, manifest, _, e := readPackage(packagePath, current)
	if e != nil {
		ask("Update rejected", "The release cannot be installed:\n\n"+e.Error()+"\n\nNo application files were changed.", false)
		return
	}
	reader.Close()
	if mutexPresent(lib) {
		ask("Close the app first", "Reference Manager is currently running. Close all its windows, then rerun this Repair tool. Your research has not been changed.", false)
		return
	}
	choice := ask("Confirm offline update", fmt.Sprintf("Update v%s to v%s?\n\nCurrent app: %s\nResearch library: %s\n\nApplication code will be backed up and new files verified. Existing videos, notes, SQLite database and Unreal project will not be replaced.\n\nProceed?", current, manifest.Version, appDir, lib), true)
	if choice != 6 {
		return
	}
	if mutexPresent(lib) {
		ask("Still running", "The app started while you were confirming. Close it and retry.", false)
		return
	}
	// Run from outside the installation folder so the repair EXE itself can
	// be overwritten when the selected installation receives the new version.
	self, _ := os.Executable()
	tmp := filepath.Join(os.TempDir(), fmt.Sprintf("crrm-repair-%d.exe", time.Now().UnixNano()))
	if strings.EqualFold(filepath.Dir(self), appDir) {
		// A self-contained recovery EXE can carry its release in a temp
		// folder. Preserve that source ZIP across process detachment.
		stableArchive := filepath.Join(lib, "updates", fmt.Sprintf("offline-recovery-candidate-%d.zip", time.Now().UnixNano()))
		if err := copyFile(packagePath, stableArchive); err != nil {
			ask("Cannot stage recovery", err.Error(), false)
			return
		}
		packagePath = stableArchive
		if err := copyFile(self, tmp); err != nil {
			ask("Cannot prepare repair", err.Error(), false)
			return
		}
		cmd := exec.Command(tmp, "--detached", "--parent", strconv.Itoa(os.Getpid()), "--app", appDir, "--library", lib, "--zip", packagePath)
		cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000}
		if err := cmd.Start(); err != nil {
			ask("Cannot launch repair", err.Error(), false)
			return
		}
		cmd.Process.Release()
		return
	}
	runOfflineApplyAndRestart(appDir, lib, packagePath)
}
func runOfflineApplyAndRestart(appDir, lib, archive string) {
	v, err := stageAndApplyOffline(appDir, lib, archive)
	if err != nil {
		ask("Repair was not completed", "The installer rejected the update or restored the previous application code. Your research files were not changed.\n\n"+err.Error(), false)
		return
	}
	ask("Update installed", fmt.Sprintf("Reference Manager is now v%s.\n\nYour desktop shortcut points at the same installation, so it should open the new code.\n\nApplication backups are in your Research Library\\updates\\backups.\n\nThe application will now open.", v), false)
	exe := filepath.Join(appDir, launcherFile)
	cmd := exec.Command(exe)
	cmd.Dir = appDir
	if err := cmd.Start(); err != nil {
		ask("Updated, but restart needs help", "The update is installed. Open your normal desktop shortcut.\n"+err.Error(), false)
	} else {
		cmd.Process.Release()
	}
}
