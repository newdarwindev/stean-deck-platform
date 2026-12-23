// Package feed defines the public, read-only Steam Deck button protocol.
package feed

import (
	"encoding/json"
	"errors"
	"slices"
	"time"
)

const (
	Version       = 1
	Snapshot      = "snapshot"
	Change        = "change"
	Heartbeat     = "heartbeat"
	Offline       = "offline"
	SourceTimeout = 2500 * time.Millisecond
)

var Names = []string{
	"A", "B", "X", "Y", "UP", "RIGHT", "DOWN", "LEFT", "VIEW", "MENU", "STEAM", "QUICK",
	"L1", "R1", "L2", "R2", "L3", "R3", "L_PAD", "R_PAD", "L4", "L5", "R4", "R5",
}

// Sample travels only over the local, private datagram socket.
type Sample struct {
	Number uint64   `json:"sample"`
	Held   []string `json:"held"`
}

// Event always contains the entire current state. Only Change can carry edges.
type Event struct {
	Version  int      `json:"v"`
	Type     string   `json:"type"`
	Seq      uint64   `json:"seq"`
	At       int64    `json:"at"`
	Online   bool     `json:"online"`
	Receiver bool     `json:"receiver"`
	Held     []string `json:"held"`
	Pressed  []string `json:"pressed"`
	Released []string `json:"released"`
}

func Valid(keys []string) bool {
	if keys == nil || len(keys) > len(Names) {
		return false
	}
	for i, key := range keys {
		if !slices.Contains(Names, key) || slices.Contains(keys[:i], key) {
			return false
		}
	}
	return true
}

func ParseSample(data []byte) (Sample, error) {
	var s Sample
	if err := json.Unmarshal(data, &s); err != nil || s.Number == 0 || !Valid(s.Held) {
		return Sample{}, errors.New("invalid button sample")
	}
	return s, nil
}

func Difference(a, b []string) []string {
	out := []string{}
	for _, k := range a {
		if !slices.Contains(b, k) {
			out = append(out, k)
		}
	}
	return out
}

// State converts a complete button set into edges. A restarted or lossy source
// must establish a new baseline, even if a grip is held at that instant.
type State struct {
	last Sample
	seen time.Time
	seq  uint64
}

func (s *State) Frame(kind string, now time.Time) Event {
	return Event{Version: Version, Type: kind, Seq: s.seq, At: now.UnixMilli(),
		Online: !s.seen.IsZero(), Held: append([]string{}, s.last.Held...),
		Pressed: []string{}, Released: []string{}}
}

func (s *State) Update(next Sample, now time.Time) (Event, bool) {
	prev := s.last
	reset := s.seen.IsZero() || now.Sub(s.seen) >= SourceTimeout || next.Number != prev.Number+1
	s.last, s.seen = next, now
	if reset {
		s.seq++
		return s.Frame(Snapshot, now), true
	}
	if slices.Equal(prev.Held, next.Held) {
		return Event{}, false
	}
	added, removed := Difference(next.Held, prev.Held), Difference(prev.Held, next.Held)
	if len(added)+len(removed) == 0 {
		return Event{}, false
	}
	s.seq++
	frame := s.Frame(Change, now)
	frame.Pressed, frame.Released = added, removed
	return frame, true
}

func (s *State) Tick(now time.Time) Event {
	if !s.seen.IsZero() && now.Sub(s.seen) >= SourceTimeout {
		s.last = Sample{}
		s.seen = time.Time{}
		s.seq++
		return s.Frame(Offline, now)
	}
	return s.Frame(Heartbeat, now)
}
