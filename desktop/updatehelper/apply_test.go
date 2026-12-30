package main

import (
	"archive/zip"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func mkZip(t *testing.T, dir, version string, changes map[string][]byte) string {
	t.Helper()
	p := filepath.Join(dir, "release.zip")
	f, e := os.Create(p)
	if e != nil {
		t.Fatal(e)
	}
	z := zip.NewWriter(f)
	checks := map[string]string{}
	for n, b := range changes {
		sum := sha256.Sum256(b)
		checks[n] = hex.EncodeToString(sum[:])
		w, _ := z.Create("ConstructionRealityReferenceManager_v" + version + "/" + n)
		w.Write(b)
	}
	b, _ := json.Marshal(manifest{format, version, checks})
	w, _ := z.Create("ConstructionRealityReferenceManager_v" + version + "/release-manifest.json")
	w.Write(b)
	z.Close()
	f.Close()
	return p
}
func TestPathSafety(t *testing.T) {
	for _, bad := range []string{"../run.py", "crrm/../../run.py", "Research Library/research.sqlite3", "crrm\\server.py", "C:/Windows/a", "crrm/__pycache__/z", "crrm/NUL", "README.md/x"} {
		if safeName(bad) == nil {
			t.Errorf("accepted %q", bad)
		}
	}
	for _, good := range []string{"crrm/server.py", "Construction Reality Reference Manager.exe", "assets/ConstructionReality.ico"} {
		if e := safeName(good); e != nil {
			t.Errorf("rejected %s: %v", good, e)
		}
	}
}
func TestApplyAndRollbackOnInvalid(t *testing.T) {
	dir := t.TempDir()
	app := filepath.Join(dir, "app")
	library := filepath.Join(dir, "library")
	os.MkdirAll(filepath.Join(app, "crrm"), 0700)
	os.MkdirAll(filepath.Join(library, "updates"), 0700)
	os.WriteFile(filepath.Join(app, "crrm", "__init__.py"), []byte("VERSION='0.3.0'\n"), 0600)
	os.WriteFile(filepath.Join(app, "run.py"), []byte("old-code"), 0600)
	pack := mkZip(t, dir, "0.3.1", map[string][]byte{"crrm/__init__.py": []byte("VERSION='0.3.1'"), "run.py": []byte("new-code"), "Construction Reality Reference Manager.exe": []byte("binary")})
	zbytes, _ := os.ReadFile(pack)
	os.WriteFile(filepath.Join(library, "updates", "release-0.3.1-0123456789abcdef0123456789abcdef.zip"), zbytes, 0600)
	h := sha256.Sum256(zbytes)
	req := pending{format, "0.3.1", "release-0.3.1-0123456789abcdef0123456789abcdef.zip", hex.EncodeToString(h[:])}
	b, _ := json.Marshal(req)
	os.WriteFile(filepath.Join(library, "updates", "pending.json"), b, 0600)
	version, e := applyPending(app, library)
	if e != nil || version != "0.3.1" {
		t.Fatalf("apply: %s %v", version, e)
	}
	result, _ := os.ReadFile(filepath.Join(app, "run.py"))
	if string(result) != "new-code" {
		t.Fatal("did not update")
	}
	if _, e := os.Stat(filepath.Join(library, "updates", "pending.json")); !os.IsNotExist(e) {
		t.Fatal("pending request remains")
	}
	// Must not accept old/equal version.
	_, _, _, e = readPackage(pack, "0.3.1")
	if e == nil {
		t.Fatal("allowed repeat update")
	}
}

func TestFailedUpgradeRestoresCodeAndLeavesResearch(t *testing.T) {
	dir := t.TempDir()
	app := filepath.Join(dir, "app")
	library := filepath.Join(dir, "library")
	_ = os.MkdirAll(filepath.Join(app, "crrm"), 0700)
	_ = os.MkdirAll(filepath.Join(library, "updates"), 0700)
	_ = os.WriteFile(filepath.Join(app, "crrm", "__init__.py"), []byte("VERSION='0.3.0'\n"), 0600)
	_ = os.WriteFile(filepath.Join(app, "run.py"), []byte("old-code"), 0600)
	_ = os.WriteFile(filepath.Join(library, "research.sqlite3"), []byte("precious research"), 0600)
	pack := mkZip(t, dir, "0.3.1", map[string][]byte{"crrm/__init__.py": []byte("VERSION='0.3.1'\n"), "run.py": []byte("new-code"), "Construction Reality Reference Manager.exe": []byte("binary")})
	data, _ := os.ReadFile(pack)
	name := "release-0.3.1-0123456789abcdef0123456789abcdef.zip"
	_ = os.WriteFile(filepath.Join(library, "updates", name), data, 0600)
	h := sha256.Sum256(data)
	req := pending{format, "0.3.1", name, hex.EncodeToString(h[:])}
	b, _ := json.Marshal(req)
	_ = os.WriteFile(filepath.Join(library, "updates", "pending.json"), b, 0600)
	original := installCopy
	defer func() { installCopy = original }()
	calls := 0
	installCopy = func(src, dest string) error {
		calls++
		if calls == 2 {
			return errors.New("injected installer I/O failure")
		}
		return copyFile(src, dest)
	}
	_, err := applyPending(app, library)
	if err == nil || !strings.Contains(err.Error(), "restored") {
		t.Fatalf("expected restored rollback: %v", err)
	}
	old, _ := os.ReadFile(filepath.Join(app, "crrm", "__init__.py"))
	if string(old) != "VERSION='0.3.0'\n" {
		t.Fatalf("code not rolled back %q", old)
	}
	old, _ = os.ReadFile(filepath.Join(app, "run.py"))
	if string(old) != "old-code" {
		t.Fatal("old run.py lost")
	}
	old, _ = os.ReadFile(filepath.Join(library, "research.sqlite3"))
	if string(old) != "precious research" {
		t.Fatal("research data changed")
	}
	if _, err := os.Stat(filepath.Join(library, "updates", "pending.json")); err != nil {
		t.Fatal("failed request should be preserved")
	}
}

func TestRealPackagedReleaseUpgrade(t *testing.T) {
	archive := os.Getenv("CRRM_TEST_RELEASE_ZIP")
	if archive == "" {
		t.Skip("Set CRRM_TEST_RELEASE_ZIP to test the actual distributable")
	}
	dir := t.TempDir()
	app := filepath.Join(dir, "installed-v030")
	lib := filepath.Join(dir, "research-library")
	if e := os.MkdirAll(filepath.Join(app, "crrm"), 0700); e != nil {
		t.Fatal(e)
	}
	if e := os.MkdirAll(filepath.Join(lib, "updates"), 0700); e != nil {
		t.Fatal(e)
	}
	if e := os.WriteFile(filepath.Join(app, "crrm", "__init__.py"), []byte("VERSION = '0.3.0'\n"), 0600); e != nil {
		t.Fatal(e)
	}
	if e := os.WriteFile(filepath.Join(app, "Construction Reality Reference Manager.exe"), []byte("old launcher"), 0600); e != nil {
		t.Fatal(e)
	}
	if e := os.WriteFile(filepath.Join(app, "run.py"), []byte("old backend"), 0600); e != nil {
		t.Fatal(e)
	}
	expected := []byte("unique-video-research-must-not-be-changed")
	if e := os.WriteFile(filepath.Join(lib, "research.sqlite3"), expected, 0600); e != nil {
		t.Fatal(e)
	}
	zr, manifest, _, err := readPackage(archive, "0.3.0")
	if err != nil {
		t.Fatalf("invalid actual package: %v", err)
	}
	zr.Close()
	targetVersion := manifest.Version
	src, err := os.ReadFile(archive)
	if err != nil {
		t.Fatal(err)
	}
	name := "release-" + targetVersion + "-0123456789abcdef0123456789abcdef.zip"
	if err = os.WriteFile(filepath.Join(lib, "updates", name), src, 0600); err != nil {
		t.Fatal(err)
	}
	hash := sha256.Sum256(src)
	request := pending{format, targetVersion, name, hex.EncodeToString(hash[:])}
	bytes, err := json.Marshal(request)
	if err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(filepath.Join(lib, "updates", "pending.json"), bytes, 0600); err != nil {
		t.Fatal(err)
	}
	installed, err := applyPending(app, lib)
	if err != nil {
		t.Fatalf("actual archive install failed: %v", err)
	}
	if installed != targetVersion || getCurrentVersion(app) != targetVersion {
		t.Fatalf("wrong installed version: %s", installed)
	}
	after, err := os.ReadFile(filepath.Join(lib, "research.sqlite3"))
	if err != nil || string(after) != string(expected) {
		t.Fatal("research library was modified")
	}
	if info, err := os.Stat(filepath.Join(app, "assets", "ConstructionReality.ico")); err != nil || info.Size() < 10000 {
		t.Fatal("updated icon not installed")
	}
	if info, err := os.Stat(filepath.Join(app, "CRRM Update Helper.exe")); err != nil || info.Size() < 10000 {
		t.Fatal("new standalone update helper missing")
	}
}
