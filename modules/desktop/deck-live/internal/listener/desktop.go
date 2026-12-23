// Package listener turns fresh, authenticated grip edges into four fixed shortcuts.
package listener

import (
	"context"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"regexp"
	"strconv"
	"strings"
	"time"
)

type shortcut struct {
	key      string
	needsRDP bool
	onRDP    bool
}

// Ctrl+Next is the local Xfce binding that advances the incoming desktop.
// Print must be delivered directly on that desktop to remain unmodified.
var shortcuts = map[string]shortcut{
	"L4": {key: "XF86AudioNext"},
	"L5": {key: "Print"},
	"R4": {key: "ctrl+XF86AudioNext", needsRDP: true},
	"R5": {key: "Print", needsRDP: true, onRDP: true},
}

var (
	localDisplay = regexp.MustCompile(`^:[0-9]{1,5}(\.[0-9]+)?$`)
	sessionID    = regexp.MustCompile(`^[a-zA-Z0-9_][a-zA-Z0-9_-]*$`)
)

type screens struct {
	physical []string
	incoming []string
}

// A locked or inactive matching session also counts toward ambiguity. In
// particular, an existing desktop shortcut must never choose another session.
func parseScreens(data, uid string) screens {
	var out screens
	for _, block := range strings.Split(data, "\n\n") {
		fields := map[string]string{}
		for line := range strings.SplitSeq(block, "\n") {
			if name, value, ok := strings.Cut(line, "="); ok {
				fields[name] = value
			}
		}
		if fields["User"] != uid || fields["Class"] != "user" || fields["Type"] != "x11" {
			continue
		}
		display := ""
		if fields["Active"] == "yes" && fields["LockedHint"] == "no" && localDisplay.MatchString(fields["Display"]) {
			display = fields["Display"]
		}
		switch {
		case fields["Remote"] == "no" && fields["Seat"] == "seat0":
			out.physical = append(out.physical, display)
		case fields["Remote"] == "yes" && fields["Service"] == "xrdp-sesman":
			out.incoming = append(out.incoming, display)
		}
	}
	return out
}

type query func(context.Context, ...string) ([]byte, error)

func discover(ctx context.Context, uid string, run query) (screens, error) {
	data, err := run(ctx, "show-user", uid, "--value", "-p", "Sessions")
	if err != nil {
		return screens{}, fmt.Errorf("list sessions: %w", err)
	}
	ids := strings.Fields(string(data))
	if len(ids) == 0 {
		return screens{}, errors.New("no active login")
	}
	for _, id := range ids {
		if !sessionID.MatchString(id) {
			return screens{}, errors.New("unexpected login session ID")
		}
	}
	args := []string{"show-session", "-p", "User", "-p", "Seat", "-p", "Type", "-p", "Class", "-p", "Service", "-p", "Remote", "-p", "Active", "-p", "LockedHint", "-p", "Display"}
	data, err = run(ctx, append(args, ids...)...)
	if err != nil {
		return screens{}, fmt.Errorf("inspect sessions: %w", err)
	}
	return parseScreens(string(data), uid), nil
}

func login(ctx context.Context, args ...string) ([]byte, error) {
	return exec.CommandContext(ctx, "/usr/bin/loginctl", args...).Output()
}

func (s screens) route(button string) (display, key string, err error) {
	action, ok := shortcuts[button]
	if !ok {
		return "", "", errors.New("unknown grip")
	}
	if action.needsRDP && (len(s.incoming) != 1 || s.incoming[0] == "") {
		return "", "", errors.New("no unique, unlocked incoming X11 desktop")
	}
	if action.onRDP {
		return s.incoming[0], action.key, nil
	}
	if len(s.physical) != 1 || s.physical[0] == "" {
		return "", "", errors.New("no unique, unlocked local X11 desktop")
	}
	return s.physical[0], action.key, nil
}

func keypress(ctx context.Context, display, key string) error {
	cmd := exec.CommandContext(ctx, "/usr/bin/xdotool", "key", "--clearmodifiers", "--delay", "15", key)
	cmd.Env = append(os.Environ(), "DISPLAY="+display)
	return cmd.Run()
}

// Check resolves desktop destinations without sending any keys.
func Check(ctx context.Context) error {
	ctx, cancel := context.WithTimeout(ctx, 3*time.Second)
	defer cancel()
	if _, err := exec.LookPath("/usr/bin/xdotool"); err != nil {
		return err
	}
	s, err := discover(ctx, strconv.Itoa(os.Getuid()), login)
	if err != nil {
		return err
	}
	for _, button := range []string{"L4", "L5", "R4", "R5"} {
		display, _, err := s.route(button)
		if err != nil {
			return fmt.Errorf("%s: %w", button, err)
		}
		cmd := exec.CommandContext(ctx, "/usr/bin/xdotool", "get_num_desktops")
		cmd.Env = append(os.Environ(), "DISPLAY="+display)
		if err := cmd.Run(); err != nil {
			return fmt.Errorf("%s desktop unavailable: %w", button, err)
		}
	}
	return nil
}

// Deliver rechecks seat, ownership, and lock state for each new grip.
func Deliver(ctx context.Context, button string) error {
	return dispatch(ctx, button, strconv.Itoa(os.Getuid()), login, keypress)
}

func dispatch(ctx context.Context, button, uid string, inspect query, send func(context.Context, string, string) error) error {
	if _, ok := shortcuts[button]; !ok {
		return errors.New("unknown grip")
	}
	s, err := discover(ctx, uid, inspect)
	if err != nil {
		return err
	}
	display, key, err := s.route(button)
	if err != nil {
		return err
	}
	if err := ctx.Err(); err != nil {
		return err
	}
	return send(ctx, display, key)
}
