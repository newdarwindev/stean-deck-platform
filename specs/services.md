# Workloads and state

## Persistent workstation

The [Strix runbook](strix.md) covers controlled recovery, media playback and published fixtures. The managed desktop reads verified upstream packages pinned in [ui-sources.json](../platform/ui-sources.json), including the GTK observation monitor and dashboard integrations. On Strix the retired periodic fixture reader stays disabled. New conversation traces come from user or explicitly requested test turns. Audit previously retained activity by timestamp and source.

Use `SDP_PROFILE=profiles/strix.json TARGET_HOST=strix make simulate-codex` for the four-turn test. Conversations receives the official Codex Stop hook. Diagnostics receives native OTLP. Tokscale records device token changes separately from Langfuse pricing. The isolated model rate is $0.01 per input and output token. A separate $100 flat per-turn fee is unavailable in the installed pricing interface. The application and statusline use the native cost without a surcharge.

## Runtime inventory

| Role | Workload | Persistent state | Verification interface |
|---|---|---|---|
| Left | Langfuse web and worker | PostgreSQL, ClickHouse/Keeper, Valkey and a SeaweedFS event bucket | Trusted HTTPS on 8443 and project-scoped v2 observations |
| Left | Homarr | Board database, administrator and encryption secret | Trusted HTTPS on 8444 and the `Stean-status` board |
| Left | Tokscale hub and Caddy gateway | Dedicated PostgreSQL with verified TLS, Drizzle migrations and owner gateway credential | Authenticated dashboard on 8445, anonymous challenge, migrated tables and a populated usage profile |
| Left | Private Traefik, application Caddy sidecars, cert-manager and ClickHouse operator | Lab CA, leaf certificates, role-specific secrets and operator resources | Kubernetes rollout and TLS checks |
| Both targets | Independent single-node K3s, CoreDNS, local-path storage, source OpenTelemetry collector | Separate control planes and persistent export queues | Distinct cluster UIDs, Ready nodes and fixture observations from both hosts |
| Right | Docker, rootless Podman and a Kubernetes sample | Separate runtime stores using a small offline BusyBox fixture | Inspect the running container in each runtime and the Kubernetes deployment |
| Right | Nested QEMU job dispatcher | SQLite job and reservation history, immutable base image, per-job writable disk | Check live slot identity, repository branch tip, job result and overlay cleanup |


The right guest runs two slots by default. A root-owned regular light-slot flag with permissions that exclude group and other writes enables slot 2. Each accepted job reserves one slot, starts a 192 MiB VM, attaches its own qcow2 overlay and unbridged TAP, and records the verdict before releasing the reservation. Jobs use a locally seeded Git repository with disposable checksum, failure and cancellation cases. The dispatcher and repository API listen on right-guest loopback. The workspace joins the live QEMU resource ID and API registration to the read-only SQLite ledger before displaying a job title.

### Private endpoints

| Client | Protocol | Destination | Contract |
|---|---|---|---|
| Left desktop | HTTPS | `localhost:8443` | Caddy terminates TLS and forwards to Langfuse web on pod loopback 3000. |
| Left desktop | HTTPS | `localhost:8444` | Caddy forwards to Homarr on pod loopback 7575. Board reads use the private installation. Administrator sign-in gates edits. |
| Left desktop or authorized peer | HTTPS | `left:8445` | Caddy challenges UI reads. Health and the application submission/auth endpoints have separate handlers. External OAuth requires external connectivity. |
| Fixture producer | OTLP/HTTP | `127.0.0.1:17445/v1/traces` on each target | A guest-local forward reaches its source collector. Collectors split conversations and diagnostics before queuing and export over TLS using separate project credentials. |
| Right source | HTTPS | `left:8443/api/public/otel/v1/traces` | Langfuse persists session, trace, root and child IDs. A guest-local read verifies the association. |
| Central receiver | OTLP/HTTP | `left:17444` | The application collector applies the same routing and filters with its own persistent queue. |


