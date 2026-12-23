package listener

import (
	"context"
	"errors"
	"strings"
	"testing"
)

const localSession = `User=1000
Seat=seat0
Display=:1
Remote=no
Service=lightdm
Type=x11
Class=user
Active=yes
LockedHint=no`

const remoteSession = `User=1000
Seat=
Display=:12
Remote=yes
Service=xrdp-sesman
Type=x11
Class=user
Active=yes
LockedHint=no`

const both = localSession + "\n\n" + remoteSession

func fakeLogin(data string) query {
	return func(_ context.Context, args ...string) ([]byte, error) {
		if args[0] == "show-user" {
			return []byte("4 7"), nil
		}
		return []byte(data), nil
	}
}

func TestFourFixedDestinations(t *testing.T) {
	for _, want := range []struct{ button, display, key string }{
		{"L4", ":1", "Print"}, {"L5", ":12", "Print"},
		{"R4", ":1", "XF86AudioNext"}, {"R5", ":1", "ctrl+XF86AudioNext"},
	} {
		calls := 0
		err := dispatch(t.Context(), want.button, "1000", fakeLogin(both), func(_ context.Context, display, key string) error {
			calls++
			if display != want.display || key != want.key {
				t.Errorf("%s produced %s on %s", want.button, key, display)
			}
			return nil
		})
		if err != nil || calls != 1 {
			t.Fatal(calls, err)
		}
	}
}

func TestIndependentDestinations(t *testing.T) {
	for _, want := range []struct{ session, button, display, key string }{
		{localSession, "R4", ":1", "XF86AudioNext"},
		{localSession, "L4", ":1", "Print"},
		{remoteSession, "L5", ":12", "Print"},
	} {
		display, key, err := parseScreens(want.session, "1000").route(want.button)
		if err != nil || display != want.display || key != want.key {
			t.Errorf("%s produced %s on %s: %v", want.button, key, display, err)
		}
	}
}

func TestNoFallbackOrCommands(t *testing.T) {
	type test struct{ data, key string }
	cases := []test{
		{localSession, "L5"}, {localSession, "R5"},
		{remoteSession, "L4"}, {remoteSession, "R4"}, {remoteSession, "R5"},
		{both + "\n\n" + remoteSession, "L5"}, {both + "\n\n" + remoteSession, "R5"},
		{both + "\n\n" + localSession, "L4"}, {both + "\n\n" + localSession, "R4"},
		{both, "CTRL"}, {both, "R5 --key Print"}, {both, "A"},
	}
	for _, pair := range [][2]string{
		{"1000", "1001"}, {"LockedHint=no", "LockedHint=yes"}, {"Active=yes", "Active=no"},
		{"Class=user", "Class=manager"}, {"x11", "wayland"}, {":12", "remote:10"}, {":12", ":1;exit"},
		{"Service=xrdp-sesman", "Service=sshd"}, {"Remote=yes", "Remote=no"},
	} {
		data := localSession + "\n\n" + strings.ReplaceAll(remoteSession, pair[0], pair[1])
		cases = append(cases, test{data, "L5"}, test{data, "R5"})
	}
	for _, c := range cases {
		err := dispatch(t.Context(), c.key, "1000", fakeLogin(c.data), func(context.Context, string, string) error {
			t.Errorf("unexpected delivery for %s", c.key)
			return nil
		})
		if err == nil {
			t.Errorf("accepted %v", c)
		}
	}
}

func TestSessionQueryErrors(t *testing.T) {
	for _, first := range []string{"", "-a", "3", "failure"} {
		fake := func(_ context.Context, args ...string) ([]byte, error) {
			if first == "failure" || args[0] == "show-session" {
				return nil, errors.New("unavailable")
			}
			return []byte(first), nil
		}
		if err := dispatch(t.Context(), "L4", "1000", fake, nil); err == nil {
			t.Fatal("no fallback")
		}
	}
	if _, _, err := (screens{}).route("A"); err == nil {
		t.Fatal("accepted non-grip")
	}
	ctx, cancel := context.WithCancel(t.Context())
	cancel()
	if err := dispatch(ctx, "L4", "1000", fakeLogin(both), nil); !errors.Is(err, context.Canceled) {
		t.Fatal(err)
	}
}
