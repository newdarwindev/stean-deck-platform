// Package web embeds the entire LAN dashboard, including its inline SVG.
package web

import (
	"bytes"
	_ "embed"
)

//go:embed index.html
var page []byte

//go:embed deck.svg
var deck []byte

//go:embed style.css
var css []byte

//go:embed favicon.svg
var icon []byte

//go:embed app.js
var js []byte

var index = bytes.Replace(page, []byte("<!-- deck.svg -->"), deck, 1)

func Asset(path string) (contentType string, data []byte) {
	switch path {
	case "/":
		return "text/html; charset=utf-8", index
	case "/style.css":
		return "text/css; charset=utf-8", css
	case "/favicon.svg":
		return "image/svg+xml", icon
	case "/app.js":
		return "text/javascript; charset=utf-8", js
	}
	return "", nil
}
