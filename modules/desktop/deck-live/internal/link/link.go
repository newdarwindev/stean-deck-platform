// Package link restricts the private action feed to a pair of enrolled LAN hosts.
package link

import (
	"crypto/tls"
	"crypto/x509"
	"encoding/pem"
	"errors"
	"fmt"
	"net/netip"
	"os"
)

// LAN accepts a single IPv4 network within private or loopback space.
func LAN(cidr string) (netip.Prefix, error) {
	p, err := netip.ParsePrefix(cidr)
	if err == nil && p == p.Masked() {
		for _, allowed := range []string{"10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8"} {
			root := netip.MustParsePrefix(allowed)
			if p.Bits() >= root.Bits() && root.Contains(p.Addr()) {
				return p, nil
			}
		}
	}
	return netip.Prefix{}, errors.New("expected a private IPv4 network in CIDR notation")
}

func Address(value string) (netip.AddrPort, error) {
	addr, err := netip.ParseAddrPort(value)
	if err != nil || !addr.Addr().Is4() || addr.Port() == 0 || !(addr.Addr().IsLoopback() || addr.Addr().IsPrivate()) {
		return netip.AddrPort{}, errors.New("expected a private IPv4 address and port")
	}
	return addr, nil
}

// TLS uses standard chain, hostname and usage verification plus an exact
// peer certificate match. Each machine retains its own private key.
func TLS(certFile, keyFile, peerFile string, server bool) (*tls.Config, error) {
	pair, err := tls.LoadX509KeyPair(certFile, keyFile)
	if err != nil {
		return nil, fmt.Errorf("local certificate: %w", err)
	}
	data, err := os.ReadFile(peerFile)
	if err != nil {
		return nil, err
	}
	block, _ := pem.Decode(data)
	if block == nil || block.Type != "CERTIFICATE" {
		return nil, errors.New("missing peer certificate")
	}
	peer, err := x509.ParseCertificate(block.Bytes)
	if err != nil {
		return nil, err
	}
	trust := x509.NewCertPool()
	trust.AddCert(peer)
	cfg := &tls.Config{
		MinVersion:   tls.VersionTLS13,
		Certificates: []tls.Certificate{pair},
		NextProtos:   []string{"http/1.1"},
		VerifyConnection: func(cs tls.ConnectionState) error {
			if len(cs.PeerCertificates) == 0 || !cs.PeerCertificates[0].Equal(peer) {
				return errors.New("unexpected peer certificate")
			}
			return nil
		},
	}
	if server {
		cfg.ClientAuth = tls.RequireAndVerifyClientCert
		cfg.ClientCAs = trust
	} else {
		cfg.RootCAs = trust
	}
	return cfg, nil
}
