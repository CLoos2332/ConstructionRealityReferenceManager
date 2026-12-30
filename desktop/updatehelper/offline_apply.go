package main

// Offline repair is independent of the HTTP server. This is the emergency
// escape hatch when a previously installed desktop launcher loses its server.
// Reuses the SAME manifest verification, staged code backup and rollback as
// the normal updater. It never copies any application files into the Unreal
// project or modifies existing research notes/videos.
import (
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"time"
)

func stageAndApplyOffline(appDir, library, archive string) (string, error) {
	appDir, _ = filepath.Abs(appDir)
	library, _ = filepath.Abs(library)
	if insideGame(appDir) || insideGame(library) {
		return "", errors.New("Unreal Engine project paths are forbidden")
	}
	if appDir == library {
		return "", errors.New("The application folder and research folder must be separate")
	}
	current := getCurrentVersion(appDir)
	if current == "" {
		return "", errors.New("The selected folder is not a CRRM installation (no version found)")
	}
	zipReader, m, _, err := readPackage(archive, current)
	if err != nil {
		return "", fmt.Errorf("release verification failed: %w", err)
	}
	zipReader.Close()

	// Preserve a pending in-app update request before emergency repair.
	updates := filepath.Join(library, "updates")
	if err := os.MkdirAll(updates, 0700); err != nil {
		return "", err
	}
	flag := filepath.Join(updates, "pending.json")
	if raw, err := os.ReadFile(flag); err == nil {
		historical := filepath.Join(updates, "pending-before-recovery-"+time.Now().UTC().Format("20060102-150405")+".json")
		if err := os.WriteFile(historical, raw, 0600); err != nil {
			return "", err
		}
	} else if !os.IsNotExist(err) {
		return "", err
	}

	// Research is never replaced, but retain an extra copy of the closed
	// database in addition to the update engine's application-code backup.
	db := filepath.Join(library, "research.sqlite3")
	if _, err := os.Stat(db); err == nil {
		dst := filepath.Join(library, "backups", "research-before-offline-repair-"+time.Now().UTC().Format("20060102-150405")+".sqlite3")
		if err := copyFile(db, dst); err != nil {
			return "", fmt.Errorf("could not back up research database: %w", err)
		}
		a, e1 := digestFile(db)
		b, e2 := digestFile(dst)
		if e1 != nil || e2 != nil || a != b {
			return "", errors.New("research database backup checksum mismatch")
		}
	} else if !os.IsNotExist(err) {
		return "", err
	}

	entropy := make([]byte, 16)
	if _, err := rand.Read(entropy); err != nil {
		return "", err
	}
	name := fmt.Sprintf("release-%s-%s.zip", m.Version, hex.EncodeToString(entropy))
	dest := filepath.Join(updates, name)
	in, err := os.Open(archive)
	if err != nil {
		return "", err
	}
	defer in.Close()
	out, err := os.OpenFile(dest, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
	if err != nil {
		return "", err
	}
	h := sha256.New()
	_, err = io.Copy(io.MultiWriter(out, h), io.LimitReader(in, maxZip+1))
	if e := out.Close(); err == nil {
		err = e
	}
	if err != nil {
		os.Remove(dest)
		return "", err
	}
	sha := hex.EncodeToString(h.Sum(nil))
	p := pending{Format: format, Version: m.Version, Package: name, SHA: sha}
	raw, err := json.Marshal(p)
	if err != nil {
		os.Remove(dest)
		return "", err
	}
	if err := os.WriteFile(flag+".recovery-tmp", raw, 0600); err != nil {
		os.Remove(dest)
		return "", err
	}
	if err := os.Rename(flag+".recovery-tmp", flag); err != nil {
		os.Remove(dest)
		return "", err
	}
	// applyPending independently re-checks the ZIP SHA-256 and each file.
	version, err := applyPending(appDir, library)
	writeResult(library, version, err == nil, func() string {
		if err == nil {
			return "Offline repair completed and code backup retained"
		}
		return err.Error()
	}())
	return version, err
}