Collector ingress accepts spans starting at the installation's persisted telemetry cutoff. Native user and assistant messages and recognized conversation spans go to Conversations. The remaining scopes go to Diagnostics after removal of free-form content. Validated counters from the native diagnostics scope are retained. The acceptance gate submits fresh records through the central collector and the right source collector, then reads both projects through Langfuse. The source check stops the exporter endpoint, submits once, recreates the source pod with its existing queue, and reopens the endpoint before querying the records.

The two-minute sample generator is retired. Installation, refresh and the Strix acceptance gate never create a current turn or append invented tokens. Both gates reject an active or enabled sample timer. The historical records remain in Langfuse and Tokscale. The live monitor, graphs and `.langfuse` reports omit only the reserved `session-left` and `session-right` records in Conversations / `codex-cli-direct`. CLI tool names are unrestricted. The explicit simulation still runs Codex with the isolated mock, and the original archived fixture remains available for historical comparisons.

Each target guest submits its own recorded local Codex usage to the private Tokscale hub. The pinned CLI keeps a stable device ID on each guest, and systemd supplies its own submission credential. The native profile displays the two devices and their persisted daily usage. The left desktop reads the device list through a credential restricted to its profile’s device endpoint. Both guests can run the CLI offline against their own read-only Codex fixture history. A dedicated local submission catalog assigns illustrative rates to the fixture model.

## Media and provisioning

The controller checks the chart and operator file hashes before rendering. Bazzite verifies installation media and stages Linux/amd64 images. Networked package factories prepare the base disks and additional Debian packages. The four long-lived guests use their private switch and restricted management NICs. K3s imports local archives and workloads use pull policy `Never`.

The Tokscale build locks the source archive, tree, privacy patch, Bun base and dependency lockfile. The application runs as UID/GID 10001. Its startup applies Drizzle migrations under the database advisory lock. Its database, migration and lock clients use the lab CA and verify the database hostname. Each application and queue keeps its own volume or claim. Runtime passwords, project credentials, the CA private key and disk contents stay in installation state.

## Guest storage and logs

The left guest activates an ext4 claims volume on a 112 GiB LVM thin pool before K3s starts. The pool uses a sparse backing file inside the guest. On an existing installation, the first boot copies and compares the offline claim directories before mounting the volume over their original location. The original directories remain underneath the mount. The storage watcher samples the smallest free reading from the claims filesystem, the pool, and the backing filesystem.

The SMART timer samples guest-visible disks every minute and retains 24 hours of projected readings. Virtual disks that expose no SMART data appear as unavailable. The health timer publishes `/run/stean-health/report.json` with mode 0640 for the operator group. Each claim includes the requested capacity and its measured allocation when the guest-local path can be read. Shared free capacity appears once in the storage sample.

The right guest archives CRI pod logs and the embedded containerd log on their source filesystems. Root-only hard-link anchors follow rotation through the final writes to a renamed inode. Each source retains up to five 2 MiB segments per stream and 96 MiB across its archive. Production collectors open only guest-local log paths.

## Reference production behaviors

