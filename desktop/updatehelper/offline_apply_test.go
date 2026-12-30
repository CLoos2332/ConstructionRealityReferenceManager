package main

import (
	"bytes"
	"os"
	"path/filepath"
	"testing"
)

func TestOfflineRepairOldInstallWithResearchPreserved(t *testing.T) {
	dir := t.TempDir()
	app := filepath.Join(dir, "CRRM-old")
	lib := filepath.Join(dir, "Research Library")
	os.MkdirAll(filepath.Join(app, "crrm"), 0700)
	os.MkdirAll(lib, 0700)
	os.WriteFile(filepath.Join(app, "crrm", "__init__.py"), []byte("VERSION='0.3.4'"), 0600)
	os.WriteFile(filepath.Join(app, "run.py"), []byte("old"), 0600)
	os.WriteFile(filepath.Join(app, "Construction Reality Reference Manager.exe"), []byte("old exe"), 0600)
	data := []byte("precious notes and videos data; do not modify")
	os.WriteFile(filepath.Join(lib, "research.sqlite3"), data, 0600)
	os.MkdirAll(filepath.Join(lib, "media"), 0700)
	os.WriteFile(filepath.Join(lib, "media", "saved.mp4"), []byte("video"), 0600)
	release := mkZip(t, dir, "0.3.7", map[string][]byte{
		"crrm/__init__.py": []byte("VERSION='0.3.7'"),
		"run.py":           []byte("new"),
		"Construction Reality Reference Manager.exe": []byte("new exe"),
		"CRRM Offline Repair.exe":                    []byte("generic repair tool"),
	})
	version, err := stageAndApplyOffline(app, lib, release)
	if err != nil || version != "0.3.7" {
		t.Fatalf("offline repair failed: %q %v", version, err)
	}
	check := func(path string, want []byte) {
		t.Helper()
		v, e := os.ReadFile(path)
		if e != nil || !bytes.Equal(v, want) {
			t.Fatalf("file %s modified/missing: %s %v", path, v, e)
		}
	}
	check(filepath.Join(lib, "research.sqlite3"), data)
	check(filepath.Join(lib, "media", "saved.mp4"), []byte("video"))
	check(filepath.Join(app, "run.py"), []byte("new"))
	check(filepath.Join(app, "CRRM Offline Repair.exe"), []byte("generic repair tool"))
	// A version that is already current is not altered.
	if _, err = stageAndApplyOffline(app, lib, release); err == nil {
		t.Fatal("accepted identical release")
	}
}
func TestOfflineRepairRejectsCorruptZipAndPreservesData(t *testing.T) {
	dir := t.TempDir()
	app := filepath.Join(dir, "old")
	lib := filepath.Join(dir, "library")
	os.MkdirAll(filepath.Join(app, "crrm"), 0700)
	os.MkdirAll(lib, 0700)
	os.WriteFile(filepath.Join(app, "crrm", "__init__.py"), []byte("VERSION='0.3.4'"), 0600)
	os.WriteFile(filepath.Join(app, "run.py"), []byte("old"), 0600)
	os.WriteFile(filepath.Join(lib, "research.sqlite3"), []byte("safe"), 0600)
	archive := mkZip(t, dir, "0.3.7", map[string][]byte{
		"crrm/__init__.py": []byte("VERSION='0.3.7'"), "run.py": []byte("new"), "Construction Reality Reference Manager.exe": []byte("new"),
	})
	f, e := os.OpenFile(archive, os.O_APPEND|os.O_WRONLY, 0600)
	if e != nil {
		t.Fatal(e)
	}
	f.WriteString("corrupt trailer")
	f.Close()
	// Use an actually invalid manifest by shortening the archive.
	os.WriteFile(archive, []byte("not a zip"), 0600)
	if _, err := stageAndApplyOffline(app, lib, archive); err == nil {
		t.Fatal("accepted invalid ZIP")
	}
	got, _ := os.ReadFile(filepath.Join(app, "run.py"))
	if string(got) != "old" {
		t.Fatal("damaged old code")
	}
	got, _ = os.ReadFile(filepath.Join(lib, "research.sqlite3"))
	if string(got) != "safe" {
		t.Fatal("damaged database")
	}
}
