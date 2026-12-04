# Reference inputs for the workstation port

These hashes identify the installed inputs, including local edits on the host at `6fd272b451595fbd9f145c76f51aa358871e87b9`. The packaged guest adapters read local services and fixture evidence.

| Installed Conky input | SHA-256 |
|---|---|
| actions_collector.py | `dffbb6ec413296adbfe040efb9b44bf292b79c23b417856e62ec7a72f978535a` |
| clock.conf | `9960dbd26f101acbae47f3ec74d1aa8ecda6e04d85c781a0e458439cbe8c8209` |
| conky_style.py | `3927ef074c05a35b0ed0f027f838b652ac4729184f087f58bd2399413685da7f` |
| disk-status.py | `79c606ffaf4d454ff33193479bc24c4bcf4c1c0471adb276839dad5a5a7c127c` |
| github-repos.py | `caf60dbbca58f91a5fa972000bfd32c61d51d141db9c381cb6dd74bf319d7701` |
| github-runners.py | `619fe0b4b9478949d0022722227800e59bbc5c325977a00a70b74e7a783145d8` |
| kpi-x11.py | `170a9a8d9ac098eb6095099b4700961c804e7ed4b3bfd7d83fd730d34fcb1ebe` |
| kpi.conf | `d0c1db88436575e20c317d250c975173206dfcdc0ab3f2aadb982ca9d636e051` |
| kpi.lua | `68c976188ff4a338190baedd1d3bc6502f31ffb856a66d12dac074a8e3c52683` |
| kpi_collector.py | `e651d1476bfc83d761ea0236e49ed5b63ba509ed0afa8af59fca71083d961ca5` |
| kpi_render.py | `203ac64cc65219862b3e3df5138a173142bb31130fe7d49adb65d93b8d5a4390` |
| live_actions.py | `7e9f71d2b3744b6a145fe9813dd4a9e5447eeaa40107a3f22ff0f345aee81080` |
| repos.conf | `f9e6486db7c7e13b5a926b6ad7815f99c5df67ecdca0d63bc6d061d0b7c0b38c` |
| test_live_actions.py | `013202c4aac54131340e5a73a2c75c478048472fdc49dbd1d66df227370e502c` |
| workload-status.py | `3a3c4c988bfab2326dd7b3185cfedbdcfe91ac031ef9d9e0f527c93ff50edbd5` |

| Reference | Revision |
|---|---|
| Langfuse Monitor | `05bc21b12e53c3bba976fc71fbceba5033d5a558` |
| Sidecar infrastructure | `a6cdde5e8e35e082520e2c81a56d70154c2f7388` |
| Historical archive handoff | `9b184ec0b30bc233bed61d8ef872855536d0ec89` |
| Runspindle pilot PR 166 | `0758e584edd529426ce25bb28741f91d943f1152` |
| Meeting Camera Lab pilot | `bf56f51dc1744e696326f75eccbc964374c782dd` |

## Audit crosswalk for the Kali workstation port

The row numbers follow the installed-reference audit at the baseline revision `79cf8da`. Reproducible gate commands and capture locations are recorded in [deployment.md](deployment.md).

