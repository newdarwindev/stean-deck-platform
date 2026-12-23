package listener

import (
	"context"
	"errors"
	"slices"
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
		{"L4", ":1", "screenshot"}, {"L5", ":12", "screenshot"},
		{"R4", ":1", "next-workspace"}, {"R5", ":12", "next-workspace"},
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
		{localSession, "R4", ":1", "next-workspace"},
		{localSession, "L4", ":1", "screenshot"},
		{remoteSession, "L5", ":12", "screenshot"},
		{remoteSession, "R5", ":12", "next-workspace"},
		{strings.Replace(both, "LockedHint=no", "LockedHint=yes", 1), "R5", ":12", "next-workspace"},
		{strings.Replace(both, "Class=user", "Class=greeter", 1), "R5", ":12", "next-workspace"},
		{both + "\n\n" + localSession, "R5", ":12", "next-workspace"},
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
		{remoteSession, "L4"}, {remoteSession, "R4"},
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

func TestDesktopActions(t *testing.T) {
	for _, test := range []struct {
		name, action      string
		answers, commands []string
		wantErr           bool
	}{
		{"screenshot", "screenshot", []string{""}, []string{"key --clearmodifiers --delay 15 Print"}, false},
		{"normal", "next-workspace", []string{"3\n15\n", "", "4"}, []string{"get_desktop get_num_desktops", "set_desktop 4", "get_desktop"}, false},
		{"wrap", "next-workspace", []string{"2 3", "", "2", "0"}, []string{"get_desktop get_num_desktops", "set_desktop 0", "get_desktop", "get_desktop"}, false},
		{"only one", "next-workspace", []string{"0 1"}, []string{"get_desktop get_num_desktops"}, false},
		{"invalid current", "next-workspace", []string{"15 15"}, []string{"get_desktop get_num_desktops"}, true},
		{"missing", "next-workspace", []string{"-1 3"}, []string{"get_desktop get_num_desktops"}, true},
		{"invalid count", "next-workspace", []string{"0 0"}, []string{"get_desktop get_num_desktops"}, true},
		{"invalid reply", "next-workspace", []string{"0 3 4"}, []string{"get_desktop get_num_desktops"}, true},
		{"non numeric", "next-workspace", []string{"a 3"}, []string{"get_desktop get_num_desktops"}, true},
		{"query failure", "next-workspace", nil, []string{"get_desktop get_num_desktops"}, true},
		{"set failure", "next-workspace", []string{"0 3"}, []string{"get_desktop get_num_desktops", "set_desktop 1"}, true},
		{"readback failure", "next-workspace", []string{"0 3", ""}, []string{"get_desktop get_num_desktops", "set_desktop 1", "get_desktop"}, true},
		{"arbitrary key", "ctrl+XF86AudioNext", nil, nil, true},
	} {
		t.Run(test.name, func(t *testing.T) {
			var commands []string
			err := perform(t.Context(), test.action, func(_ context.Context, args ...string) ([]byte, error) {
				commands = append(commands, strings.Join(args, " "))
				if len(commands) > len(test.answers) {
					return nil, errors.New("display unavailable")
				}
				return []byte(test.answers[len(commands)-1]), nil
			})
			if (err != nil) != test.wantErr || !slices.Equal(commands, test.commands) {
				t.Fatalf("commands %q, error %v", commands, err)
			}
		})
	}
}

func TestUnconfirmedMoveDoesNotRetryOrFireKeys(t *testing.T) {
	steps := 0
	err := perform(t.Context(), "next-workspace", func(_ context.Context, args ...string) ([]byte, error) {
		switch strings.Join(args, " ") {
		case "get_desktop get_num_desktops":
			return []byte("0 3"), nil
		case "set_desktop 1":
			steps++
			return nil, nil
		case "get_desktop":
			return []byte("0"), nil
		default:
			t.Fatal(args)
			return nil, nil
		}
	})
	if err == nil || steps != 1 {
		t.Fatal(steps, err)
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
