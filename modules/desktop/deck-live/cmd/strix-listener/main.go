// Command strix-listener subscribes to Bazzite's paired WSS stream.
package main

import (
	"context"
	"flag"
	"log"
	"os"
	"os/signal"
	"syscall"

	"github.com/newdarwindev/stean-deck-platform/modules/desktop/deck-live/internal/link"
	"github.com/newdarwindev/stean-deck-platform/modules/desktop/deck-live/internal/listener"
)

func main() {
	server := flag.String("server", "", "paired Bazzite IPv4 address:port")
	cert := flag.String("cert", "", "client certificate")
	key := flag.String("key", "", "client private key")
	peer := flag.String("peer", "", "enrolled server certificate")
	dry := flag.Bool("dry-run", false, "report new grips without sending keys")
	check := flag.Bool("check", false, "check both X11 destinations without sending keys or connecting")
	flag.Parse()
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()
	if *check {
		if err := listener.Check(ctx); err != nil {
			log.Fatal(err)
		}
		log.Print("Local and incoming RDP desktops reachable")
		return
	}
	cfg, err := link.TLS(*cert, *key, *peer, false)
	if err != nil {
		log.Fatal(err)
	}
	deliver := listener.Deliver
	if *dry {
		deliver = listener.DryRun
	}
	client, err := listener.New(*server, cfg, deliver)
	if err != nil {
		log.Fatal(err)
	}
	client.Run(ctx)
}
