package main

// An independent updater; it is copied OUTSIDE the install folder before
// execution so Windows can replace the main executable after it has exited.
// Only files declared in an exact, SHA-256 checked update manifest are touched.
import (
	"archive/zip"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"time"
)

const format = "crrm-app-update-v1"
const maxZip int64 = 512 << 20
const maxExtract int64 = 1024 << 20

var versionRE = regexp.MustCompile(`^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$`)
var hexRE = regexp.MustCompile(`^[0-9a-f]{64}$`)
var rootRE = regexp.MustCompile(`^ConstructionRealityReferenceManager_v[0-9.]+/$`)
var permitted = map[string]bool{
	"Construction Reality Reference Manager.exe": true, "CRRM Update Helper.exe": true, "CRRM Offline Repair.exe": true,
	"README.md": true, ".gitignore": true, "run.py": true, "START REFERENCE MANAGER.bat": true,
	"CREATE DESKTOP SHORTCUT.cmd": true, "TEST APPLICATION.bat": true,
	"RECOVER PREVIOUS VIDEOS.cmd": true, "DIAGNOSE REFERENCE MANAGER.cmd": true,
	"crrm": true, "assets": true, "desktop": true, "docs": true, "releases": true, "tests": true,
	".github": true, "backend": true, "runtime": true,
	"tools": true,
}

type manifest struct {
	Format  string            `json:"format"`
	Version string            `json:"version"`
	Files   map[string]string `json:"files"`
}
type pending struct {
	Format  string `json:"format"`
	Version string `json:"version"`
	Package string `json:"package"`
	SHA     string `json:"sha256"`
}
type candidate struct {
	Relative string
	Source   *zip.File
}

func vparts(s string) ([3]int, error) {
	var a [3]int
	if !versionRE.MatchString(s) {
		return a, fmt.Errorf("invalid version %q", s)
	}
	for i, p := range strings.Split(s, ".") {
		n, err := strconv.Atoi(p)
		if err != nil {
			return a, err
		}
		a[i] = n
	}
	return a, nil
}
func greater(a, b string) bool {
	x, e1 := vparts(a)
	y, e2 := vparts(b)
	if e1 != nil || e2 != nil {
		return false
	}
	for i := 0; i < 3; i++ {
		if x[i] > y[i] {
			return true
		}
		if x[i] < y[i] {
			return false
		}
	}
	return false
}
func safeName(s string) error {
	if len(s) == 0 || len(s) > 240 || strings.ContainsAny(s, "\\:\x00") || strings.HasPrefix(s, "/") {
		return errors.New("unsafe file path")
	}
	parts := strings.Split(s, "/")
	if !permitted[parts[0]] {
		return errors.New("update path is not on application allowlist")
	}
	if len(parts) > 1 && !permittedAsDirectory(parts[0]) {
		return errors.New("update file path under non-directory root")
	}
	for _, part := range parts {
		if part == "" || part == "." || part == ".." || strings.TrimRight(part, " .") != part {
			return errors.New("unsafe path component")
		}
		low := strings.ToLower(part)
		if low == "research library" || low == "research.sqlite3" || low == "updates" || low == "__pycache__" {
			return errors.New("user data update is forbidden")
		}
		root := strings.ToUpper(strings.Split(part, ".")[0])
		if root == "CON" || root == "PRN" || root == "AUX" || root == "NUL" || root == "COM1" || root == "COM2" || root == "LPT1" || root == "LPT2" {
			return errors.New("windows device name")
		}
	}
	return nil
}
func permittedAsDirectory(s string) bool {
	switch s {
	case "crrm", "assets", "desktop", "docs", "releases", "tests", ".github", "backend", "runtime", "tools":
		return true
	}
	return false
}
func digestFile(p string) (string, error) {
	f, e := os.Open(p)
	if e != nil {
		return "", e
	}
	defer f.Close()
	h := sha256.New()
	if _, e = io.Copy(h, f); e != nil {
		return "", e
	}
	return hex.EncodeToString(h.Sum(nil)), nil
}
func readPackage(p string, current string) (*zip.ReadCloser, manifest, []candidate, error) {
	var m manifest
	st, err := os.Stat(p)
	if err != nil {
		return nil, m, nil, err
	}
	if st.Size() > maxZip {
		return nil, m, nil, errors.New("oversized archive")
	}
	zr, err := zip.OpenReader(p)
	if err != nil {
		return nil, m, nil, err
	}
	fail := func(err error) (*zip.ReadCloser, manifest, []candidate, error) { zr.Close(); return nil, m, nil, err }
	if len(zr.File) > 3000 {
		return fail(errors.New("too many archive entries"))
	}
	entries := map[string]*zip.File{}
	folded := map[string]bool{}
	var manifestName string
	for _, f := range zr.File {
		if f.FileInfo().IsDir() {
			continue
		}
		key := strings.ToLower(f.Name)
		if folded[key] {
			return fail(errors.New("duplicate archive entry"))
		}
		folded[key] = true
		entries[f.Name] = f
		if f.Name == "release-manifest.json" || strings.HasSuffix(f.Name, "/release-manifest.json") {
			if manifestName != "" {
				return fail(errors.New("multiple manifests"))
			}
			manifestName = f.Name
		}
	}
	if manifestName == "" {
		return fail(errors.New("missing manifest"))
	}
	prefix := strings.TrimSuffix(manifestName, "release-manifest.json")
	if prefix != "" && !rootRE.MatchString(prefix) {
		return fail(errors.New("invalid archive root"))
	}
	mf := entries[manifestName]
	if mf.UncompressedSize64 > 1<<20 {
		return fail(errors.New("manifest too large"))
	}
	stream, e := mf.Open()
	if e != nil {
		return fail(e)
	}
	raw, e := io.ReadAll(io.LimitReader(stream, 1<<20+1))
	stream.Close()
	if e != nil {
		return fail(e)
	}
	if e = json.Unmarshal(raw, &m); e != nil {
		return fail(e)
	}
	if m.Format != format || !greater(m.Version, current) || len(m.Files) == 0 || len(m.Files) > 2999 {
		return fail(errors.New("incompatible or older update"))
	}
	if _, ok := m.Files["Construction Reality Reference Manager.exe"]; !ok {
		return fail(errors.New("launcher missing"))
	}
	if _, ok := m.Files["run.py"]; !ok {
		return fail(errors.New("backend missing"))
	}
	var files []candidate
	total := uint64(0)
	declared := map[string]bool{manifestName: true}
	for name, expected := range m.Files {
		if err := safeName(name); err != nil {
			return fail(fmt.Errorf("%s: %w", name, err))
		}
		if !hexRE.MatchString(expected) {
			return fail(errors.New("invalid checksum"))
		}
		zf, ok := entries[prefix+name]
		if !ok {
			return fail(fmt.Errorf("missing %s", name))
		}
		if zf.Mode()&os.ModeSymlink != 0 {
			return fail(errors.New("symlink not allowed"))
		}
		total += zf.UncompressedSize64
		if total > uint64(maxExtract) {
			return fail(errors.New("oversized unpacked update"))
		}
		s, e := zf.Open()
		if e != nil {
			return fail(e)
		}
		h := sha256.New()
		_, e = io.Copy(h, io.LimitReader(s, maxExtract+1))
		s.Close()
		if e != nil || hex.EncodeToString(h.Sum(nil)) != expected {
			return fail(fmt.Errorf("invalid file checksum: %s", name))
		}
		files = append(files, candidate{name, zf})
		declared[zf.Name] = true
	}
	for name := range entries {
		if !declared[name] {
			return fail(fmt.Errorf("extra file %q", name))
		}
	}
	sort.Slice(files, func(i, j int) bool { return files[i].Relative < files[j].Relative })
	return zr, m, files, nil
}

