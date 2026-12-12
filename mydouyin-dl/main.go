package main

import (
	"context"
	"errors"
	"io"
	"log"
	"net"
	"net/http"
	"os"
	"os/signal"
	"regexp"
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

	targetURL := h.upstreamBase + name
	upReq, err := http.NewRequestWithContext(r.Context(), r.Method, targetURL, nil)
	if err != nil {
		http.Error(w, "bad upstream request", http.StatusInternalServerError)
		return
	}
	upReq.Header.Set("User-Agent", "mydouyin-dl/1.0")
	for _, hdr := range []string{"Range", "If-None-Match", "If-Modified-Since"} {
		if v := r.Header.Get(hdr); v != "" {
			upReq.Header.Set(hdr, v)
		}
	}

	resp, err := h.client.Do(upReq)
	if err != nil {
		if r.Context().Err() != nil {
			return
		}
		log.Printf("upstream error for %s: %v", name, err)
		http.Error(w, "upstream unavailable", http.StatusBadGateway)
		return
	}
	defer resp.Body.Close()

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
