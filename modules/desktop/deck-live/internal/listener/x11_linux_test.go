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

// Run each destination in a fresh Xvfb with a dedicated test window. The
// other target is deliberately unreachable, so a misroute fails the test.
func TestVirtualX11(t *testing.T) {
	for _, tool := range []string{"xvfb-run", "xauth", "xev", "stdbuf", "/usr/bin/xdotool"} {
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
				cmd := exec.CommandContext(ctx, "xvfb-run", "-a", "-s", "-screen 0 800x600x24 -nolisten tcp", exe, "-test.run=^TestVirtualX11$", "-test.v")
				cmd.Env = append(os.Environ(), "DECK_TEST_XVFB_TARGET="+role)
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

	buttons := []string{"R4", "L4", "R5"}
	expected := []string{"0x0 XF86AudioNext", "0x0 Print", "0x0 Control_L", "0x4 XF86AudioNext"}
	fixture := strings.NewReplacer("Display=:1\n", "Display="+display+"\n", "Display=:12\n", "Display=:60000\n").Replace(both)
	if target == "incoming" {
		buttons = []string{"L5"}
		expected = []string{"0x0 Print"}
		fixture = strings.NewReplacer("Display=:1\n", "Display=:60000\n", "Display=:12\n", "Display="+display+"\n").Replace(both)
	}
	for _, button := range buttons {
		// Never send events outside this test's own display.
		err := dispatch(ctx, button, "1000", fakeLogin(fixture), func(ctx context.Context, d, key string) error {
			if d != display {
				t.Fatal("wrong destination")
			}
			return keypress(ctx, d, key)
		})
		if err != nil {
			t.Fatal(err)
		}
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