var installCopy = copyFile

func copyFile(src, dst string) error {
	if e := os.MkdirAll(filepath.Dir(dst), 0700); e != nil {
		return e
	}
	in, e := os.Open(src)
	if e != nil {
		return e
	}
	defer in.Close()
	out, e := os.OpenFile(dst, os.O_CREATE|os.O_TRUNC|os.O_WRONLY, 0600)
	if e != nil {
		return e
	}
	_, e = io.Copy(out, in)
	if e1 := out.Close(); e == nil {
		e = e1
	}
	return e
}
func writeResult(library, version string, ok bool, message string) {
	report := map[string]interface{}{"version": version, "success": ok, "message": message, "timestamp": time.Now().UTC().Format(time.RFC3339)}
	b, _ := json.MarshalIndent(report, "", "  ")
	_ = os.MkdirAll(filepath.Join(library, "updates"), 0700)
	_ = os.WriteFile(filepath.Join(library, "updates", "latest-result.json"), b, 0600)
}
func getCurrentVersion(appDir string) string {
	b, e := os.ReadFile(filepath.Join(appDir, "crrm", "__init__.py"))
	if e != nil {
		return ""
	}
	re := regexp.MustCompile(`VERSION\s*=\s*['"]([0-9.]+)['"]`)
	m := re.FindSubmatch(b)
	if len(m) != 2 {
		return ""
	}
	return string(m[1])
}
func insideGame(p string) bool {
	s := strings.ToLower(filepath.ToSlash(filepath.Clean(p)))
	return strings.Contains(s, "/unrealprojects/poolconstructionsimulator/") || strings.HasSuffix(s, "/unrealprojects/poolconstructionsimulator")
}

// Refuse any application parent directory that is a symbolic link / junction.
// An existing reparse point must never redirect update writes outside this app.
func safeApplicationTarget(appDir, relative string) error {
	parent := filepath.Dir(filepath.Join(appDir, filepath.FromSlash(relative)))
	cleanRoot := filepath.Clean(appDir)
	for {
		info, err := os.Lstat(parent)
		if err == nil && info.Mode()&os.ModeSymlink != 0 {
			return errors.New("application folder contains a directory symlink or junction")
		}
		if err != nil && !os.IsNotExist(err) {
			return err
		}
		if parent == cleanRoot {
			return nil
		}
		next := filepath.Dir(parent)
		if next == parent {
			return errors.New("application path escaped its root")
		}
		parent = next
	}
}

