package link

import (
	"crypto/tls"
	"crypto/x509"
	"github.com/newdarwindev/stean-deck-platform/modules/desktop/deck-live/internal/testcert"
	"testing"
)

func TestLAN(t *testing.T) {
	for _, invalid := range []string{"", "0.0.0.0/0", "10.1.2.3/24", "172.0.0.0/8", "192.168.0.0/15", "192.0.2.0/24", "::/0", "::1/128"} {
		if _, err := LAN(invalid); err == nil {
			t.Error(invalid)
		}
	}
	for _, valid := range []string{"127.0.0.0/8", "192.168.1.0/24", "10.1.2.3/32", "172.16.0.0/12"} {
		if _, err := LAN(valid); err != nil {
			t.Error(valid)
		}
	}
	for _, invalid := range []string{"", ":8765", "localhost:80", "192.0.2.1:443", "0.0.0.0:80", "127.0.0.1:0", "[::1]:443"} {
		if _, err := Address(invalid); err == nil {
			t.Error(invalid)
		}
	}
	for _, valid := range []string{"127.0.0.1:8765", "10.0.1.5:8766"} {
		if _, err := Address(valid); err != nil {
			t.Error(valid)
		}
	}
	if _, err := TLS("", "", "", false); err == nil {
		t.Error("requires credentials")
	}
}

func TestPeerPin(t *testing.T) {
	cert, key := testcert.Identity(t, true)
	peer, _ := testcert.Identity(t, false)
	for _, invalid := range []string{"", key} {
		if _, err := TLS(cert, key, invalid, true); err == nil {
			t.Fatal("missing certificate accepted")
		}
	}
	cfg, err := TLS(cert, key, peer, true)
	if err != nil {
		t.Fatal(err)
	}
	if cfg.MinVersion != tls.VersionTLS13 || cfg.ClientAuth != tls.RequireAndVerifyClientCert {
		t.Fatal("mutual verification required")
	}
	if err := cfg.VerifyConnection(tls.ConnectionState{}); err == nil {
		t.Fatal("missing client identity")
	}
	if err := cfg.VerifyConnection(tls.ConnectionState{PeerCertificates: []*x509.Certificate{cfg.Certificates[0].Leaf}}); err == nil {
		t.Fatal("wrong peer accepted")
	}
}