| Row | Audited area | Deck implementation and acceptance check |
|---:|---|---|
| 1 | SeaweedFS memory request | SeaweedFS container requests 768 MiB. Inspect live pod resources and node allocation. |
| 2 | SeaweedFS memory limit | SeaweedFS limit is 1 GiB. Check readiness, guest pressure and retained incidents. |
| 3 | Go memory budget | SeaweedFS receives GOMEMLIMIT=800MiB. Check its pod environment after rollout. |
| 4 | SeaweedFS storage | Capacity trigger. Keep the bound 10 GiB PVC until usage or a planned import reaches 75%. Then qualify the 50 GiB destination. |
| 5 | Namespace capacity budget | External cluster quota. Inspect left namespace ResourceQuota and independently check host root and all thin volumes. |
| 6 | Retained storage migration | Retained mover pins claims and quiesces writers. Interrupt copying the disposable claim, retry, cut over and roll back. |
| 7 | S3 health | Signed bounded LIST and one-byte GET of a stored event. Check health and the qualification object's SHA-256 after restart. |
| 8 | SeaweedFS incident history | Append-only, deduplicated OOM incident history with last 20 displayed. Replace the sampled pod in the isolated incident test. |
| 9 | Collector metrics | Read the exporters’ internal Prometheus listener on port 8888 from inside the lab. Check both capacities. |
| 10 | Queue pressure display | Check queue_size, queue_capacity and available counters. Simulate 69%, 70% and an absent measurement. |
| 11 | Queue sizing | Each exporter uses a 67,108,864-byte file-backed queue. Check the actual exported capacity. |
| 12 | Outage evidence | Disconnect the local exporter, restart it with queued traffic, restore and verify all 30 trace IDs. |
| 13 | Storage health model | Read PVC requested size, allocated filesystem blocks and shared free bytes separately in the full report. |
| 14 | SMART monitoring | Physical SMART and temperature depend on hardware. The guest panel explicitly labels them unavailable. |
| 15 | Capacity latch | Host samples the lower of the dedicated filesystem and thin-pool headroom. Exercise both thresholds, equality and five-minute rearm. |
| 16 | Log archive generations | Preserve append-only serial logs, receipts and incident journal. Verify byte prefixes across restart. Production log generations and filtered publication belong to the external archive. |
| 17 | Main Conky presentation | Resources workspace embeds the styled Conky canvas. Inspect dated clocks, available RAM, process counts, network and disk rates. |
| 18 | Repository panel | Repositories workspace presents the push-ordered fixture. Inspect the wide combined and compact scrollable layouts. |
| 19 | Repository fields | Read PR, issue, branch, tip SHA, commit time and subject for each checked fixture repository. |
| 20 | Repository coverage | Read checked/total and age. Fixture includes an unavailable repository excluded from totals. |
| 21 | Live Actions rows | Expand concurrent job steps below their fixture repository. Check both repositories in the same snapshot. |
| 22 | Actions timing | Compare rerun attempt, step, duration, deadline proximity and stale sample age. |
| 23 | Shared Actions collector | The loopback fixture API shares one scenario. The GTK reader retains the last snapshot and backs off on loss. GitHub rate limits are external. |
| 24 | Runner inventory | Verify busy, idle, offline and unregistered runner records in the loopback API and repository panel. |
| 25 | Job attribution | Join observed systemd invocation with ledger, job, run, attempt and runner. Slot 2 withholds the job title. |
| 26 | Slot capacity profiles | Check the root-owned light, ordinary and mixed capacity flags. Read the local profile beside the capacity count. |
| 27 | VM inventory | Stop and continue a nested QEMU process. The inventory reports PID, RSS and stopped state. |
| 28 | Kubernetes workload health | Add a temporarily unready pod. Verify ready/total, kube-system count and the affected pod preview. |
| 29 | Runtime previews | Inspect the real Docker and rootless Podman names and explicit unavailable output on collector failure. |
| 30 | Runtime query concurrency | Run Docker, Podman and Kubernetes queries concurrently with bounded deadlines. Check failed queries render unavailable. |
| 31 | Disk inventory | Join findmnt and lsblk on major:minor. Exercise mount aliases, an unmounted partition and swap. |
| 32 | Pool and root warnings | Read host root free space and pool data/metadata from a timestamped host sample. Guest mounted-volume bars use the 90% and 95% bands. |
| 33 | KPI strip | Open Engineering KPIs. Confirm the compact viewport scrolls horizontally and the wide canvas renders. |
| 34 | KPI change metrics | Check known fixture churn of +36 and −12 with category totals and receipt links. |
| 35 | KPI CI timing | Inspect elapsed, queue, execution, phase and cache fields. Keep the missing phase unknown. |
| 36 | KPI test evidence | Follow a receipt to native outcomes, discovery, start, changed and reused counts. |
| 37 | KPI coverage | Inspect covered/eligible lines and comparable scope in the fixture reports. |
| 38 | KPI history/provenance | Match each report to repository, run, attempt and checked-out SHA. Verify monthly p50/p90/p95 of 80/96/98 seconds for n=3. |
| 39 | KPI latency evidence | Inspect synthetic timing provenance and the empty product-latency cohort. Production latency requires native evidence. |
| 40 | Environment discovery | Poll the two configured projects for their own environments every 15 seconds. |
| 41 | Environment presentation | Inspect newest-first buttons with project/environment tooltips and activity counts on the compact monitor. |
| 42 | Trace totals/unread state | Deduplicate trace IDs per project/environment. The two projects intentionally share a trace ID. |
| 43 | Historical environment reads | Select fixture-history and retrieve the 2025 observations near their last activity. |
| 44 | Project-aware navigation | Verify the selected project's trace ID and project-qualified URL in the monitor. |
| 45 | Dynamic columns | Refresh the table after metadata fields change. Inspect the generated fields following the 71 baseline columns. |
| 46 | Codex context width | Check the 204 px Codex-context baseline before RDP scaling. |
| 47 | Session metadata mappings | Map session counters and inspect the stored 12 input / 4 output token fixture. |
| 48 | Model metadata mapping | Read codex.model from observation metadata and the generation model from the scoped record. |
| 49 | Host/directory mappings | Read codex.host and codex.directory from OTLP metadata on a stored turn. |
| 50 | Message extraction | Inspect structured user and assistant messages and verify the original historical payload on readback. |
| 51 | Tool association | Join generation and tool to the correct turn in each project using parent and call IDs. |
| 52 | Tool presentation | Inspect tool name, arguments and result preview on the sample fixture-read call. |
| 53 | Derived Codex context | Build the context cell from step index, model, reasoning and session metadata. |
| 54 | Value formatting | Inspect UTC timing columns, token grouping and duration cells at compact size. |
| 55 | Detail dialog | Open a row to view scrollable JSON, tool activity and its project-qualified trace link. |
| 56 | RDP typography | Use 7.5 pt compact typography and fixed timestamp widths. Inspect the RDP framebuffer. |
| 57 | Refresh/scroll behavior | Switch projects during a delayed request and fail the next refresh. Verify last-good rows, timestamp and viewport handling. |
| 58 | Full monitor report | Open the full report from Monitor or Deck home. Check S3, workload, OOM, PVC, queue and project-activity links. |
| 59 | Cluster identity checks | Pin the kube-system namespace UID and verify node hostname before sampling privileged cluster data. |
| 60 | Codex Agents source | Use codex agents when installed. Without that executable the terminal identifies the unavailable interface. |
| 61 | Agent activity | Read Observed sessions from the local project when native agent state is unavailable. Verify the API on both targets. |
| 62 | STRIX Overview | Inspect all five titled Observe overview panes on the signed-in right guest. |
| 63 | System service coverage | List local system units, including slot, Docker, K3s and telemetry services. Production fleet and LAN canaries are external. |
| 64 | User service coverage | Inspect operator user units and current user journal beside system services. |
| 65 | Terminal recovery | Exit an overview pane. Confirm the hook restores its command after 12 seconds and the shared terminal can reattach. |
| 66 | Kubernetes tooling | Use local context, read-only k9s and request deadlines. Check actual node readiness in the signed-in pane. |
| 67 | Storage terminal | Open Storage to inspect mounted devices, filesystem usage and iostat rates. |
| 68 | Nested runners | Start local VM slots 0 and 2 and verify their invocation-specific checksum journals. Production proxies are external. |
| 69 | Ledger | Read the SQLite reservation/event ledger in a read transaction. Verify active, completed and deliberately mismatched slots. |
| 70 | Recent product recovery/privacy changes | External Core, Tether, Browser and Console releases require their native test suites. The Deck qualifies local recovery and replay. |
| 71 | Producer data | The synthetic guest emitters send linked OTLP turns, generation, tool and usage. Read back one fresh trace per guest. |
| 72 | Conversation/diagnostic separation | Exercise independent project credentials and overlapping historical IDs. Native production diagnostic routing and redaction are external. |
| 73 | Native monitoring qualification | External producer-specific privacy qualification. Deck acceptance covers the fixture producers and the installed collector configuration. |
| 74 | Historical archive | Compare immutable payload hashes, original timestamps, parent IDs and usage with the historical fixture manifest. |
| 75 | Replay/deduplication | Replay twice. Verify project-qualified identities, three rows per project and zero duplicate submissions. |
| 76 | Tokscale data | Both target devices submit synthetic CLI usage to the private Tokscale hub. Read two distinct devices in PostgreSQL and the board. |
| 77 | Homarr content | Open the actual Homarr board and its embedded project, history, repository, runner and device overview. |
| 78 | Diagnostic browser panes | Close a surf pane, verify 15-second return, distinct cookie paths, 30-second refresh and the two 55:45 layouts. |
| 79 | Viewer resolution | Resize the console and verify viewer workarea, 72% upper split and client uniqueness. |
| 80 | Right agent-terminal fit | Measure the complete Agents outer frame in the 636×572 right target after tiling. |
| 81 | Right Conky visibility | Switch to Resources and inspect the dedicated scrollable Conky window. |
| 82 | Target placement | Use target workarea origin and measured frame extents. Compare the compact and wide window records. |
| 83 | Left monitor placement | Check the left monitor at its workarea offset of (8,8) above Agents. |
| 84 | Left console Conky | Choose auto, compact and expanded on the left Console workspace. Inspect clocks, storage bands, devices and work rates. |
| 85 | Odd-width geometry | At 1921×1201 measure left 960×864, right 961×864 and terminal 1921×337. |
| 86 | Host reboot recovery | Maintenance gate. After the Dec 5 host reboot compare both cluster UIDs, host focus, fourth workspace and QMP framebuffer. |
| 87 | Fifteen-minute launch | Maintenance gate. Match viewer-mapped boot ID to the new host boot and verify uptime of at least 900 seconds. |
| 88 | Acceptance coverage | Run make test, make deploy-local and the signed-in guest acceptance. Retain the receipt, framebuffer and fault-drill evidence. |