// applyPending is only called after the app's browser window and backend have exited.
func applyPending(appDir, library string) (string, error) {
	if insideGame(appDir) || insideGame(library) {
		return "", errors.New("refusing to modify Unreal project")
	}
	for _, entry := range []string{appDir, library} {
		resolved, err := filepath.EvalSymlinks(entry)
		if err == nil && insideGame(resolved) {
			return "", errors.New("application or library resolves into Unreal project")
		}
	}
	pendingFile := filepath.Join(library, "updates", "pending.json")
	raw, e := os.ReadFile(pendingFile)
	if e != nil {
		return "", e
	}
	var request pending
	if e = json.Unmarshal(raw, &request); e != nil {
		return "", e
	}
	if request.Format != format || !hexRE.MatchString(request.SHA) || !regexp.MustCompile(`^release-[0-9.]+-[a-f0-9]{32}\.zip$`).MatchString(request.Package) {
		return "", errors.New("invalid pending update request")
	}
	archive := filepath.Join(library, "updates", request.Package)
	digest, e := digestFile(archive)
	if e != nil || digest != request.SHA {
		return "", errors.New("staged ZIP integrity check failed")
	}
	current := getCurrentVersion(appDir)
	if current == "" {
		return "", errors.New("current application version unknown")
	}
	zr, m, files, e := readPackage(archive, current)
	if e != nil {
		return "", e
	}
	defer zr.Close()
	if m.Version != request.Version {
		return "", errors.New("pending update version mismatch")
	}
	runid := time.Now().Format("20060102-150405")
	stage := filepath.Join(library, "updates", "staging-"+runid)
	backup := filepath.Join(library, "updates", "backups", "code-"+runid)
	if e = os.MkdirAll(stage, 0700); e != nil {
		return "", e
	}
	defer os.RemoveAll(stage)
	// Prepare and verify everything before touching any live application file.
	for _, f := range files {
		target := filepath.Join(stage, filepath.FromSlash(f.Relative))
		if e = os.MkdirAll(filepath.Dir(target), 0700); e != nil {
			return "", e
		}
		in, err := f.Source.Open()
		if err != nil {
			return "", err
		}
		out, err := os.OpenFile(target, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
		if err != nil {
			in.Close()
			return "", err
		}
		_, err = io.Copy(out, io.LimitReader(in, maxExtract+1))
		in.Close()
		if err1 := out.Close(); err == nil {
			err = err1
		}
		if err != nil {
			return "", err
		}
		exp := m.Files[f.Relative]
		actual, err := digestFile(target)
		if err != nil || actual != exp {
			return "", fmt.Errorf("staged checksum failed for %s", f.Relative)
		}
	}
	// Make complete backups before the first replacement.
	existed := make(map[string]bool, len(files))
	for _, f := range files {
		if err := safeApplicationTarget(appDir, f.Relative); err != nil {
			return "", err
		}
		target := filepath.Join(appDir, filepath.FromSlash(f.Relative))
		if info, err := os.Lstat(target); err == nil {
			if !info.Mode().IsRegular() {
				return "", fmt.Errorf("unsafe existing target: %s", f.Relative)
			}
			existed[f.Relative] = true
			if err = copyFile(target, filepath.Join(backup, filepath.FromSlash(f.Relative))); err != nil {
				return "", err
			}
		} else if !os.IsNotExist(err) {
			return "", err
		}
	}
	changed := []string{}
	rollback := func(cause error) (string, error) {
		var restoreErrors []string
		for i := len(changed) - 1; i >= 0; i-- {
			name := changed[i]
			target := filepath.Join(appDir, filepath.FromSlash(name))
			if existed[name] {
				if err := copyFile(filepath.Join(backup, filepath.FromSlash(name)), target); err != nil {
					restoreErrors = append(restoreErrors, err.Error())
				}
			} else if err := os.Remove(target); err != nil && !os.IsNotExist(err) {
				restoreErrors = append(restoreErrors, err.Error())
			}
		}
		if len(restoreErrors) > 0 {
			return "", fmt.Errorf("update failed: %v; rollback incomplete: %s; backup is at %s", cause, strings.Join(restoreErrors, "; "), backup)
		}
		return "", fmt.Errorf("update failed and application code was restored: %w", cause)
	}
	for _, f := range files {
		rel := f.Relative
		target := filepath.Join(appDir, filepath.FromSlash(rel))
		if err := os.MkdirAll(filepath.Dir(target), 0700); err != nil {
			return rollback(err)
		}
		// Copy-overwrite avoids renaming a running binary; helper waits for launcher exit.
		changed = append(changed, rel)
		if err := installCopy(filepath.Join(stage, filepath.FromSlash(rel)), target); err != nil {
			return rollback(err)
		}
		currentHash, err := digestFile(target)
		if err != nil || currentHash != m.Files[rel] {
			return rollback(fmt.Errorf("installed checksum mismatch for %s", rel))
		}
	}
	if e = os.Remove(pendingFile); e != nil {
		return "", e
	}
	return m.Version, nil
}
