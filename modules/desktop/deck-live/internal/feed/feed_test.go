package feed

import (
	"encoding/json"
	"slices"
	"testing"
	"time"
)

func TestSamples(t *testing.T) {
	for _, bad := range []string{"", "{}", `{"sample":1,"held":null}`, `{"held":["A"]}`,
		`{"sample":1,"held":["L4","L4"]}`, `{"sample":1,"held":["Print"]}`, `{"sample":3.2,"held":[]}`} {
		if _, err := ParseSample([]byte(bad)); err == nil {
			t.Errorf("accepted %s", bad)
		}
	}
	data, _ := json.Marshal(Sample{2, Names})
	s, err := ParseSample(data)
	if err != nil || s.Number != 2 || len(s.Held) != 24 {
		t.Fatalf("%+v %v", s, err)
	}
}

func TestCompleteStateAndRisingEdges(t *testing.T) {
	now := time.Now()
	var state State
	if e := state.Frame(Snapshot, now); e.Online || e.Held == nil || e.Pressed == nil || e.Released == nil {
		t.Fatal(e)
	}
	first, ok := state.Update(Sample{55, []string{"L4"}}, now)
	if !ok || first.Type != Snapshot || first.Seq != 1 || !first.Online || len(first.Pressed) != 0 {
		t.Fatal(first)
	}
	if _, ok := state.Update(Sample{56, []string{"L4"}}, now); ok {
		t.Error("repeated press")
	}
	e, ok := state.Update(Sample{57, []string{"A", "R5"}}, now)
	if !ok || e.Type != Change || e.Seq != 2 || !slices.Equal(e.Pressed, []string{"A", "R5"}) || !slices.Equal(e.Released, []string{"L4"}) {
		t.Fatal(e)
	}
	if _, ok := state.Update(Sample{58, []string{"R5", "A"}}, now); ok {
		t.Error("order is not a change")
	}
	if e := state.Tick(now.Add(time.Second)); e.Type != Heartbeat || !e.Online || e.Seq != 2 {
		t.Fatal(e)
	}
	if e := state.Tick(now.Add(SourceTimeout)); e.Type != Offline || e.Online || e.Seq != 3 || len(e.Held) > 0 {
		t.Fatal(e)
	}
	if e := state.Tick(now.Add(time.Minute)); e.Type != Heartbeat || e.Online {
		t.Fatal(e)
	}
}

func TestRestartLossAndStallRebaseline(t *testing.T) {
	for _, next := range []uint64{1, 22, 23, 52} {
		var state State
		now := time.Now()
		state.Update(Sample{22, []string{}}, now)
		if next == 23 {
			now = now.Add(SourceTimeout)
		}
		e, ok := state.Update(Sample{next, []string{"R4"}}, now)
		if !ok || e.Type != Snapshot || len(e.Pressed) != 0 || !e.Online || e.Held[0] != "R4" {
			t.Fatal(e)
		}
	}
}
