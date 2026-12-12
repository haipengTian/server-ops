package main

import (
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestAllowedAssets(t *testing.T) {
	good := []string{
		"SHA256SUMS",
		"update-android.json",
		"update-linux-amd64.json",
		"mydouyin-tv-0.3.8-arm64-v8a.apk",
		"mydouyin-tv-0.3.8-armeabi-v7a.apk",
		"mydouyin-tv-0.3.8-universal.apk",
		"mydouyin-tv-api22-0.3.8-arm64-v8a.apk",
		"gpYule-0.3.11-arm64-v8a.apk",
		"gpYule-0.3.11-universal.apk",
	}
	for _, name := range good {
		if !isAllowedAsset(name) {
			t.Errorf("expected %q to be allowed", name)
		}
	}

	bad := []string{
		"",
		"../etc/passwd",
		"foo/SHA256SUMS",
		"random.exe",
		"mydouyin-tv-0.3.8-x86.apk",
		"mydouyin-0.3.8-windows.exe",
	}
	for _, name := range bad {
		if isAllowedAsset(name) {
			t.Errorf("expected %q to be rejected", name)
		}
	}
}

func TestMirrorFollowsRedirectsAndStreamsServerSide(t *testing.T) {
	cdn := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Range") == "bytes=0-3" {
			w.Header().Set("Content-Range", "bytes 0-3/10")
			w.Header().Set("Content-Length", "4")
			w.WriteHeader(http.StatusPartialContent)
			if r.Method != http.MethodHead {
				_, _ = io.WriteString(w, "0123")
			}
			return
		}
		w.Header().Set("Content-Type", "application/vnd.android.package-archive")
		w.Header().Set("ETag", `"abc123"`)
		w.WriteHeader(http.StatusOK)
		if r.Method != http.MethodHead {
			_, _ = io.WriteString(w, "0123456789")
		}
	}))
	defer cdn.Close()

	var github *httptest.Server
	github = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/releases/latest/download/SHA256SUMS":
			http.Redirect(w, r, github.URL+"/releases/download/v0.3.8/SHA256SUMS", http.StatusFound)
		case "/releases/download/v0.3.8/SHA256SUMS":
			w.Header().Set("Content-Type", "text/plain")
			_, _ = io.WriteString(w, "abcd  mydouyin-tv-0.3.8-arm64-v8a.apk\n")
		case "/releases/latest/download/mydouyin-tv-0.3.8-arm64-v8a.apk":
			http.Redirect(w, r, cdn.URL+"/signed-blob", http.StatusFound)
		default:
			http.NotFound(w, r)
		}
	}))
	defer github.Close()

	mirror := httptest.NewServer(newMirrorHandler(github.URL+"/releases/latest/download/", "/mydouyin/", newMirrorClient(nil)))
	defer mirror.Close()

	// Disable client redirects to prove the phone never receives a 302 to GitHub.
	phoneClient := &http.Client{
		CheckRedirect: func(*http.Request, []*http.Request) error {
			return http.ErrUseLastResponse
		},
	}

	// 1. Health & root check
	for _, p := range []string{"/", "/healthz"} {
		resp, err := phoneClient.Get(mirror.URL + p)
		if err != nil {
			t.Fatalf("GET %s failed: %v", p, err)
		}
		resp.Body.Close()
		if resp.StatusCode != http.StatusOK {
			t.Fatalf("GET %s status = %d", p, resp.StatusCode)
		}
	}

	// 2. Metadata file followed server-side with no-store
	resp, err := phoneClient.Get(mirror.URL + "/mydouyin/SHA256SUMS")
	if err != nil {
		t.Fatalf("GET SHA256SUMS failed: %v", err)
	}
	body, _ := io.ReadAll(resp.Body)
	resp.Body.Close()
	if resp.StatusCode != http.StatusOK || resp.Header.Get("Location") != "" {
		t.Fatalf("SHA256SUMS status=%d location=%q", resp.StatusCode, resp.Header.Get("Location"))
	}
	if resp.Header.Get("Cache-Control") != "no-store" || !strings.Contains(string(body), "mydouyin-tv-0.3.8") {
		t.Fatalf("SHA256SUMS cache=%q body=%q", resp.Header.Get("Cache-Control"), string(body))
	}

	// 3. APK 2-hop redirect followed server-side with Range support
	req, _ := http.NewRequest(http.MethodGet, mirror.URL+"/mydouyin/mydouyin-tv-0.3.8-arm64-v8a.apk", nil)
	req.Header.Set("Range", "bytes=0-3")
	resp, err = phoneClient.Do(req)
	if err != nil {
		t.Fatalf("Range GET APK failed: %v", err)
	}
	body, _ = io.ReadAll(resp.Body)
	resp.Body.Close()
	if resp.StatusCode != http.StatusPartialContent || string(body) != "0123" {
		t.Fatalf("Range APK status=%d body=%q", resp.StatusCode, string(body))
	}

	// 4. Disallowed path returns 404
	resp, err = phoneClient.Get(mirror.URL + "/mydouyin/evil.zip")
	if err != nil {
		t.Fatalf("GET disallowed failed: %v", err)
	}
	resp.Body.Close()
	if resp.StatusCode != http.StatusNotFound {
		t.Fatalf("disallowed status = %d, want 404", resp.StatusCode)
	}
}

func TestLegacyMydouyinTVCompatAliasesForGpYule(t *testing.T) {
	const sha = "906b88acf007cfb0dc112ac1b1bff5c0ca070e7813a6e07c2c369c3e83577784"
	github := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/releases/latest/download/SHA256SUMS":
			w.Header().Set("Content-Type", "text/plain")
			_, _ = io.WriteString(w, sha+"  gpYule-0.3.13-arm64-v8a.apk\n")
		case "/releases/latest/download/gpYule-0.3.13-arm64-v8a.apk":
			w.Header().Set("Content-Type", "application/vnd.android.package-archive")
			_, _ = io.WriteString(w, "GPYULE-APK-BYTES")
		default:
			http.NotFound(w, r)
		}
	}))
	defer github.Close()

	mirror := httptest.NewServer(newMirrorHandler(github.URL+"/releases/latest/download/", "/mydouyin/", newMirrorClient(nil)))
	defer mirror.Close()

	// SHA256SUMS exposes both gpYule-0.3.13 and legacy alias mydouyin-tv-0.3.13.
	resp, err := http.Get(mirror.URL + "/mydouyin/SHA256SUMS")
	if err != nil {
		t.Fatalf("GET SHA256SUMS: %v", err)
	}
	body, _ := io.ReadAll(resp.Body)
	resp.Body.Close()
	gotSums := string(body)
	if !strings.Contains(gotSums, sha+"  gpYule-0.3.13-arm64-v8a.apk\n") ||
		!strings.Contains(gotSums, sha+"  mydouyin-tv-0.3.13-arm64-v8a.apk\n") {
		t.Fatalf("unexpected augmented SHA256SUMS:\n%s", gotSums)
	}

	// Legacy mydouyin-tv-0.3.13 APK request transparently serves gpYule-0.3.13 APK bytes.
	resp, err = http.Get(mirror.URL + "/mydouyin/mydouyin-tv-0.3.13-arm64-v8a.apk")
	if err != nil {
		t.Fatalf("GET legacy APK: %v", err)
	}
	body, _ = io.ReadAll(resp.Body)
	resp.Body.Close()
	if resp.StatusCode != http.StatusOK || string(body) != "GPYULE-APK-BYTES" {
		t.Fatalf("legacy APK status=%d body=%q", resp.StatusCode, string(body))
	}
}
