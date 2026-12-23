package listener

import (
	"context"
	"crypto/tls"
	"errors"
	"net/http"
	"net/http/httptest"
	"net/netip"
	"slices"
	"sync/atomic"
	"testing"
	"time"

	"github.com/newdarwindev/stean-deck-platform/modules/desktop/deck-live/internal/feed"
	"github.com/newdarwindev/stean-deck-platform/modules/desktop/deck-live/internal/link"
	"github.com/newdarwindev/stean-deck-platform/modules/desktop/deck-live/internal/relay"
	"github.com/newdarwindev/stean-deck-platform/modules/desktop/deck-live/internal/testcert"
)

func TestFreshEdgesOnly(t *testing.T) {
	var track tracker
	now := time.Now()
	var s feed.State
	check := func(e feed.Event, want ...string) {
		t.Helper()
		e.Receiver = true
		got, err := track.take(e, now)
		if err != nil || !slices.Equal(got, want) {
			t.Fatalf("%+v: %v err=%v", e, got, err)
		}
	}
	check(s.Frame(feed.Snapshot, now))
	first, _ := s.Update(feed.Sample{Number: 1, Held: []string{"L4"}}, now)
	check(first)
	check(s.Tick(now))
	pressed, _ := s.Update(feed.Sample{Number: 2, Held: []string{"A", "R4", "L4", "L5"}}, now)
	check(pressed, "R4", "L5")
	check(s.Tick(now))
	release, _ := s.Update(feed.Sample{Number: 3, Held: []string{}}, now)
	check(release)
	reset, _ := s.Update(feed.Sample{Number: 8, Held: []string{"L4"}}, now)
	check(reset)
	now = now.Add(3 * time.Second)
	check(s.Tick(now))
	check(s.Tick(now))
	again, _ := s.Update(feed.Sample{Number: 9, Held: []string{"R5"}}, now)
	check(again)
}

func TestRejectInvalidFrames(t *testing.T) {
	now := time.Now()
	var s feed.State
	first, _ := s.Update(feed.Sample{Number: 1, Held: []string{}}, now)
	first.Receiver = true
	press, _ := s.Update(feed.Sample{Number: 2, Held: []string{"R4"}}, now)
	press.Receiver = true
	if _, err := new(tracker).take(press, now); err == nil {
		t.Fatal("edge before baseline")
	}
	for _, edit := range []func(*feed.Event){
		func(e *feed.Event) { e.Version++ }, func(e *feed.Event) { e.Seq++ }, func(e *feed.Event) { e.Seq-- },
		func(e *feed.Event) { e.At = now.Add(-3 * time.Second).UnixMilli() },
		func(e *feed.Event) { e.At = now.Add(3 * time.Second).UnixMilli() },
		func(e *feed.Event) { e.Receiver = false }, func(e *feed.Event) { e.Online = false },
		func(e *feed.Event) { e.Type = "send" }, func(e *feed.Event) { e.Type = feed.Snapshot },
		func(e *feed.Event) { e.Pressed = []string{"R5"} }, func(e *feed.Event) { e.Pressed = []string{"R4", "R4"} },
		func(e *feed.Event) { e.Released = []string{"L4"} }, func(e *feed.Event) { e.Pressed = []string{"Print"} },
		func(e *feed.Event) { e.Type = feed.Heartbeat; e.Pressed = []string{} },
		func(e *feed.Event) { e.Type = feed.Offline; e.Pressed = []string{} },
		func(e *feed.Event) { e.Type = "custom"; e.Pressed = []string{} },
	} {
		var tr tracker
		_, _ = tr.take(first, now)
		invalid := press
		edit(&invalid)
		if out, err := tr.take(invalid, now); err == nil || len(out) != 0 {
			t.Fatal(invalid)
		}
	}
}

