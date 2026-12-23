package relay

import (
	"context"
	"net"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/newdarwindev/stean-deck-platform/modules/desktop/deck-live/internal/feed"
)

func TestSlowBrowserDoesNotStallReceiver(t *testing.T) {
	h := New()
	stalled := h.subscribe(false)
	prior := h.subscribe(true)
	receiver := h.subscribe(true)
	defer h.unsubscribe(receiver)
	select {
	case <-prior.stop:
	default:
		t.Fatal("second receiver did not supersede first")
	}
	if e := <-receiver.events; e.Online || !e.Receiver || e.Type != feed.Snapshot {
		t.Fatal(e)
	}
	for i := uint64(1); i <= 50; i++ {
		held := []string{}
		if i%2 == 0 {
			held = []string{"L5"}
		}
		h.Apply(feed.Sample{Number: i, Held: held}, time.Now())
		if e := <-receiver.events; e.Seq != i || !e.Receiver {
			t.Fatal(e)
		}
	}
	select {
	case <-stalled.stop:
	default:
		t.Fatal("slow client still registered")
	}
	h.unsubscribe(receiver)
	if h.Snapshot().Receiver {
		t.Fatal("stale receiver status")
	}
}

func TestPulseExpiresHeld(t *testing.T) {
	h := New()
	ctx, cancel := context.WithCancel(t.Context())
	defer cancel()
	h.Apply(feed.Sample{Number: 1, Held: []string{"R5"}}, time.Now().Add(-feed.SourceTimeout))
	c := h.subscribe(false)
	<-c.events
	go h.Pulses(ctx)
	select {
	case e := <-c.events:
		if e.Type != feed.Offline || e.Online || len(e.Held) > 0 {
			t.Fatal(e)
		}
	case <-time.After(3 * time.Second):
		t.Fatal("no offline pulse")
	}
}

func TestPrivateSocket(t *testing.T) {
	// Keep names short even on macOS where TMPDIR can consume sun_path.
	d, err := os.MkdirTemp("/tmp", "deck")
	if err != nil {
		t.Fatal(err)
	}
	defer os.RemoveAll(d)
	p := filepath.Join(d, "input.sock")
	if err := os.WriteFile(p, nil, 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := Socket(p); err == nil {
		t.Fatal("replaced regular file")
	}
	if err := os.Remove(p); err != nil {
		t.Fatal(err)
	}
	stale, err := Socket(p)
	if err != nil {
		t.Fatal(err)
	}
	stale.Close()
	sock, err := Socket(p)
	if err != nil {
		t.Fatal(err)
	}
	defer sock.Close()
	if info, err := os.Stat(p); err != nil || info.Mode().Perm() != 0600 {
		t.Fatalf("%v %v", info, err)
	}
	h := New()
	c := h.subscribe(false)
	<-c.events
	done := make(chan error, 1)
	go func() { done <- h.Listen(sock) }()
	client, err := net.Dial("unixgram", p)
	if err != nil {
		t.Fatal(err)
	}
	defer client.Close()
	for _, data := range [][]byte{make([]byte, 2048), []byte("oops"), []byte(`{"sample":1,"held":["L5"]}`)} {
		if _, err := client.Write(data); err != nil {
			t.Fatal(err)
		}
	}
	select {
	case e := <-c.events:
		if !e.Online || len(e.Held) != 1 || e.Held[0] != "L5" || e.Type != feed.Snapshot {
			t.Fatal(e)
		}
	case <-time.After(time.Second):
		t.Fatal("no socket input")
	}
	sock.Close()
	if err := <-done; err == nil {
		t.Fatal("expected closed socket")
	}
}
