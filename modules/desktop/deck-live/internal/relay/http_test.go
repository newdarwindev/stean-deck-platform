package relay

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/netip"
	"strings"
	"testing"
	"time"

	"github.com/coder/websocket"
	"github.com/coder/websocket/wsjson"
	"github.com/newdarwindev/stean-deck-platform/modules/desktop/deck-live/internal/feed"
)

var loopback = netip.MustParsePrefix("127.0.0.0/8")

func TestReadOnlyDashboard(t *testing.T) {
	h := New()
	public := h.Handler(loopback, false)
	get := func(handler http.Handler, method, addr, path string, code int, want string) {
		t.Helper()
		request := httptest.NewRequest(method, path, nil)
		request.RemoteAddr = addr
		request.Header.Set("X-Forwarded-For", "127.0.0.1")
		rr := httptest.NewRecorder()
		handler.ServeHTTP(rr, request)
		if rr.Code != code || !strings.Contains(rr.Body.String(), want) || rr.Header().Get("Cache-Control") != "no-store" {
			t.Errorf("%v %v got %v, expected %v and %q", method, path, rr.Code, code, want)
		}
	}
	addr := "127.0.0.1:3210"
	get(public, "GET", addr, "/", 200, `id="deck"`)
	for _, key := range feed.Names {
		get(public, "GET", addr, "/", 200, `data-key="`+key+`"`)
	}
	get(public, "GET", addr, "/app.js", 200, "new WebSocket")
	get(public, "GET", addr, "/style.css", 200, "prefers-reduced-motion")
	get(public, "GET", addr, "/favicon.svg", 200, "<svg")
	get(public, "GET", addr, "/api/v1/state", 200, `"type":"snapshot"`)
	get(public, "GET", addr, "/healthz", 503, `"online":false`)
	h.Apply(feed.Sample{Number: 1, Held: []string{"L4"}}, time.Now())
	get(public, "GET", addr, "/healthz", 200, `"online":true`)
	get(public, "GET", addr, "/api/v1/state", 200, `"held":["L4"]`)
	get(public, "POST", addr, "/ws", 405, "Read only")
	get(public, "PUT", addr, "/api/v1/state", 405, "Read only")
	get(public, "GET", addr, "/unknown", 404, "")
	get(public, "GET", "192.0.2.5:43", "/", 403, "")
	get(public, "GET", "bad", "/", 403, "")
	get(h.Handler(loopback, true), "GET", addr, "/ws", 403, "")
}

func TestPublicWebSocket(t *testing.T) {
	h := New()
	srv := httptest.NewServer(h.Handler(loopback, false))
	defer srv.Close()
	ctx, cancel := context.WithTimeout(t.Context(), 4*time.Second)
	defer cancel()
	url := "ws" + strings.TrimPrefix(srv.URL, "http") + "/ws"
	if conn, resp, err := websocket.Dial(ctx, url, &websocket.DialOptions{HTTPHeader: http.Header{"Origin": {"https://example.invalid"}}}); err == nil || resp == nil || resp.StatusCode != 403 {
		if conn != nil {
			conn.CloseNow()
		}
		t.Fatal("unexpected origin accepted")
	}
	h.Apply(feed.Sample{Number: 1, Held: []string{}}, time.Now())
	conn, _, err := websocket.Dial(ctx, url, nil)
	if err != nil {
		t.Fatal(err)
	}
	defer conn.CloseNow()
	var e feed.Event
	if err := wsjson.Read(ctx, conn, &e); err != nil || e.Type != feed.Snapshot || e.Receiver {
		t.Fatalf("%+v %v", e, err)
	}
	h.Apply(feed.Sample{Number: 2, Held: []string{"R5"}}, time.Now())
	if err := wsjson.Read(ctx, conn, &e); err != nil || e.Type != feed.Change || len(e.Pressed) != 1 || e.Pressed[0] != "R5" {
		t.Fatalf("%+v %v", e, err)
	}
	if err := wsjson.Write(ctx, conn, e); err != nil {
		t.Fatal(err)
	}
	_, _, err = conn.Read(ctx)
	if websocket.CloseStatus(err) != websocket.StatusPolicyViolation {
		t.Fatalf("expected read-only rejection: %v", err)
	}
	if h.Snapshot().Seq != 2 || h.Snapshot().Receiver {
		t.Fatal("client changed hub state")
	}
}
