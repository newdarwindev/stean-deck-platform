# Workloads and state

## Runtime inventory

| Role | Workload | Persistent state | Verification interface |
|---|---|---|---|
| Left | Langfuse web and worker | PostgreSQL, ClickHouse/Keeper, Valkey and a SeaweedFS event bucket | Trusted HTTPS on 8443 and project-scoped v2 observations |
| Left | Homarr | Board database, administrator and encryption secret | Trusted HTTPS on 8444 and the `Stean-status` board |
| Left | Tokscale hub and Caddy gateway | Dedicated PostgreSQL with verified TLS, Drizzle migrations and owner gateway credential | Authenticated dashboard on 8445, anonymous challenge, migrated tables and a populated usage profile |
| Left | Private Traefik, application Caddy sidecars, cert-manager and ClickHouse operator | Lab CA, leaf certificates, role-specific secrets and operator resources | Kubernetes rollout and TLS checks |
| Both targets | Independent single-node K3s, CoreDNS, local-path storage, source OpenTelemetry collector | Separate control planes and persistent export queues | Distinct cluster UIDs, Ready nodes and fixture observations from both hosts |
| Right | Docker, rootless Podman and a Kubernetes sample | Separate runtime stores using a small offline BusyBox fixture | Inspect the running container in each runtime and the Kubernetes deployment |
| Right | Nested QEMU slots 0 and 2 | Reusable kernel/initramfs plus systemd journal | Observe each current VM invocation execute the known-answer checksum job |

### Private endpoints

| Client | Protocol | Destination | Contract |
|---|---|---|---|
| Left desktop | HTTPS | `localhost:8443` | Caddy terminates TLS and forwards to Langfuse web on pod loopback 3000. |
| Left desktop | HTTPS | `localhost:8444` | Caddy forwards to Homarr on pod loopback 7575. Board reads use the private installation. Administrator sign-in gates edits. |
| Left desktop or authorized peer | HTTPS | `left:8445` | Caddy challenges UI reads. Health and the application submission/auth endpoints have separate handlers. External OAuth requires external connectivity. |
| Fixture producer | OTLP/HTTP | `127.0.0.1:17445/v1/traces` on each target | A guest-local forward reaches its source collector. The exporter uses the lab CA, scoped project credentials, file-backed queue and retries. |
| Right source | HTTPS | `left:8443/api/public/otel/v1/traces` | Langfuse persists session, trace, root and child IDs. A guest-local read verifies the association. |
| Central receiver | OTLP/HTTP | `left:17444` | Application-namespace collector with a separate persistent queue. |

Both target guests submit synthetic Codex token counts to the Tokscale hub on left. The submit timer receives a generated credential from systemd. A dedicated local price catalog assigns illustrative rates to the fixture model. The acceptance test checks the private profile, its stored token count and distinct contributing devices.

## Media and provisioning

The controller checks the chart and operator file hashes before rendering. Bazzite verifies installation media and stages Linux/amd64 images. Networked package factories prepare the base disks and additional Debian packages. The four long-lived guests use their private switch and restricted management NICs. K3s imports local archives and workloads use pull policy `Never`.

The Tokscale build locks the source archive, tree, privacy patch, Bun base and dependency lockfile. The application runs as UID/GID 10001. Its startup applies Drizzle migrations under the database advisory lock. Its database, migration and lock clients use the lab CA and verify the database hostname. Each application and queue keeps its own volume or claim. Runtime passwords, project credentials, the CA private key and disk contents stay in installation state.

## Reference production behaviors

| Area | Reference target for subsequent qualification | Representative test |
|---|---|---|
| Projects and routing | Separate direct conversation and diagnostic projects with independent credentials. Route native user/assistant message scopes, conversation scopes and filtered diagnostics to their respective exporters. | Inject one of each, include a synthetic private attribute on diagnostics, interrupt export and verify isolation, redaction and queue replay. |
| Runner lifecycle | Three declared slot interfaces, separate TAP/MAC and restricted local proxies. A ledger records reservation, job/run IDs, overlay, conclusion and release. Full-size reference slots used 4 vCPU/6 GiB and 2 vCPU/2 GiB. | Start a synthetic job, match its exact slot, then exercise success, cancellation, ambiguous job identity and outage. |
| Storage latch | Sample filesystem and thin-pool free space every 5 s. Use the lower reading, warn at 90 GiB, urgent at 85 GiB, and rearm after 300 s continuously above the threshold. | Use a separate test volume. Cross both thresholds, pause at equality and verify the persistent latch after restart. |
| Archive and health | Retain bounded log generations through rotation and truncation using local hard-link anchors. Publish filtered cluster JSON atomically, mode 0640, beginning 1 minute after boot and 2 minutes after each completion. | Rotate, truncate and restart. Verify retained bytes, advancing generations, timestamp and read-only health fields. |
| SMART and health views | Sample SMART each minute, mark stale at 3 minutes, flag 70 °C and critical health, retain 24 h and enforce 1 h notification cooldown. Separate claim request, measured usage and shared free capacity. | Supply controlled records for hot, missing and stale devices and exercise alert recovery. |
| Hub and optional panels | Distinct project links, historical Homarr embedded overview, locally seeded repository/runner inventory and a multi-device usage panel. | Verify real persisted records and application-level reads, then test access from an unauthorized peer. |
