//go:build windows && embedded

package main

import (
	_ "embed"
	"os"
	"path/filepath"
)

//go:embed payload/release.zip
var builtInRelease []byte

func main() {
	temp, err := os.MkdirTemp("", "crrm-selfcontained-recovery-")
	if err != nil {
		ask("Cannot prepare update", err.Error(), false)
		return
	}
	defer os.RemoveAll(temp)
	archive := filepath.Join(temp, "official-release.zip")
	if err := os.WriteFile(archive, builtInRelease, 0600); err != nil {
		ask("Cannot prepare update", err.Error(), false)
		return
	}
	runOfflineUI(archive)
}
