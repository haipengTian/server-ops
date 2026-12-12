package main

import (
	"bufio"
	"bytes"
	"context"
	"errors"
	"io"
	"log"
	"net"
	"net/http"
	"os"
	"os/signal"
	"regexp"
	"strconv"
	"strings"
	"syscall"
	"time"
)

const (
	defaultListenAddr = ":8096"
	defaultGitHubRepo = "haipengTian/gpYule"
	defaultPathPrefix = "/mydouyin/"
)

var allowedAPKPattern = regexp.MustCompile(`^(gpYule(-api22)?|mydouyin-tv(-api22)?)-[0-9]+\.[0-9]+\.[0-9]+-(arm64-v8a|armeabi-v7a|universal)\.apk$`)

func isAllowedAsset(name string) bool {
	if name == "" || strings.ContainsAny(name, `/\`) {
		return false
	}
	switch name {
	case "SHA256SUMS", "update-android.json", "update-linux-amd64.json":
		return true
	default:
		return allowedAPKPattern.MatchString(name)
	}
}

func isMetadataAsset(name string) bool {
	return name == "SHA256SUMS" || strings.HasPrefix(name, "update-")
}

// legacyToCurrentAsset maps pre-0.3.11 mydouyin-tv-*.apk requests to the
// current gpYule-*.apk asset name so older clients can upgrade in place.
func legacyToCurrentAsset(name string) (string, bool) {
	if rest, ok := strings.CutPrefix(name, "mydouyin-tv-api22-"); ok {
		return "gpYule-api22-" + rest, true
	}
	if rest, ok := strings.CutPrefix(name, "mydouyin-tv-"); ok {
		return "gpYule-" + rest, true
	}
	return "", false
}

// augmentSHA256SUMS appends legacy mydouyin-tv-*.apk alias lines for every
// gpYule-*.apk entry (with the exact same SHA-256) so pre-0.3.11 clients find
// the latest release while 0.3.11+ clients continue to prefer gpYule-*.apk.
func augmentSHA256SUMS(raw []byte) []byte {
	seen := map[string]bool{}
	var origLines []string
	type entry struct {
		hash string
		name string
	}
	var entries []entry

	sc := bufio.NewScanner(bytes.NewReader(raw))
	for sc.Scan() {
		line := strings.TrimRight(sc.Text(), "\r")
		if strings.TrimSpace(line) == "" {
			continue
		}
		origLines = append(origLines, line)
		f := strings.Fields(line)
		if len(f) == 2 {
			name := strings.TrimPrefix(f[1], "*")
			seen[name] = true
			entries = append(entries, entry{hash: f[0], name: name})
		}
	}

	var out bytes.Buffer
	for _, line := range origLines {
		out.WriteString(line)
		out.WriteByte('\n')
	}
	for _, e := range entries {
		var alias string
		if rest, ok := strings.CutPrefix(e.name, "gpYule-api22-"); ok {
			alias = "mydouyin-tv-api22-" + rest
		} else if rest, ok := strings.CutPrefix(e.name, "gpYule-"); ok {
			alias = "mydouyin-tv-" + rest
		}
		if alias != "" && !seen[alias] {
			seen[alias] = true
			out.WriteString(e.hash)
			out.WriteString("  ")
			out.WriteString(alias)
			out.WriteByte('\n')
		}
	}
	return out.Bytes()
}

type mirrorHandler struct {
	upstreamBase string
	pathPrefix   string
	client       *http.Client
}

func newMirrorClient(transport http.RoundTripper) *http.Client {
	if transport == nil {
		transport = &http.Transport{
			Proxy: http.ProxyFromEnvironment,
			DialContext: (&net.Dialer{
				Timeout:   15 * time.Second,
				KeepAlive: 30 * time.Second,
			}).DialContext,
			ForceAttemptHTTP2:     true,
			MaxIdleConns:          32,
			MaxIdleConnsPerHost:   16,
			IdleConnTimeout:       60 * time.Second,
			TLSHandshakeTimeout:   15 * time.Second,
			ResponseHeaderTimeout: 25 * time.Second,
		}
	}
	return &http.Client{
		Transport: transport,
		CheckRedirect: func(req *http.Request, via []*http.Request) error {
			if len(via) >= 8 {
				return errors.New("stopped after 8 redirects")
			}
			// Preserve conditional/range headers across GitHub -> release-assets redirects.
			if len(via) > 0 {
				for _, h := range []string{"Range", "If-None-Match", "If-Modified-Since"} {
					if v := via[0].Header.Get(h); v != "" {
						req.Header.Set(h, v)
					}
				}
			}
			return nil
		},
	}
}

func newMirrorHandler(upstreamBase, pathPrefix string, client *http.Client) http.Handler {
	if !strings.HasSuffix(upstreamBase, "/") {
		upstreamBase += "/"
	}
	if !strings.HasPrefix(pathPrefix, "/") {
		pathPrefix = "/" + pathPrefix
	}
	if !strings.HasSuffix(pathPrefix, "/") {
		pathPrefix += "/"
	}
	if client == nil {
		client = newMirrorClient(nil)
	}
	return &mirrorHandler{
		upstreamBase: upstreamBase,
		pathPrefix:   pathPrefix,
		client:       client,
	}
}

func (h *mirrorHandler) fetchUpstream(r *http.Request, method, assetName string) (*http.Response, error) {
	targetURL := h.upstreamBase + assetName
	upReq, err := http.NewRequestWithContext(r.Context(), method, targetURL, nil)
	if err != nil {
		return nil, err
	}
	upReq.Header.Set("User-Agent", "mydouyin-dl/1.0")
	if assetName != "SHA256SUMS" {
		for _, hdr := range []string{"Range", "If-None-Match", "If-Modified-Since"} {
			if v := r.Header.Get(hdr); v != "" {
				upReq.Header.Set(hdr, v)
			}
		}
	}
	return h.client.Do(upReq)
}

func (h *mirrorHandler) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodGet && r.Method != http.MethodHead {
		w.Header().Set("Allow", "GET, HEAD")
		http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
		return
	}

	if r.URL.Path == "/" || r.URL.Path == "/healthz" {
		w.Header().Set("Content-Type", "text/plain; charset=utf-8")
		w.Header().Set("Cache-Control", "no-store")
		w.WriteHeader(http.StatusOK)
		if r.Method == http.MethodGet {
			_, _ = io.WriteString(w, "ok\n")
		}
		return
	}

	name, ok := strings.CutPrefix(r.URL.Path, h.pathPrefix)
	if !ok || !isAllowedAsset(name) {
		http.NotFound(w, r)
		return
	}

	upMethod := r.Method
	if name == "SHA256SUMS" {
		upMethod = http.MethodGet
	}
	resp, err := h.fetchUpstream(r, upMethod, name)
	if err != nil {
		if r.Context().Err() != nil {
			return
		}
		log.Printf("upstream error for %s: %v", name, err)
		http.Error(w, "upstream unavailable", http.StatusBadGateway)
		return
	}
	if resp.StatusCode == http.StatusNotFound {
		if alt, hasAlt := legacyToCurrentAsset(name); hasAlt {
			resp.Body.Close()
			resp, err = h.fetchUpstream(r, upMethod, alt)
			if err != nil {
				if r.Context().Err() != nil {
					return
				}
				log.Printf("upstream error for %s (alias %s): %v", name, alt, err)
				http.Error(w, "upstream unavailable", http.StatusBadGateway)
				return
			}
		}
	}
	defer resp.Body.Close()

	if name == "SHA256SUMS" && resp.StatusCode == http.StatusOK {
		raw, rerr := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
		if rerr != nil {
			if r.Context().Err() != nil {
				return
			}
			log.Printf("read error for %s: %v", name, rerr)
			http.Error(w, "upstream read error", http.StatusBadGateway)
			return
		}
		out := augmentSHA256SUMS(raw)
		w.Header().Set("Content-Type", "text/plain; charset=utf-8")
		w.Header().Set("Content-Length", strconv.Itoa(len(out)))
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("X-Robots-Tag", "noindex")
		w.WriteHeader(http.StatusOK)
		if r.Method != http.MethodHead {
			_, _ = w.Write(out)
		}
		return
	}

	for _, hdr := range []string{
		"Content-Type",
		"Content-Length",
		"Content-Range",
		"Accept-Ranges",
		"ETag",
		"Last-Modified",
		"Content-Disposition",
	} {
		if v := resp.Header.Get(hdr); v != "" {
			w.Header().Set(hdr, v)
		}
	}
	if isMetadataAsset(name) {
		w.Header().Set("Cache-Control", "no-store")
	} else if resp.StatusCode == http.StatusOK || resp.StatusCode == http.StatusPartialContent {
		w.Header().Set("Cache-Control", "public, max-age=86400")
	}
	w.Header().Set("X-Robots-Tag", "noindex")

	w.WriteHeader(resp.StatusCode)
	if r.Method == http.MethodHead {
		return
	}
	if _, err := io.Copy(w, resp.Body); err != nil && r.Context().Err() == nil {
		log.Printf("stream error for %s: %v", name, err)
	}
}

func envOr(key, fallback string) string {
	if v := strings.TrimSpace(os.Getenv(key)); v != "" {
		return v
	}
	return fallback
}

func main() {
	listenAddr := envOr("LISTEN_ADDR", defaultListenAddr)
	repo := envOr("GITHUB_REPO", defaultGitHubRepo)
	upstreamBase := envOr("UPSTREAM_BASE", "https://github.com/"+repo+"/releases/latest/download/")
	pathPrefix := envOr("PATH_PREFIX", defaultPathPrefix)

	srv := &http.Server{
		Addr:              listenAddr,
		Handler:           newMirrorHandler(upstreamBase, pathPrefix, nil),
		ReadHeaderTimeout: 10 * time.Second,
		IdleTimeout:       60 * time.Second,
	}

	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()

	go func() {
		<-ctx.Done()
		shutdownCtx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
		defer cancel()
		_ = srv.Shutdown(shutdownCtx)
	}()

	log.Printf("mydouyin-dl listening on %s -> %s (prefix %s)", listenAddr, upstreamBase, pathPrefix)
	if err := srv.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
		log.Fatalf("server failed: %v", err)
	}
}
