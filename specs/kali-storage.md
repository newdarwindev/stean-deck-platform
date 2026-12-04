# Kali installation storage allocation

Owner is standard. Review date is 2027-01-03.
The dedicated pve/stean-deck thin LV will provide 160 GiB at /srv/stean-deck for media, factory backing chains, sparse guests, container build storage, credentials and protected logs.
Estimated initial physical use is 60–100 GiB, including 30 GiB of download/build working space. The filesystem limits eventual physical writes to 160 GiB. The guest disks declare 260 GiB virtually and require capacity review before filling that space.

Before allocation, the 579.16 GiB pool was 43.22% used (250.3 GiB), metadata 2.67%. All active thin volumes were inspected: builds 46.4 GiB, Docker 8.2 GiB, Kubernetes 10.3 GiB and fleet 133.1 GiB, plus remaining retained volumes. A full 160 GiB Stean filesystem leaves about 169 GiB shared physical headroom for fleet/build/container growth. Existing fleet admission record reserves 108 GiB, below its current physical consumption. No thin volume has guaranteed capacity to its advertised virtual maximum. Recheck pool free space before each build and stop new staging below 100 GiB free. Preserve logs and existing guest state when capacity is low.

Rollback retains this filesystem, complete backing chains and installation credentials. Stop the Stean units gracefully and disable its desktop autostart. Keep this source branch and the installed source fingerprint. Independent disk-failure backup is pending a backup destination.
