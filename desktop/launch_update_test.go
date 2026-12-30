package main

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"
)

func TestAutoCheckStagesAndInstallsWhenVerified(t *testing.T) {
	var mutex sync.Mutex
	starts, statusCalls, installs := 0, 0, 0
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		mutex.Lock()
		defer mutex.Unlock()
		if r.Header.Get("X-CRRM-Token") != "session-token" {
			t.Errorf("missing desktop authorization")
			w.WriteHeader(403)
			return
		}
		switch r.URL.Path {
		case "/api/update/start":
			if r.Method != "POST" {
				t.Error("incorrect check method")
			}
			starts++
			w.WriteHeader(202)
		case "/api/update/status":
			statusCalls++
			state := "downloading"
			if statusCalls >= 2 {
				state = "ready"
			}
			json.NewEncoder(w).Encode(map[string]interface{}{"automatic": map[string]string{"state": state}, "update_available": state == "ready"})
		case "/api/update/install":
			installs++
			json.NewEncoder(w).Encode(map[string]bool{"ok": true})
		default:
			t.Errorf("unexpected path %s", r.URL.Path)
			w.WriteHeader(404)
		}
	}))
	defer server.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	err := runLaunchUpdateCheck(ctx, server.URL+"/", "session-token", server.Client(), 1*time.Millisecond)
	if err != nil {
		t.Fatal(err)
	}
	mutex.Lock()
	defer mutex.Unlock()
	if starts != 1 || statusCalls < 2 || installs != 1 {
		t.Fatalf("unexpected operations starts=%d polls=%d installs=%d", starts, statusCalls, installs)
	}
}

func TestAutoCheckOfflineAndCurrentKeepExistingApp(t *testing.T) {
	for _, state := range []string{"unavailable", "current", "error"} {
		t.Run(state, func(t *testing.T) {
			installs := 0
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if r.URL.Path == "/api/update/status" {
					json.NewEncoder(w).Encode(map[string]any{"automatic": map[string]string{"state": state}})
				} else if r.URL.Path == "/api/update/install" {
					installs++
				}
			}))
			defer server.Close()
			err := runLaunchUpdateCheck(context.Background(), server.URL+"/", "t", server.Client(), time.Millisecond)
			if err != nil {
				t.Fatal(err)
			}
			if installs != 0 {
				t.Fatal("offline/current/error state must not install")
			}
		})
	}
}

func TestAutoCheckRejectsRemoteEndpointsAndUnauthorizedLaunch(t *testing.T) {
	for _, endpoint := range []string{"https://github.com/", "http://example.com/", "http://127.0.0.1:3456/evil", "http://localhost:3456/", "file:///tmp/z"} {
		err := runLaunchUpdateCheck(context.Background(), endpoint, "secret", http.DefaultClient, time.Millisecond)
		if err == nil || !strings.Contains(err.Error(), "127.0.0.1") {
			t.Errorf("unexpected result for %s: %v", endpoint, err)
		}
	}
	err := runLaunchUpdateCheck(context.Background(), "http://127.0.0.1:3456/", "", http.DefaultClient, time.Millisecond)
	if err == nil {
		t.Fatal("empty session token must be rejected")
	}
}

func TestAutoCheckCancellationIsPrompt(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/api/update/status" {
			json.NewEncoder(w).Encode(map[string]any{"automatic": map[string]string{"state": "checking"}})
		}
	}))
	defer server.Close()
	ctx, cancel := context.WithCancel(context.Background())
	go func() { time.Sleep(15 * time.Millisecond); cancel() }()
	start := time.Now()
	err := runLaunchUpdateCheck(ctx, server.URL+"/", "session", server.Client(), time.Millisecond)
	if err == nil || time.Since(start) > time.Second {
		t.Fatalf("unexpected cancel result: %v", err)
	}
}

func TestAutoCheckNeverClosesForUnverifiedReadyState(t *testing.T) {
	installs := 0
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/api/update/start":
			w.WriteHeader(http.StatusAccepted)
		case "/api/update/status":
			json.NewEncoder(w).Encode(map[string]any{
				"automatic": map[string]string{"state":"ready"},
				"update_available": false,
			})
		case "/api/update/install":
			installs++
			t.Error("unverified ready state must not install or close user window")
		default:
			w.WriteHeader(404)
		}
	}))
	defer server.Close()
	if err := runLaunchUpdateCheck(context.Background(), server.URL+"/", "session-token", server.Client(), time.Millisecond); err != nil {
		t.Fatal(err)
	}
	if installs != 0 { t.Fatalf("unexpected installation count %d", installs) }
}
