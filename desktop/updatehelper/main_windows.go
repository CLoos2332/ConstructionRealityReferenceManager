//go:build windows && !offline && !embedded

package main

import (
	"flag"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
	"time"
	"unsafe"
)

func alert(msg string) {
	dll := syscall.NewLazyDLL("user32.dll")
	proc := dll.NewProc("MessageBoxW")
	body, _ := syscall.UTF16PtrFromString(msg)
	head, _ := syscall.UTF16PtrFromString("Reference Manager Update")
	proc.Call(0, uintptr(unsafe.Pointer(body)), uintptr(unsafe.Pointer(head)), uintptr(0x40))
}
func waitForParent(pid int) {
	if pid <= 0 {
		return
	}
	k := syscall.NewLazyDLL("kernel32.dll")
	handle, _, _ := k.NewProc("OpenProcess").Call(0x00100000, 0, uintptr(pid))
	if handle != 0 {
		k.NewProc("WaitForSingleObject").Call(handle, 30000)
		k.NewProc("CloseHandle").Call(handle)
	} else {
		time.Sleep(1800 * time.Millisecond)
	}
}
func main() {
	app := flag.String("app", "", "application root")
	lib := flag.String("library", "", "separate research library")
	parent := flag.Int("parent", 0, "launcher process id")
	flag.Parse()
	if *app == "" || *lib == "" {
		return
	}
	waitForParent(*parent)
	// Update result is always stored in the library, including failed installations.
	version, err := applyPending(*app, *lib)
	if err != nil {
		writeResult(*lib, version, false, err.Error())
		alert("Could not install the update. Your research library was not modified.\n\n" + err.Error())
	} else {
		writeResult(*lib, version, true, fmt.Sprintf("Updated to v%s. Prior application code is backed up under Research Library\\updates\\backups.", version))
	}
	exe := filepath.Join(*app, "Construction Reality Reference Manager.exe")
	cmd := exec.Command(exe)
	cmd.Dir = *app
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
	if e := cmd.Start(); e != nil {
		alert("Restart Reference Manager from your Desktop shortcut.\n\n" + e.Error())
	}
	_ = os.Remove(os.Args[0]) // Windows may keep in-use executable locked; safe if it fails.
}
