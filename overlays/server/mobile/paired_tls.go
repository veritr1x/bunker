package mobile

import (
	"crypto/ed25519"
	"crypto/rand"
	"crypto/tls"
	"crypto/x509"
	"encoding/hex"
	"errors"
	"fmt"
	"math/big"
	"net"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"time"
)

func certificate(seed []byte) (tls.Certificate, string, error) {
	key := ed25519.NewKeyFromSeed(seed)
	template := &x509.Certificate{SerialNumber: big.NewInt(1), DNSNames: []string{"bunker.local"},
		NotBefore: time.Date(2024, 1, 1, 0, 0, 0, 0, time.UTC), NotAfter: time.Date(2124, 1, 1, 0, 0, 0, 0, time.UTC),
		KeyUsage: x509.KeyUsageDigitalSignature}
	pub := key.Public().(ed25519.PublicKey)
	der, err := x509.CreateCertificate(rand.Reader, template, template, pub, key)
	return tls.Certificate{Certificate: [][]byte{der}, PrivateKey: key}, hex.EncodeToString(pub), err
}

func hostTLS(root string) (*tls.Config, string, error) {
	seed, err := loadSecret(filepath.Join(root, "multiplayer.key"))
	if err != nil {
		return nil, "", err
	}
	cert, pin, err := certificate(seed)
	// The TLS handshake proves ownership. Pod Programs associates the public key
	// with an account only after a successful password check.
	return &tls.Config{Certificates: []tls.Certificate{cert}, MinVersion: tls.VersionTLS13, ClientAuth: tls.RequireAnyClientCert}, pin, err
}

type pairedClient struct {
	pin    string
	config atomic.Pointer[tls.Config]
}

func pairedHost(input string) (string, *pairedClient, error) {
	host, pin, ok := strings.Cut(input, "~")
	if !ok {
		return host, nil, nil
	}
	pub, err := hex.DecodeString(pin)
	if host == "" || err != nil || len(pub) != ed25519.PublicKeySize {
		return "", nil, errors.New("expected host~ followed by the Bunker server public key")
	}
	client := &pairedClient{pin: strings.ToLower(pin)}
	// One ephemeral key for pre-Sync health checks. Never share an installation
	// credential across different servers.
	if err = client.configure(nil); err != nil {
		return "", nil, err
	}
	return host, client, nil
}

func (c *pairedClient) configure(seed []byte) error {
	if seed == nil {
		seed = make([]byte, ed25519.SeedSize)
		if _, err := rand.Read(seed); err != nil {
			return err
		}
	}
	cert, _, err := certificate(seed)
	if err != nil {
		return err
	}
	expected := c.pin
	// Self-signed peers use the exact public key obtained from the host owner.
	// VerifyConnection replaces public CA verification on every handshake.
	c.config.Store(&tls.Config{MinVersion: tls.VersionTLS13, Certificates: []tls.Certificate{cert},
		InsecureSkipVerify: true, VerifyConnection: func(cs tls.ConnectionState) error {
			if len(cs.PeerCertificates) == 1 {
				if key, ok := cs.PeerCertificates[0].PublicKey.(ed25519.PublicKey); ok && hex.EncodeToString(key) == expected {
					return nil
				}
			}
			return errors.New("Bunker server public key does not match")
		}})
	return nil
}
func (c *pairedClient) identify(tools string) error {
	if err := os.MkdirAll(tools, 0700); err != nil {
		return err
	}
	seed, err := loadSecret(filepath.Join(tools, "paired-"+c.pin+".key"))
	if err != nil {
		return err
	}
	return c.configure(seed)
}
func (c *pairedClient) dial(to string) (net.Conn, error) {
	cfg := c.config.Load().Clone()
	if _, port, _ := net.SplitHostPort(to); port == fmt.Sprint(8003+offset()) {
		cfg.NextProtos = []string{"h2"}
	}
	return tls.DialWithDialer(&net.Dialer{Timeout: 5 * time.Second}, "tcp", to, cfg)
}
