//go:build windows && offline

package main

import (
	"flag"
	"os"
	"syscall"
	"time"
)

func main() {
	archive := flag.String("zip", "", "downloaded release archive")
	app := flag.String("app", "", "existing installed application directory")
	library := flag.String("library", "", "existing research library")
	detached := flag.Bool("detached", false, "called from self-copy outside installation directory")
	parent := flag.Int("parent", 0, "original updater process ID")
	flag.Parse()
	if *detached && *app != "" && *library != "" && *archive != "" {
		if *parent > 0 {
			kernel := syscall.NewLazyDLL("kernel32.dll")
			handle, _, _ := kernel.NewProc("OpenProcess").Call(0x00100000, 0, uintptr(*parent))
			if handle != 0 {
				kernel.NewProc("WaitForSingleObject").Call(handle, 30000)
				kernel.NewProc("CloseHandle").Call(handle)
			} else {
				time.Sleep(1800 * time.Millisecond)
			}
		}
		runOfflineApplyAndRestart(*app, *library, *archive)
		os.Remove(os.Args[0])
		return
	}
	runOfflineUI(*archive)
}
