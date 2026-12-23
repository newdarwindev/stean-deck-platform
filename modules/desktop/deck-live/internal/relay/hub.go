// Package relay bridges the one local HID observer to read-only network clients.
package relay

import (
	"context"
	"errors"
	"net"
	"os"
	"sync"
	"time"

	"github.com/newdarwindev/stean-deck-platform/modules/desktop/deck-live/internal/feed"
)

type subscriber struct {
	events chan feed.Event
	stop   chan struct{}
}

type Hub struct {
	mu       sync.Mutex
	state    feed.State
	clients  map[*subscriber]struct{}
	receiver *subscriber
}

func New() *Hub { return &Hub{clients: make(map[*subscriber]struct{})} }

func (h *Hub) snapshot() feed.Event {
	event := h.state.Frame(feed.Snapshot, time.Now())
	event.Receiver = h.receiver != nil
	return event
}

func (h *Hub) Snapshot() feed.Event {
	h.mu.Lock()
	defer h.mu.Unlock()
	return h.snapshot()
}

func (h *Hub) subscribe(receiver bool) *subscriber {
	h.mu.Lock()
	defer h.mu.Unlock()
	c := &subscriber{events: make(chan feed.Event, 16), stop: make(chan struct{})}
	if receiver {
		if h.receiver != nil {
			h.remove(h.receiver)
		}
		h.receiver = c
	}
	// A snapshot and registration are atomic with respect to new presses.
	h.clients[c] = struct{}{}
	c.events <- h.snapshot()
	return c
}

func (h *Hub) remove(c *subscriber) {
	if _, ok := h.clients[c]; ok {
		delete(h.clients, c)
		if h.receiver == c {
			h.receiver = nil
		}
		close(c.stop)
	}
}

func (h *Hub) unsubscribe(c *subscriber) {
	h.mu.Lock()
	defer h.mu.Unlock()
	h.remove(c)
}

// Never let a slow browser block the controller or another client. Reconnect
// with a snapshot instead of replaying a partially delivered queue.
func (h *Hub) broadcast(e feed.Event) {
	e.Receiver = h.receiver != nil
	for client := range h.clients {
		select {
		case client.events <- e:
		default:
			h.remove(client)
		}
	}
}

func (h *Hub) Apply(s feed.Sample, now time.Time) {
	h.mu.Lock()
	defer h.mu.Unlock()
	if e, ok := h.state.Update(s, now); ok {
		h.broadcast(e)
	}
}

func (h *Hub) Pulses(ctx context.Context) {
	tick := time.NewTicker(time.Second)
	defer tick.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-tick.C:
			h.mu.Lock()
			h.broadcast(h.state.Tick(time.Now()))
			h.mu.Unlock()
		}
	}
}

// Socket must live inside the observer user's private systemd RuntimeDirectory.
func Socket(path string) (*net.UnixConn, error) {
	if info, err := os.Lstat(path); err == nil {
		if info.Mode()&os.ModeSocket == 0 {
			return nil, errors.New("input path is not a socket")
		}
		if err := os.Remove(path); err != nil {
			return nil, err
		}
	} else if !os.IsNotExist(err) {
		return nil, err
	}
	c, err := net.ListenUnixgram("unixgram", &net.UnixAddr{Name: path, Net: "unixgram"})
	if err != nil {
		return nil, err
	}
	if err := os.Chmod(path, 0600); err != nil {
		c.Close()
		return nil, err
	}
	return c, nil
}

func (h *Hub) Listen(c *net.UnixConn) error {
	var packet [1025]byte
	for {
		n, err := c.Read(packet[:])
		if err != nil {
			return err
		}
		if n == len(packet) {
			continue
		}
		if sample, err := feed.ParseSample(packet[:n]); err == nil {
			h.Apply(sample, time.Now())
		}
	}
}
