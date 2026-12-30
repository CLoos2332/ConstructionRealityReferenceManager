package main

import (
	"bytes"
	"os"
	"path/filepath"
	"testing"
)

// CRRM_RELEASE_ARCHIVE permits verifying an actual release ZIP, not merely a
// synthetic manifest, against a disposable older app and populated library.
func TestRealReleaseUpgradesWithoutTouchingOldLibrary(t *testing.T) {
	archive := os.Getenv("CRRM_RELEASE_ARCHIVE")
	if archive == "" {
		t.Skip("Set CRRM_RELEASE_ARCHIVE to validate a complete release")
	}
	reader, rel, _, err := readPackage(archive, "0.3.7")
	if err != nil { t.Fatalf("real release package invalid: %v", err) }
	expectedVersion := rel.Version
	reader.Close()
	dir := t.TempDir()
	app := filepath.Join(dir, "InstalledCRRM")
	legacy := filepath.Join(app, "Research Library")
	if err := os.MkdirAll(filepath.Join(app, "crrm"), 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(legacy, 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(app, "crrm", "__init__.py"), []byte("VERSION = '0.3.7'\n"), 0644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(app, "Construction Reality Reference Manager.exe"), []byte("old executable"), 0644); err != nil {
		t.Fatal(err)
	}
	oldDB := []byte("an older research database that must not be replaced")
	oldMedia := []byte("original downloaded pool installation video")
	if err := os.WriteFile(filepath.Join(legacy, "research.sqlite3"), oldDB, 0644); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(filepath.Join(legacy, "media"), 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(legacy, "media", "video.mp4"), oldMedia, 0644); err != nil {
		t.Fatal(err)
	}
	version, err := stageAndApplyOffline(app, legacy, archive)
	if err != nil {
		t.Fatalf("actual archive could not update old app: %v", err)
	}
	if version != expectedVersion {
		t.Fatalf("unexpected updated version %s (expected %s)", version, expectedVersion)
	}
	data, err := os.ReadFile(filepath.Join(app, "crrm", "__init__.py"))
	if err != nil || !bytes.Contains(data, []byte(expectedVersion)) {
		t.Fatalf("application not updated: %v", err)
	}
	data, err = os.ReadFile(filepath.Join(legacy, "research.sqlite3"))
	if err != nil || !bytes.Equal(data, oldDB) {
		t.Fatal("updater changed original research database")
	}
	data, err = os.ReadFile(filepath.Join(legacy, "media", "video.mp4"))
	if err != nil || !bytes.Equal(data, oldMedia) {
		t.Fatal("updater changed existing video")
	}
}