| Area | Reference target for subsequent qualification | Representative test |
|---|---|---|
| Projects and routing | Separate direct conversation and diagnostic projects with independent credentials. Route native user/assistant message scopes, conversation scopes and filtered diagnostics to their respective exporters. | Inject one of each, include a synthetic private attribute on diagnostics, interrupt export and verify isolation, redaction and queue replay. |
| Runner lifecycle | Three declared slot interfaces, separate TAP/MAC and restricted local proxies. A ledger records reservation, job/run IDs, overlay, conclusion and release. Full-size reference slots used 4 vCPU/6 GiB and 2 vCPU/2 GiB. | Start a synthetic job, match its exact slot, then exercise success, cancellation, ambiguous job identity and outage. |
| Storage latch | Sample filesystem and thin-pool free space every 5 s. Use the lower reading, warn at 90 GiB, urgent at 85 GiB, and rearm after 300 s continuously above the threshold. | Use a separate test volume. Cross both thresholds, pause at equality and verify the persistent latch after restart. |
| Archive and health | Retain bounded log generations through rotation and truncation using local hard-link anchors. Publish filtered cluster JSON atomically, mode 0640, beginning 1 minute after boot and 2 minutes after each completion. | Rotate, truncate and restart. Verify retained bytes, advancing generations, timestamp and read-only health fields. |
| SMART and health views | Sample SMART each minute, mark stale at 3 minutes, flag 70 °C and critical health, retain 24 h and enforce 1 h notification cooldown. Separate claim request, measured usage and shared free capacity. | Supply controlled records for hot, missing and stale devices and exercise alert recovery. |
| Hub and optional panels | Distinct project links, historical Homarr embedded overview, locally seeded repository/runner inventory and a multi-device usage panel. | Verify real persisted records and application-level reads, then test access from an unauthorized peer. |

## Mock inference for end-to-end Codex tests

Each Kali guest runs `stean-mock-llm.service` on `127.0.0.1:17601`. It provides `GET /healthz`, `GET /v1/models`, and `POST /v1/responses`. The Responses endpoint supports JSON and the event stream consumed by the pinned Codex CLI. The [fixture corpus](../modules/telemetry/mock_fixtures.jsonl) contains 96 prerecorded exhibit cards and emoji-rich replies. Each scenario first returns a call to Codex's read-only command tool. The command prints the selected card, and the mock returns its final reply only after Codex sends back the matching call ID and exact card text. Each model response carries 12 input and four output tokens. The service logs the scenario, phase and call ID for each accepted request.

Run `TARGET_HOST=bazzite make target` to install the corpus if the target has an older fixture service. From the controller checkout, run all four turns against the installed Bazzite guests.

```bash
TARGET_HOST=bazzite make simulate-codex
```

The command runs two turns per guest in one Codex session and waits for their observations in the left guest's Langfuse API. The JSON report includes both successful mock HTTP requests, the exact tool arguments and output, the final reply, and the trace and observation IDs for the turn, tool and two model generations.

From the Bazzite checkout, pass any two fixture IDs to the guest runner.

```bash
platform/guest.py left sudo -Hu operator /usr/local/bin/stean-mock-turn pinball-arcade penguin-library
platform/guest.py right sudo -Hu operator /usr/local/bin/stean-mock-turn starlight-pier bubble-greenhouse
```

The persistent Strix operator launcher opts interactive Codex, resume and Agents turns into the same pinned Stop hook and private collector. Enrollment checks the project URL and file ownership before use. The CLI reads credentials from its existing private file. Direct CLI instrumentation stays off globally. Set `TRACE_TO_LANGFUSE=false` for a session without upload. Resuming a thread with tracing on lets the official uploader deliver completed, unacknowledged turns from that thread. Start a separate thread if earlier turns must remain offline. The hook fails open during an outage. A pending cost remains visible until the corresponding generations are acknowledged, indexed and priced. The local simulator treats upload errors as failures.

Use `SDP_PROFILE=profiles/strix.json TARGET_HOST=strix make verify-cost` after configuring the isolated Conversations project with the GPT-5.5 input and output rate of $0.01 per token. This check uses real interactive terminals in separate temporary tmux servers. It requires two receipts, three priced generations, the correct host and tool result, and both expected footer states. It does not change prices.

The release gate resumes each Codex session for its second turn. The pinned Langfuse Codex plugin uploads the transcript through its Stop hook to the self-hosted Conversations project. Codex's native OpenTelemetry exporter goes through the guest collector to Diagnostics. The gate checks the linked Codex Turn, tool and LLM observations, the redacted diagnostics linked to the CLI thread, and the model-token increase for each device in Tokscale's PostgreSQL database. [Official Langfuse Codex plugin](https://github.com/langfuse/codex-observability-plugin)
