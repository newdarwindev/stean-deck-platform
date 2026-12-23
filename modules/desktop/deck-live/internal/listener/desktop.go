// Package listener turns fresh, authenticated grip edges into four fixed shortcuts.
package listener

import (
	"context"
	"errors"
	"fmt"
	"log"
	"os"
	"os/exec"
	"regexp"
	"strconv"
	"strings"
	"time"
)

type shortcut struct {
	action string
	onRDP  bool
}

// Resolve only the intended desktop. The other seat may be at the greeter.
var shortcuts = map[string]shortcut{
	"L4": {action: "screenshot"},
	"L5": {action: "screenshot", onRDP: true},
	"R4": {action: "next-workspace"},
	"R5": {action: "next-workspace", onRDP: true},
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

func (s screens) route(button string) (display, action string, err error) {
	binding, ok := shortcuts[button]
	if !ok {
		return "", "", errors.New("unknown grip")
	}
	candidates, name := s.physical, "local"
	if binding.onRDP {
		candidates, name = s.incoming, "incoming"
	}
	if len(candidates) != 1 || candidates[0] == "" {
		return "", "", fmt.Errorf("no unique, unlocked %s X11 desktop", name)
	}
	return candidates[0], binding.action, nil
}

func xdotool(display string) query {
	return func(ctx context.Context, args ...string) ([]byte, error) {
		cmd := exec.CommandContext(ctx, "/usr/bin/xdotool", args...)
		cmd.Env = append(os.Environ(), "DISPLAY="+display)
		return cmd.Output()
	}
}

func workspace(ctx context.Context, run query) (int, int, error) {
	data, err := run(ctx, "get_desktop", "get_num_desktops")
	if err != nil {
		return 0, 0, fmt.Errorf("read workspaces: %w", err)
	}
	fields := strings.Fields(string(data))
	if len(fields) != 2 {
		return 0, 0, errors.New("missing workspace information")
	}
	current, errCurrent := strconv.Atoi(fields[0])
	count, errCount := strconv.Atoi(fields[1])
	if errCurrent != nil || errCount != nil || current < 0 || current >= count {
		return 0, 0, errors.New("invalid workspace information")
	}
	return current, count, nil
}

func perform(ctx context.Context, action string, run query) error {
	switch action {
	case "screenshot":
		_, err := run(ctx, "key", "--clearmodifiers", "--delay", "15", "Print")
		return err
	case "next-workspace":
		// An XRDP keyboard may lack Next Track. Ask the selected window
		// manager directly, even if a fullscreen app has grabbed the keys.
		current, count, err := workspace(ctx, run)
		if err != nil || count == 1 {
			return err
		}
		target := strconv.Itoa((current + 1) % count)
		if _, err := run(ctx, "set_desktop", target); err != nil {
			return fmt.Errorf("switch workspace: %w", err)
		}
		// The window manager handles the request asynchronously. Only
		// retry the read, never the change.
		for range 10 {
			data, err := run(ctx, "get_desktop")
			if err != nil {
				return fmt.Errorf("verify workspace: %w", err)
			}
			if strings.TrimSpace(string(data)) == target {
				return nil
			}
			select {
			case <-ctx.Done():
				return ctx.Err()
			case <-time.After(20 * time.Millisecond):
			}
		}
		return errors.New("workspace change not confirmed")
	default:
		return errors.New("unknown desktop action")
	}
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
	var failures []error
	for _, pair := range [][2]string{{"L4", "R4"}, {"L5", "R5"}} {
		display, _, err := s.route(pair[1])
		if err == nil {
			_, _, err = workspace(ctx, xdotool(display))
		}
		if err != nil {
			failures = append(failures, fmt.Errorf("%s/%s: %w", pair[0], pair[1], err))
		}
	}
	return errors.Join(failures...)
}

// Deliver rechecks seat, ownership, and lock state for each new grip.
func Deliver(ctx context.Context, button string) error {
	return dispatch(ctx, button, strconv.Itoa(os.Getuid()), login, func(ctx context.Context, display, action string) error {
		if err := perform(ctx, action, xdotool(display)); err != nil {
			return err
		}
		log.Printf("%s: %s dispatched on %s", button, action, display)
		return nil
	})
}

func dispatch(ctx context.Context, button, uid string, inspect query, send func(context.Context, string, string) error) error {
	if _, ok := shortcuts[button]; !ok {
		return errors.New("unknown grip")
	}
	s, err := discover(ctx, uid, inspect)
	if err != nil {
		return err
	}
	display, action, err := s.route(button)
	if err != nil {
		return err
	}
	if err := ctx.Err(); err != nil {
		return err
	}
	return send(ctx, display, action)
}
