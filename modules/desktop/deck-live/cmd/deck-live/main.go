// Command deck-live runs the Bazzite LAN monitor and optional paired WSS feed.
package main

import (
	"context"
	"crypto/tls"
	"flag"
	"fmt"
	"log"
	"net"
	"net/http"
	"net/netip"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/newdarwindev/stean-deck-platform/modules/desktop/deck-live/internal/link"
	"github.com/newdarwindev/stean-deck-platform/modules/desktop/deck-live/internal/relay"
)

type options struct {
	bind, lan, socket, receiver, cert, key, peer string
	securePort                                   int
}

func main() {
	var o options
	flag.StringVar(&o.bind, "bind", "127.0.0.1:8765", "HTTP / WebSocket IPv4 address:port")
	flag.StringVar(&o.lan, "lan", "127.0.0.0/8", "allowed LAN subnet")
	flag.StringVar(&o.socket, "socket", "/run/stean-deck-live/input.sock", "observer's private Unix datagram socket")
	flag.StringVar(&o.receiver, "receiver", "", "enable the paired WSS stream for this Strix IP")
	flag.IntVar(&o.securePort, "secure-port", 8766, "paired WSS port")
	flag.StringVar(&o.cert, "cert", "", "server certificate")
	flag.StringVar(&o.key, "key", "", "server private key")
	flag.StringVar(&o.peer, "peer", "", "enrolled client certificate")
	flag.Parse()
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()
	if err := run(ctx, o); err != nil {
		log.Fatal(err)
	}
}

func run(ctx context.Context, o options) error {
	addr, err := link.Address(o.bind)
	if err != nil {
		return err
	}
	lan, err := link.LAN(o.lan)
	if err != nil {
		return err
	}
	if !lan.Contains(addr.Addr()) {
		return fmt.Errorf("bind address must belong to the configured LAN")
	}
	public, err := net.Listen("tcp4", addr.String())
	if err != nil {
		return err
	}
	defer public.Close()
	hub := relay.New()
	ctx, cancel := context.WithCancel(ctx)
	defer cancel()
	failure := make(chan error, 3)
	start := func(listener net.Listener, allowed netip.Prefix, authenticated bool) {
		srv := &http.Server{
			Handler:           hub.Handler(allowed, authenticated),
			ReadHeaderTimeout: 4 * time.Second, ReadTimeout: 5 * time.Second,
			WriteTimeout: 5 * time.Second, IdleTimeout: 30 * time.Second, MaxHeaderBytes: 8192,
			BaseContext: func(net.Listener) context.Context { return ctx },
		}
		go func() { failure <- srv.Serve(listener) }()
		go func() { <-ctx.Done(); _ = srv.Close() }()
	}
	if o.receiver != "" {
		peer, err := netip.ParseAddr(o.receiver)
		if err != nil || !lan.Contains(peer) || o.securePort < 1 || o.securePort > 65535 {
			return fmt.Errorf("expected a receiver in the configured LAN and a valid secure port")
		}
		cfg, err := link.TLS(o.cert, o.key, o.peer, true)
		if err != nil {
			return err
		}
		private, err := net.Listen("tcp4", netip.AddrPortFrom(addr.Addr(), uint16(o.securePort)).String())
		if err != nil {
			return err
		}
		defer private.Close()
		start(tls.NewListener(private, cfg), netip.PrefixFrom(peer, 32), true)
		log.Print("Paired receiver feed enabled")
	}
	socket, err := relay.Socket(o.socket)
	if err != nil {
		return err
	}
	defer os.Remove(o.socket)
	defer socket.Close()
	go func() { failure <- hub.Listen(socket) }()
	go hub.Pulses(ctx)
	start(public, lan, false)
	log.Printf("Deck Live on http://%s", addr)
	select {
	case <-ctx.Done():
		return nil
	case err := <-failure:
		if ctx.Err() != nil {
			return nil
		}
		return err
	}
}
