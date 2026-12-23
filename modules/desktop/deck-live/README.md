# Deck Live

**Bazzite hosts the dashboard. Strix connects to it.** Open
`http://<bazzite-ip>:8765/` on the trusted LAN. Switch between front and
back views, watch the digital controls light up, or open **WebSocket API**
to copy the address and inspect the latest frame.

The [physical observer](../deck-screen/deck-screen-toggle.py) reads only
the built-in Steam Deck gamepad. The [kernel button map](https://github.com/torvalds/linux/blob/master/drivers/hid/hid-steam.c)
defines the 24 digital inputs. Keyboard input, touch coordinates, analog
positions, motion data, device serials and raw reports stay out of the feed.
The monitor needs no cloud service, remote fonts or scripts.

| Button | Destination | Action | Delivery |
| --- | --- | --- | --- |
| L1 | Bazzite | Workspace left | Local GNOME workspace change on release |
| R1 | Bazzite | Workspace right | Local GNOME workspace change on release |
| R4 | Strix | Next workspace | Direct request to the local Xfce window manager |
| L4 | Strix | Screenshot | `Print` |
| R5 | Strix incoming RDP | Next workspace | Direct request to the incoming Xfce window manager |
| L5 | Strix incoming RDP | Screenshot | `Print` directly on the incoming desktop |

Quick Access + R1 still toggles the display. Quick Access + Steam still
toggles the Workstation. The local observer continues operating independently
when either endpoint is down.

## Read-only API

Anyone on the configured LAN can watch these buttons over plaintext HTTP
and WebSocket. Use a trusted network. Keep the ports off the internet.
The service binds one private IPv4 address and checks the peer address
against the configured subnet. There is no command, input, or replay endpoint.

| Request | Result |
| --- | --- |
| `GET /` | Dashboard with embedded animated SVG |
| `GET /api/v1/state` | Current snapshot as JSON |
| `GET /healthz` | `online` and `receiver` flags, HTTP 503 while the controller is absent |
| `ws://<bazzite-ip>:8765/ws` | JSON snapshot, changes and one-second heartbeats |
| `wss://<bazzite-ip>:8766/ws` | Same stream for the enrolled Strix IP and client certificate only |

A browser connects from the same origin. A non-browser subscriber can
connect without an Origin header. Sending application data closes the socket.
Frames are complete even after a page reload.

```json
{"v":1,"type":"change","seq":9,"at":1790000000000,"online":true,"receiver":true,"held":["L4"],"pressed":["L4"],"released":[]}
```

- `at` is Unix time in milliseconds. `seq` advances on transitions,
  baselines and controller loss. It resets on a server restart.
- `online` indicates fresh controller reports. `receiver` means the paired
  stream has a subscriber. It does not guarantee an available RDP desktop.
- `snapshot` establishes the current state on connect, observer restart or
  a missing sample. `change` alone carries rising and falling edges.
  `heartbeat` repeats state. `offline` clears held keys after 2.5 seconds
  without a sample, checked on the next one-second tick.
- Button names are `A B X Y UP RIGHT DOWN LEFT VIEW MENU STEAM QUICK L1 R1
  L2 R2 L3 R3 L_PAD R_PAD L4 L5 R4 R5`. The pad names mean physical clicks.
- A slow subscriber is disconnected instead of slowing the observer.
  The Strix listener retries with backoff and jitter, re-establishes a
  baseline and rejects stale, inconsistent or out-of-sequence frames.
  Only new presses of the four grips invoke the fixed table above.

## Build and test

From this directory with Go 1.26 installed, run the following commands.
Keep build outputs and identities outside the checkout.

```sh
go mod verify
go vet ./...
go test -race ./...
out=$(mktemp -d)
CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -ldflags="-s -w" -o "$out/" ./cmd/...
```

On Linux with `xvfb-run`, `xauth`, `xev`, `stdbuf`, `dbus-run-session`,
`xfwm4` and `xdotool`, the listener test checks workspace transitions,
wraparound and Print presses and releases on two isolated X displays.
The loopback preview below starts offline until connected to an
observer. It does not start a receiver.

```sh
preview=$(mktemp -d)
go run ./cmd/deck-live -socket "$preview/input.sock"
```

## Pair two hosts

1. Reserve a stable private IPv4 address for each computer and synchronize
   their clocks. The listener rejects frames outside a two-second window.
   Install the [Bazzite observer and desktop legends](../../monitoring/bazzite-native-controls/README.md).
   Its existing unprivileged process writes nonblocking Unix datagrams to
   `/run/stean-deck-live/input.sock`. Run the publisher under that same
   desktop account. No extra access to input devices is required.
2. Strix needs systemd-logind, X11, `xdotool` and a Print screenshot
   binding on each Xfce desktop. Each pair works independently. L4/R4
   need an unlocked local user session on seat0. L5/R5 need an unlocked
   incoming `xrdp-sesman` desktop belonging to the listener user. A locked,
   missing or ambiguous destination is skipped. R4 and R5 read the selected
   display's workspace count on each press, advance one workspace, wrap
   from the last to the first and verify the change. Neither requires a
   media key in the RDP keyboard map.
3. Transfer only the corresponding executable to each machine. Copy the
   matching unit template and `deploy/identity.sh` alongside it. On each
   endpoint set `BAZZITE` to the server IPv4 address, `STRIX` to the client
   IPv4 address and `LAN` to the private network in CIDR notation. Run as
   the intended desktop account. The identity script requires OpenSSL 3
   or newer and refuses to replace an existing identity.

```sh
# On Bazzite
sudo bash identity.sh bazzite "$BAZZITE"
bin=deck-live
unit=stean-deck-live.service

# On Strix
sudo bash identity.sh strix
bin=strix-listener
unit=stean-deck-listener.service
```

4. Exchange only `/etc/stean-deck-live/identity.crt` using a trusted
   channel. On each machine save the other machine's public certificate
   as `peer.crt`. Compare `openssl x509 -in peer.crt -noout -fingerprint
   -sha256` with the fingerprint printed at the other end. Leave
   `identity.key` on its original host. The templates use systemd
   credentials and check both certificates over TLS 1.3.

5. Install on both machines from the directory holding the files.
   Enable the Bazzite unit first. On Strix, `/opt/stean-deck-live/strix-listener
   -check` checks desktop access without sending keys or connecting.

```sh
sudo install -d -m 0755 /opt/stean-deck-live
sudo install -m 0755 "$bin" "/opt/stean-deck-live/$bin"
sudo install -m 0644 peer.crt /etc/stean-deck-live/peer.crt
sed -e "s/@USER@/$(id -un)/g" -e "s/@BAZZITE@/$BAZZITE/g" \
    -e "s/@STRIX@/$STRIX/g" -e "s|@LAN@|$LAN|g" "$unit" |
    sudo install -m 0644 /dev/stdin "/etc/systemd/system/$unit"
sudo systemd-analyze verify "/etc/systemd/system/$unit"
sudo systemctl daemon-reload
sudo systemctl enable --now "$unit"
```

6. On Bazzite, allow inbound TCP 8765 from the LAN and TCP 8766 from
   Strix only. On firewalld, set `ZONE` to the active LAN zone. Keep the
   destination restricted to the server address.

```sh
allow_deck_port() {
  rule="rule family=ipv4 source address=$1 destination address=$BAZZITE/32 port port=$2 protocol=tcp accept"
  sudo firewall-cmd --zone="$ZONE" --add-rich-rule="$rule"
  sudo firewall-cmd --permanent --zone="$ZONE" --add-rich-rule="$rule"
}
allow_deck_port "$LAN" 8765
allow_deck_port "$STRIX/32" 8766
curl --fail "http://$BAZZITE:8765/healthz"
```

Expect both flags to be true while the controller and Strix listener are
connected. The listener takes no action until a new press. For diagnostics,
add `-dry-run` to the listener's `ExecStart` line and restart it to print
validated grip names instead of pressing keys. Only one paired connection
is active at a time.

The two certificates last 730 days. Before expiry or after a server address
change, stop the units, securely back up the current identities outside Git,
create replacement identities and repeat the public certificate exchange.
Update unit addresses and the matching firewall rules if needed.

## Stop or roll back

Disable the listener first with `sudo systemctl disable --now stean-deck-listener.service`
on Strix. On Bazzite use `sudo systemctl disable --now stean-deck-live.service`
and remove the two matching rich rules from both runtime and permanent
configuration with `--remove-rich-rule`. The local Deck shortcuts continue
to work. To restore the previous desktop layout, restore the matching
observer, metrics sampler and shortcut legends together from their backup.
