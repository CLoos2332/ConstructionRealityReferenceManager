package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strings"
	"time"
)

// runLaunchUpdateCheck is intentionally bound to the already verified local
// research backend. Never fetch or execute arbitrary web addresses from Go:
// the backend's existing pinned GitHub channel validates version, archive SHA-256,
// each manifest file, and backs up the research database before any installation.
// The desktop's existing supervisor owns shutdown, download coordination,
// update-helper invocation and rollback.
//
// This function runs in a disposable goroutine only while the desktop is open.
// Network failures never prevent opening the current, usable application.
func runLaunchUpdateCheck(ctx context.Context, backendURL, uiToken string, client *http.Client, interval time.Duration) error {
	parsed, err := url.Parse(backendURL)
	if err != nil || parsed.Scheme != "http" || parsed.Hostname() != "127.0.0.1" || parsed.User != nil || parsed.RawQuery != "" || parsed.Fragment != "" || parsed.Path != "/" {
		return errors.New("launch updater requires a verified 127.0.0.1 backend")
	}
	if uiToken == "" || interval <= 0 || client == nil {
		return errors.New("missing authorized desktop update settings")
	}
	request := func(method, path string) ([]byte, error) {
		var body io.Reader
		if method == http.MethodPost {
			body = bytes.NewReader([]byte("{}"))
		}
		req, err := http.NewRequestWithContext(ctx, method, strings.TrimRight(backendURL, "/")+path, body)
		if err != nil {
			return nil, err
		}
		req.Header.Set("X-CRRM-Token", uiToken)
		if method == http.MethodPost {
			req.Header.Set("Content-Type", "application/json")
		}
		response, err := client.Do(req)
		if err != nil {
			return nil, err
		}
		defer response.Body.Close()
		result, err := io.ReadAll(io.LimitReader(response.Body, 32*1024+1))
		if err != nil {
			return nil, err
		}
		if len(result) > 32*1024 {
			return nil, errors.New("desktop update response too large")
		}
		if response.StatusCode < 200 || response.StatusCode >= 300 {
			return nil, fmt.Errorf("local update endpoint %s returned HTTP %d", path, response.StatusCode)
		}
		return result, nil
	}
	// Never block initial window creation while checking online releases.
	if _, err := request(http.MethodPost, "/api/update/start"); err != nil {
		return err
	}
	ticker := time.NewTicker(interval)
	defer ticker.Stop()
	// A finite background check: even a stalled provider must not become a
	// perpetual polling service. Downloads beyond this window can be retried
	// via the Update button, and staged files survive a normal app restart.
	timeout := time.NewTimer(12 * time.Minute)
	defer timeout.Stop()
	for {
		payload, err := request(http.MethodGet, "/api/update/status")
		if err != nil {
			return err
		}
		var state struct {
			UpdateAvailable bool `json:"update_available"`
			Automatic       struct {
				State string `json:"state"`
			} `json:"automatic"`
		}
		if err := json.Unmarshal(payload, &state); err != nil {
			return fmt.Errorf("invalid local update status: %w", err)
		}
		// An ambiguous "ready" string is not enough: only the backend's
		// validated pending-update flag may request closing the desktop.
		if state.UpdateAvailable {
			_, err := request(http.MethodPost, "/api/update/install")
			return err
		}
		switch state.Automatic.State {
		case "current", "unavailable", "error", "ready":
			return nil
		case "idle", "checking", "downloading", "verifying":
		default:
			return fmt.Errorf("unknown local update status: %q", state.Automatic.State)
		}
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-timeout.C:
			return errors.New("launch update check timed out; application remains usable")
		case <-ticker.C:
		}
	}
}
