# Kali installation storage allocation

Owner is standard. Review date is 2027-01-03.
The dedicated pve/stean-deck thin LV will provide 160 GiB at /srv/stean-deck for media, factory backing chains, sparse guests, container build storage, credentials and protected logs.
Estimated initial physical use is 60–100 GiB, including 30 GiB of download/build working space. The filesystem limits eventual physical writes to 160 GiB. The guest disks declare 260 GiB virtually and require capacity review before filling that space.

Before allocation, the 579.16 GiB pool was 43.22% used (250.3 GiB), metadata 2.67%. All active thin volumes were inspected: builds 46.4 GiB, Docker 8.2 GiB, Kubernetes 10.3 GiB and fleet 133.1 GiB, plus remaining retained volumes. A full 160 GiB Stean filesystem leaves about 169 GiB shared physical headroom for fleet/build/container growth. Existing fleet admission record reserves 108 GiB, below its current physical consumption. No thin volume has guaranteed capacity to its advertised virtual maximum. Recheck pool free space before each build and stop new staging below 100 GiB free. Preserve logs and existing guest state when capacity is low.

Rollback retains this filesystem, complete backing chains and installation credentials. Stop the Stean units gracefully and disable its desktop autostart. Keep this source branch and the installed source fingerprint. Independent disk-failure backup is pending a backup destination.

## Retained-claim qualification allocation, 2026-12-04

Owner standard. Review 2027-01-03. The two 16 MiB retained claims `deck-move-check` and `deck-move-check-copy` exercise interruption, full-inventory verification and rollback on the left cluster. Combined expected physical growth is under 8 MiB. The original claim and its Retain PV are the rollback location. The host pool was 56.98% allocated (about 249 GiB physical headroom) and root had 32,654,995,456 bytes free. The controller records all thin volumes before the destination allocation. Production SeaweedFS retains its original 10 GiB claim.

At the 75% trigger, run `python3 platform/claim_move.py prepare langfuse-s3-all-in-one` with `--target`, `--size 50Gi`, `--owner`, `--purpose`, `--review YYYY-MM-DD`, `--growth-mib` and the planned import size in `--planned-import-mib`. The estimate includes the complete existing data and the import. Preparation records the host pool and every thin volume in the host allocation journal, checks free space on both filesystems, and pins both PVC identities. The original Retain PV and path remain the rollback reference.

Use the same entry point with `copy`, then `cutover`, and the deployment name. The mover saves its phase before quiescing writers and switching volumes. Copy retries compare both inventories, including hidden files, ownership, modes, extended attributes, hard links, symlinks and file bytes. Cutover starts storage and verifies a signed object digest. Choose `rollback` while writers are stopped, or `resume` to admit writes on the verified target. Later deployments honor the recorded destination UID. A resumed migration requires a fresh inventory and a separately planned migration to reverse.
