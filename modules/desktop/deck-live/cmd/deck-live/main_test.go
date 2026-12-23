package main

import (
	"context"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/newdarwindev/stean-deck-platform/modules/desktop/deck-live/internal/testcert"
)

func local(t *testing.T) *net.TCPAddr {
	t.Helper()
	l, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer l.Close()
	return l.Addr().(*net.TCPAddr)
}

func TestRejectBadStartup(t *testing.T) {
	good := local(t).String()
	for _, o := range []options{
		{}, {bind: good, lan: "0.0.0.0/0"}, {bind: good, lan: "10.0.0.0/8"},
		{bind: good, lan: "127.0.0.0/8", receiver: "10.1.1.1", securePort: 8766},
		{bind: good, lan: "127.0.0.0/8", receiver: "127.0.0.1", securePort: 8766},
	} {
		if err := run(t.Context(), o); err == nil {
			t.Fatal(o)
		}
	}
}

func TestPairedServiceLifecycle(t *testing.T) {
	ctx, cancel := context.WithTimeout(t.Context(), 4*time.Second)
	defer cancel()
	dir, err := os.MkdirTemp("/tmp", "deck")
	if err != nil {
		t.Fatal(err)
	}
	defer os.RemoveAll(dir)
	cert, key := testcert.Identity(t, true)
	peer, _ := testcert.Identity(t, false)
	o := options{
		bind: local(t).String(), lan: "127.0.0.0/8", socket: filepath.Join(dir, "input.sock"),
		receiver: "127.0.0.1", securePort: local(t).Port, cert: cert, key: key, peer: peer,
	}
	stop := make(chan error, 1)
	go func() { stop <- run(ctx, o) }()
	for {
		select {
		case err := <-stop:
			t.Fatalf("exited before ready: %v", err)
		case <-time.After(10 * time.Millisecond):
		}
		if _, err := os.Stat(o.socket); err != nil {
			continue
		}
		request, _ := http.NewRequestWithContext(ctx, "GET", "http://"+o.bind+"/healthz", nil)
		response, err := http.DefaultClient.Do(request)
		if err != nil {
			t.Fatal(err)
		}
		response.Body.Close()
		if response.StatusCode != 503 {
			t.Fatal(response.Status)
		}
		break
	}
	cancel()
	if err := <-stop; err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(o.socket); !os.IsNotExist(err) {
		t.Fatal("input socket left behind")
	}
}
