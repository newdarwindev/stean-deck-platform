package relay

import (
	"context"
	"encoding/json"
	"net/http"
	"net/netip"
	"time"

	"github.com/coder/websocket"
	"github.com/coder/websocket/wsjson"
	"github.com/newdarwindev/stean-deck-platform/modules/desktop/deck-live/web"
)

// Handler exposes the same read-only feed on two separate listeners. Only the
// authenticated one can indicate a connected Strix. No client can post input.
func (h *Hub) Handler(allow netip.Prefix, receiver bool) http.Handler {
	slots := make(chan struct{}, 64)
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("Referrer-Policy", "no-referrer")
		w.Header().Set("Content-Security-Policy", "default-src 'self'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
		addr, err := netip.ParseAddrPort(r.RemoteAddr)
		if err != nil || !allow.Contains(addr.Addr().Unmap()) ||
			(receiver && (r.TLS == nil || len(r.TLS.VerifiedChains) == 0)) {
			http.Error(w, "Forbidden", http.StatusForbidden)
			return
		}
		if r.Method != http.MethodGet && r.Method != http.MethodHead {
			w.Header().Set("Allow", "GET, HEAD")
			http.Error(w, "Read only", http.StatusMethodNotAllowed)
			return
		}
		if r.URL.Path == "/ws" {
			select {
			case slots <- struct{}{}:
				defer func() { <-slots }()
			default:
				http.Error(w, "Stream busy", http.StatusServiceUnavailable)
				return
			}
			h.stream(w, r, receiver)
			return
		}
		if receiver {
			http.NotFound(w, r)
			return
		}
		switch r.URL.Path {
		case "/api/v1/state", "/healthz":
			w.Header().Set("Content-Type", "application/json")
			event := h.Snapshot()
			if r.URL.Path == "/healthz" {
				if !event.Online {
					w.WriteHeader(http.StatusServiceUnavailable)
				}
				_ = json.NewEncoder(w).Encode(map[string]bool{"online": event.Online, "receiver": event.Receiver})
				return
			}
			_ = json.NewEncoder(w).Encode(event)
		default:
			mime, data := web.Asset(r.URL.Path)
			if data == nil {
				http.NotFound(w, r)
				return
			}
			w.Header().Set("Content-Type", mime)
			_, _ = w.Write(data)

		}
	})
}

func (h *Hub) stream(w http.ResponseWriter, r *http.Request, receiver bool) {
	conn, err := websocket.Accept(w, r, nil)
	if err != nil {
		return
	}
	defer conn.CloseNow()
	conn.SetReadLimit(1024)
	// Handle control frames. Even one inbound data message closes the stream.
	ctx := conn.CloseRead(r.Context())
	c := h.subscribe(receiver)
	defer h.unsubscribe(c)
	probe := time.NewTicker(5 * time.Second)
	defer probe.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-c.stop:
			return
		case <-probe.C:
			bounded, cancel := context.WithTimeout(ctx, 2*time.Second)
			err = conn.Ping(bounded)
			cancel()
		case event := <-c.events:
			bounded, cancel := context.WithTimeout(ctx, time.Second)
			err = wsjson.Write(bounded, conn, event)
			cancel()
		}
		if err != nil {
			return
		}
	}
}