func pair(t *testing.T) (*tls.Config, *tls.Config) {
	t.Helper()
	cert, key := testcert.Identity(t, true)
	peer, priv := testcert.Identity(t, false)
	server, err := link.TLS(cert, key, peer, true)
	if err != nil {
		t.Fatal(err)
	}
	client, err := link.TLS(peer, priv, cert, false)
	if err != nil {
		t.Fatal(err)
	}
	return server, client
}

func TestRequiresPairedStream(t *testing.T) {
	if _, err := New("127.0.0.1:8766", nil, DryRun); err == nil {
		t.Fatal("missing TLS")
	}
	if _, err := New("ws://127.0.0.1/ws", nil, DryRun); err == nil {
		t.Fatal("accepted URL")
	}
	server, client := pair(t)
	_, other := pair(t)
	h := relay.New()
	srv := httptest.NewUnstartedServer(h.Handler(netip.MustParsePrefix("127.0.0.1/32"), true))
	srv.TLS = server
	srv.StartTLS()
	defer srv.Close()
	badClient, badServer := client.Clone(), client.Clone()
	badClient.Certificates = other.Certificates
	badServer.RootCAs = other.RootCAs
	for _, wrong := range []*tls.Config{badClient, badServer} {
		c, err := New(srv.Listener.Addr().String(), wrong, DryRun)
		if err != nil {
			t.Fatal(err)
		}
		ctx, cancel := context.WithTimeout(t.Context(), time.Second)
		err = c.once(ctx)
		cancel()
		if err == nil || errors.Is(err, context.DeadlineExceeded) || h.Snapshot().Receiver {
			t.Fatal("unexpected pairing", err)
		}
	}
}

func waitFor(t *testing.T, condition func() bool) {
	t.Helper()
	deadline := time.Now().Add(4 * time.Second)
	for !condition() {
		if time.Now().After(deadline) {
			t.Fatal("condition timed out")
		}
		time.Sleep(5 * time.Millisecond)
	}
}

func TestPairedReconnectSkipsHeldAndDeliversExactlyOnce(t *testing.T) {
	h := relay.New()
	h.Apply(feed.Sample{Number: 1, Held: []string{"L5"}}, time.Now())
	server, cfg := pair(t)
	handler := h.Handler(netip.MustParsePrefix("127.0.0.1/32"), true)
	var connections atomic.Int32
	srv := httptest.NewUnstartedServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		connections.Add(1)
		handler.ServeHTTP(w, r)
	}))
	srv.TLS = server
	srv.StartTLS()
	defer srv.Close()
	delivered := make(chan string, 10)
	client, err := New(srv.Listener.Addr().String(), cfg, func(_ context.Context, key string) error {
		delivered <- key
		return nil
	})
	if err != nil {
		t.Fatal(err)
	}
	// No heartbeat on this fixture. The client must detect a silently stalled socket.
	client.timeout = 350 * time.Millisecond
	ctx, cancel := context.WithCancel(t.Context())
	defer cancel()
	stopped := make(chan struct{})
	go func() { client.Run(ctx); close(stopped) }()
	waitFor(t, func() bool { return h.Snapshot().Receiver })
	h.Apply(feed.Sample{Number: 2, Held: []string{"R4", "L5"}}, time.Now())
	waitFor(t, func() bool { return len(delivered) > 0 })
	if key := <-delivered; key != "R4" {
		t.Fatal(key)
	}
	waitFor(t, func() bool { return connections.Load() >= 2 && h.Snapshot().Receiver })
	h.Apply(feed.Sample{Number: 3, Held: []string{}}, time.Now())
	h.Apply(feed.Sample{Number: 4, Held: []string{"R5"}}, time.Now())
	waitFor(t, func() bool { return len(delivered) > 0 })
	if key := <-delivered; key != "R5" || len(delivered) != 0 {
		t.Fatal("unexpected replay", key)
	}
	cancel()
	select {
	case <-stopped:
	case <-time.After(2 * time.Second):
		t.Fatal("listener did not stop")
	}
	waitFor(t, func() bool { return !h.Snapshot().Receiver })
}
