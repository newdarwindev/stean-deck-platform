package listener

import (
	"context"
	"crypto/tls"
	"errors"
	"fmt"
	"log"
	"math/rand/v2"
	"net/http"
	"slices"
	"time"

	"github.com/coder/websocket"
	"github.com/coder/websocket/wsjson"
	"github.com/newdarwindev/stean-deck-platform/modules/desktop/deck-live/internal/feed"
	"github.com/newdarwindev/stean-deck-platform/modules/desktop/deck-live/internal/link"
)

const fresh = 2 * time.Second

type tracker struct {
	initialized bool
	last        feed.Event
}

func (t *tracker) take(e feed.Event, now time.Time) ([]string, error) {
	age := now.Sub(time.UnixMilli(e.At))
	if age > fresh || age < -fresh {
		return nil, errors.New("stale frame or clocks out of sync")
	}
	if e.Version != feed.Version || !e.Receiver || !feed.Valid(e.Held) || !feed.Valid(e.Pressed) || !feed.Valid(e.Released) ||
		(!e.Online && len(e.Held) != 0) || (e.Type != feed.Change && len(e.Pressed)+len(e.Released) != 0) {
		return nil, errors.New("invalid frame")
	}
	last := t.last
	if !t.initialized && e.Type != feed.Snapshot {
		return nil, errors.New("missing baseline")
	}
	if t.initialized && e.Type != feed.Heartbeat && e.Seq != last.Seq+1 {
		return nil, errors.New("discontinuous sequence")
	}
	var buttons []string
	switch e.Type {
	case feed.Snapshot:
		// Never replay a key that was already down on (re)connection.
	case feed.Offline:
		if e.Online {
			return nil, errors.New("invalid offline notification")
		}
	case feed.Heartbeat:
		if e.Seq != last.Seq || e.Online != last.Online || !slices.Equal(e.Held, last.Held) {
			return nil, errors.New("inconsistent heartbeat")
		}
	case feed.Change:
		if !last.Online || !e.Online ||
			!slices.Equal(e.Pressed, feed.Difference(e.Held, last.Held)) ||
			!slices.Equal(e.Released, feed.Difference(last.Held, e.Held)) {
			return nil, errors.New("inconsistent transition")
		}
		for _, name := range e.Pressed {
			if _, ok := shortcuts[name]; ok {
				buttons = append(buttons, name)
			}
		}
	default:
		return nil, errors.New("unsupported frame type")
	}
	t.initialized = true
	t.last = e
	return buttons, nil
}

type Action func(context.Context, string) error

type Client struct {
	url     string
	http    *http.Client
	deliver Action
	timeout time.Duration
}

func New(server string, cfg *tls.Config, deliver Action) (*Client, error) {
	addr, err := link.Address(server)
	if err != nil {
		return nil, err
	}
	if cfg == nil || cfg.RootCAs == nil || cfg.InsecureSkipVerify || cfg.VerifyConnection == nil || len(cfg.Certificates) != 1 {
		return nil, errors.New("paired TLS identity required")
	}
	return &Client{
		url: "wss://" + addr.String() + "/ws",
		http: &http.Client{
			Transport:     &http.Transport{TLSClientConfig: cfg},
			CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
		},
		deliver: deliver,
		timeout: 4 * time.Second,
	}, nil
}

// A stream has no cursor or retry queue. Any break re-establishes a baseline.
func (c *Client) once(ctx context.Context) error {
	dialing, cancel := context.WithTimeout(ctx, 5*time.Second)
	conn, _, err := websocket.Dial(dialing, c.url, &websocket.DialOptions{HTTPClient: c.http})
	cancel()
	if err != nil {
		return err
	}
	defer conn.CloseNow()
	conn.SetReadLimit(4096)
	var state tracker
	for {
		reading, cancel := context.WithTimeout(ctx, c.timeout)
		var event feed.Event
		err = wsjson.Read(reading, conn, &event)
		cancel()
		if err != nil {
			return err
		}
		first := !state.initialized
		buttons, err := state.take(event, time.Now())
		if err != nil {
			return err
		}
		if first {
			log.Print("Connected to paired Deck feed")
		}
		for _, button := range buttons {
			// Bound session lookup as well as the age of queued transitions.
			until := time.UnixMilli(event.At).Add(fresh)
			if time.Until(until) < 150*time.Millisecond {
				continue
			}
			dispatch, cancel := context.WithDeadline(ctx, until)
			err = c.deliver(dispatch, button)
			cancel()
			if err != nil {
				log.Printf("%s shortcut unavailable: %v", button, err)
			}
		}
	}
}

func (c *Client) Run(ctx context.Context) {
	const base = 250 * time.Millisecond
	delay := base
	for ctx.Err() == nil {
		start := time.Now()
		err := c.once(ctx)
		if ctx.Err() != nil {
			return
		}
		if time.Since(start) >= 10*time.Second {
			delay = base
		}
		retry := delay + rand.N(delay/4)
		log.Printf("Feed disconnected: %v. Retrying in %s", err, retry.Round(time.Millisecond))
		select {
		case <-ctx.Done():
			return
		case <-time.After(retry):
		}
		delay = min(8*time.Second, delay*2)
	}
}

// DryRun only prints validated grip names and never opens a display.
func DryRun(_ context.Context, button string) error {
	fmt.Printf("Dry run: %s\n", button)
	return nil
}
