# Dashboard data contracts

## Controller maps and telemetry

Both published `fixtures.json` files use the same canonical tokens, fixture slugs and index paths. The controller block selects physical labels and artwork. `L` and `R` are reserved for local focus. Steam displays them as L1/R1 and shows View/Menu for Z/Start. The presentation PDF digest and page indices must match the installed edition. Rebuild from [the catalog](../modules/guide/guide_catalog.py) and verify both editions together. A link ends in `#fixture/family/name` and stays stable when a page moves.

The two SSH panels identify the host independently of the app title. A connected pane starts pending. Polls use the guest sample age. Thresholds at 15 and 35 seconds distinguish amber and red stale readings. A failed poll retains its last sample. A disconnected transport invalidates that sample and shows offline until reconnection. A successful fresh poll marks recovery for ten seconds. Capacity warnings start at 80 and 95 percent. Missing guest values remain unavailable. Physical GPU and runner totals are explicitly attributed to Strix.

## Observation table field contract

Display columns in declaration order. Keys prefixed with @ are derived by the UI. Widths are baseline pixels before display-specific adjustments.

| Key | Heading | Width |
|---|---|---:|
| startTime | Started · UTC | 124 |
| @user_message | User message | 200 |
| @tool_calls | Tool calls | 142 |
| @tool_results | Tool results | 156 |
| @codex_context | Codex context | 204 |
| @reply | Reply | 232 |
| totalUsage | Tokens | 72 |
| totalCost | Cost $ | 78 |
| @host | Host | 100 |
| @directory | Directory | 170 |
| name | Observation | 114 |
| type | Type | 91 |
| traceName | Chat / trace | 127 |
| level | Level | 68 |
| model | Model | 103 |
| inputUsage | In | 63 |
| outputUsage | Out | 63 |
| latency | Time | 65 |
| timeToFirstToken | TTFT | 64 |
| @turns | Turns | 58 |
| @completed | Done | 58 |
| @tokens | Session tokens | 101 |
| @last | Last reply line | 179 |
| input | Input | 170 |
| output | Output | 170 |
| statusMessage | Status message | 130 |
| id | Observation ID | 110 |
| traceId | Trace ID | 110 |
| sessionId | Session ID | 110 |
| parentObservationId | Parent ID | 106 |
| endTime | Ended · UTC | 124 |
| completionStartTime | Completion · UTC | 124 |
| createdAt | Created · UTC | 124 |
| updatedAt | Updated · UTC | 124 |
| @chat | Codex chat name | 150 |
| @input | Session input | 100 |
| @output | Session output | 100 |
| @tool_count | Tool count | 82 |
| @tool_name | Tool name | 140 |
| @call_id | Call ID | 125 |
| @codex_model | Codex model | 106 |
| @model_provider | Model provider | 108 |
| @cli_version | CLI version | 90 |
| @thread_id | Thread ID | 125 |
| @turn_id | Turn ID | 125 |
| @aborted | Aborted | 76 |
| inputCost | Input cost $ | 90 |
| outputCost | Output cost $ | 90 |
| usageDetails | Usage details | 145 |
| costDetails | Cost details | 145 |
| modelParameters | Model parameters | 145 |
| internalModelId | Internal model ID | 115 |
| modelId | Model ID | 100 |
| inputPrice | Input price | 90 |
| outputPrice | Output price | 90 |
| totalPrice | Total price | 90 |
| usagePricingTierId | Pricing tier ID | 110 |
| usagePricingTierName | Pricing tier | 110 |
| promptId | Prompt ID | 105 |
| promptName | Prompt name | 120 |
| promptVersion | Prompt version | 100 |
| userId | User ID | 120 |
| environment | Environment | 125 |
| version | Version | 79 |
| release | Release | 90 |
| tags | Tags | 125 |
| metadata | Metadata | 180 |
| isRootObservation | Root | 55 |
| bookmarked | Bookmarked | 84 |
| public | Public | 58 |
| projectId | Project ID | 110 |

## Dashboard source contracts and reference cases

For the observation monitor require the configured HTTPS origin and extract the project ID from /project/{id}/traces. Send project-scoped Basic authorization to /api/public/projects and require that ID in the response before requesting /api/public/v2/observations. Bound the interval to the previous 30 days, limit 60, select the exact environment (initially codex-cli-direct) both in the query and in returned rows. Request fields core,basic,time,io,metadata,model,usage,prompt,metrics,trace_context and expand metadata keys codex.chat_name and codex.last_reply_line. A local analogue can exercise the same UI by sending its synthetic data through the installed Langfuse ingestion endpoint. Interpret time in UTC. At double-click, display indented JSON and sampled tool activity, with a drill-down to the matching project and trace. Keep stale data on transient errors. Keep environment selections independent so a late success from an old request cannot replace the active table.

