package listener

import (
	"context"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
	"testing"
	"time"
)

// Each role has a private window manager and no other desktop to route through.
func TestVirtualX11(t *testing.T) {
	for _, tool := range []string{"xvfb-run", "xauth", "xev", "stdbuf", "/usr/bin/xdotool", "xfwm4", "dbus-run-session"} {
		if _, err := exec.LookPath(tool); err != nil {
			t.Skip("missing " + tool)
		}
	}
	target := os.Getenv("DECK_TEST_XVFB_TARGET")
	if target == "" {
		exe, err := os.Executable()
		if err != nil {
			t.Fatal(err)
		}
		for _, role := range []string{"local", "incoming"} {
			t.Run(role, func(t *testing.T) {
				ctx, cancel := context.WithTimeout(t.Context(), 12*time.Second)
				defer cancel()
				cmd := exec.CommandContext(ctx, "xvfb-run", "-a", "-s", "-screen 0 800x600x24 -nolisten tcp", "dbus-run-session", "--", exe, "-test.run=^TestVirtualX11$", "-test.v")
				home := t.TempDir()
				if err := os.Chmod(home, 0700); err != nil {
					t.Fatal(err)
				}
				cmd.Env = []string{
					"PATH=" + os.Getenv("PATH"), "DECK_TEST_XVFB_TARGET=" + role,
					"HOME=" + home, "XDG_RUNTIME_DIR=" + home, "GDK_BACKEND=x11",
					"NO_AT_BRIDGE=1", "GIO_USE_VFS=local",
				}
				output, err := cmd.CombinedOutput()
				if err != nil {
					t.Fatalf("%v: %s", err, output)
				}
				t.Log(string(output))
			})
		}
		return
	}
	display := os.Getenv("DISPLAY")
	authority := os.Getenv("XAUTHORITY")
	if !localDisplay.MatchString(display) || !strings.HasPrefix(filepath.Base(filepath.Dir(authority)), "xvfb-run.") {
		t.Fatal("expected a fresh xvfb-run session")
	}
	ctx, cancel := context.WithTimeout(t.Context(), 6*time.Second)
	defer cancel()
	wm := exec.CommandContext(ctx, "xfwm4", "--compositor=off", "--sm-client-disable")
	wm.Stderr = os.Stderr
	if err := wm.Start(); err != nil {
		t.Fatal(err)
	}
	defer func() { wm.Process.Kill(); wm.Wait() }()
	run := xdotool(display)
	waitFor(t, func() bool {
		_, _, err := workspace(ctx, run)
		return err == nil
	})
	if _, err := run(ctx, "set_num_desktops", "3"); err != nil {
		t.Fatal(err)
	}
	waitFor(t, func() bool {
		current, count, err := workspace(ctx, run)
		return err == nil && current == 0 && count == 3
	})
	output := filepath.Join(t.TempDir(), "window.log")
	f, err := os.Create(output)
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	window := exec.CommandContext(ctx, "stdbuf", "-oL", "xev", "-name", "DeckLiveFixture", "-event", "keyboard")
	window.Stdout = f
	if err := window.Start(); err != nil {
		t.Fatal(err)
	}
	defer func() { window.Process.Kill(); window.Wait() }()
	if err := exec.CommandContext(ctx, "/usr/bin/xdotool", "search", "--sync", "--onlyvisible", "--name", "^DeckLiveFixture$", "windowfocus").Run(); err != nil {
		t.Fatal(err)
	}

	printButton, moveButton := "L4", "R4"
	expected := []string{"0x0 Print"}
	fixture := strings.Replace(localSession, "Display=:1\n", "Display="+display+"\n", 1)
	if target == "incoming" {
		printButton, moveButton = "L5", "R5"
		fixture = strings.Replace(remoteSession, "Display=:12\n", "Display="+display+"\n", 1)
	}
	for i, button := range []string{printButton, moveButton, moveButton, moveButton} {
		// Never send events outside this test's own display.
		err := dispatch(ctx, button, "1000", fakeLogin(fixture), func(ctx context.Context, d, action string) error {
			if d != display {
				t.Fatal("wrong destination")
			}
			return perform(ctx, action, run)
		})
		if err != nil {
			t.Fatal(err)
		}
		current, count, err := workspace(ctx, run)
		if err != nil || count != 3 || current != i%3 {
			t.Fatalf("%s: desktop %d of %d, error %v", button, current, count, err)
		}
		t.Logf("%s on %s: desktop %d/%d", button, target, current+1, count)
	}
	var data []byte
	waitFor(t, func() bool {
		data, _ = os.ReadFile(output)
		return strings.Count(string(data), "KeyRelease event") >= len(expected)
	})
	re := regexp.MustCompile(`KeyPress event[^\n]*\n\s*[^,\n]*, [^\n]*\n\s*[^\n]*state (0x[0-9a-f]+), keycode \d+ \(keysym \w+, (\w+)\)`)
	var pressed []string
	for _, m := range re.FindAllStringSubmatch(string(data), -1) {
		pressed = append(pressed, m[1]+" "+m[2])
	}
	if !slices.Equal(pressed, expected) {
		t.Fatalf("got %q, expected %q\n%s", pressed, expected, data)
	}
	t.Logf("%s key-downs %v with matching releases", target, pressed)
}