For the right workload widget enumerate PID, process state, RSS and command. Recognize QEMU/KVM, VirtualBox, VMware, Firecracker, Cloud Hypervisor and crosvm processes. Skip zombie/dead states, flag stopped guests, derive the display name from the command's guest name or comment and show PID and RSS in MiB. Query Docker running names and Kubernetes Running pods concurrently with a three-second subprocess deadline and two-second Kubernetes request timeout. Count all pods, annotate the kube-system count, show up to three non-system names and a remaining count. Format inaccessible runtimes as unavailable. Podman has its own pane in the tmux overview.

For storage on right join lsblk JSON and findmnt kernel JSON on major:minor. Prefer root, then a whole filesystem mount, then its shortest mount path. Report physical disk capacity followed by mounted volume bars, swap and unmounted partitions in two columns. Exclude loop devices and RAID/LVM member layers from volume totals. The repo panel lists repository name, open PRs, open issues and a default-branch tip description. Sum only successful responses, show a checked/total count for partial coverage, and elide long labels to preserve alignment.

For right-hand slot status, expose three read-only interfaces on the isolated target. A local observer returns ActiveState and resource_id per numbered slot. A SQLite ledger contains resources(id,slot,repository,phase,updated,requested_job,runner_name,details) and events(id,resource,kind,details). The fixture repository API returns runner registration and job objects (id,run_id,name,status,conclusion,runner_id,runner_name). Read the newest live resource, else the newest destroyed resource with a recorded conclusion. Read the job title from its first reservation event. A running VM must match the ledger resource ID. Match job ID, run ID and, if assigned, both runner ID and name before attributing a job to a slot. Distinguish idle, reserved, assigned, completed, unverified association and unavailable ledger. Look up configured slots concurrently. The privileged light-slot flag raises capacity to at least three only when it is a root-owned regular file without group/other write bits.

| Synthetic stimulus | Observable outcome |
|---|---|
| One running pod in kube-system, two in the lab namespace, four running Docker containers | Widget shows three running pods (one system), the two workload pod names, four running containers and a shortened three-name preview. |
| Slot 0 is active with resource A while the ledger claims resource B | Report unverified association. Suppress job attribution. |
| One root turn, a generation and a child tool observation, with an assistant reply, followed by loss of API connectivity | A live sample populates the turn and tool columns. The next failed poll changes the badge to STALE while preserving rows and last successful UTC time. |
| Viewer workarea 1921×1201 at (0,0) | Outer frames are (0,0,960,864), (960,0,961,864) and (0,864,1921,337). Derive each client rectangle from its actual frame extents. |
| Right RDP workarea 960×864 at (0,0) | Observe occupies (12,0,936,570) and Agents (12,582,936,270) before subtracting frame extents. |
| A second viewer workspace launcher starts during a connected session | Reuse the tmux session, focus its terminal and retile existing clients. Exactly one tunnel and one managed RDP client per target remain. |

Use new disposable volumes for the low-space case and inject test credentials and seeded records only into the isolated VMs. Verify monitor-visible state and retained fixture rows after a restart. The two target nodes remain independent during this test.

The monitor enumerates the provisioned conversation and archive projects through separate scoped credentials. Each 15-second inventory follows observation cursors and counts distinct trace IDs within a project and environment. Select an environment to read up to 60 observations near its latest activity. Historical fixtures use the UTC timestamps and IDs in `modules/telemetry/history.json`. Replaying reconciles existing IDs before submission and verifies every parent, timestamp and token count through the local API.

The right guest exposes the packaged repository replay on loopback port 17741. Read `/repositories`, `/jobs`, `/runners` or the consistent `/snapshot`. The dashboard labels the frozen scenario and checks job, run, attempt, repository, runner registration and observed systemd invocation against the reservation ledger. Slot 2 exercises a mismatched resource. KPI curves resolve to the individual workflow receipts listed below the chart. The fixture uses linear interpolation over comparable attempts. Durations absent from a report remain unknown.

## Storage, queue and host capacity readings

The left health sampler pins the kube-system namespace UID and reads the SeaweedFS claim by bound PV UID. The displayed PVC request, allocated blocks and shared filesystem space use different units of account. A signed S3 LIST followed by a one-byte GET checks existing event data. The append-only OOM journal deduplicates container terminations by pod UID, container and finish time.

Each installed OTLP exporter has a 64 MiB file-backed byte queue. The report displays occupancy, capacity, send/enqueue counters, retry log entries over five minutes and the net decrease between successive samples. Net decrease can understate actual throughput while new spans arrive. The warning starts at 70%. Unreachable endpoints and absent counters display as unknown.

On this Kali installation the host samples the data filesystem and LVM pool approximately every five seconds. The right guest receives selected measurements through its management connection. A sample older than 90 seconds displays as stale. The free-space latch uses the lower physical reading, with warning at 90 GiB, urgent at 85 GiB and recovery after 300 continuous seconds above the corresponding threshold. Storage allocation checks independently require the host root reserve. Guest volume bars change color at 90% and 95% used.
