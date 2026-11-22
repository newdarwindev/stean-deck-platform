PYTHON ?= python3
STATE ?= $(HOME)/.local/state/stean-deck-platform
export SDP_STATE := $(STATE)
.PHONY: preflight media render factories stage machines clusters workloads desktops verify deploy test
preflight:
	@for tool in qemu-system-x86_64 qemu-img xorriso ssh-keygen systemctl curl skopeo podman rsync; do command -v $$tool >/dev/null || { echo "Missing $$tool"; exit 1; }; done
	@test -r /dev/kvm && test -w /dev/kvm
	@systemctl --user show-environment >/dev/null
media:
	$(PYTHON) modules/hypervisor/fetch.py
render:
	$(PYTHON) modules/workloads/render.py "$(STATE)/inputs" "$(STATE)/manifests"
factories: media
	$(PYTHON) modules/hypervisor/build.py kali
	$(PYTHON) modules/hypervisor/build.py ubuntu
	$(PYTHON) modules/hypervisor/packages.py
stage:
	$(PYTHON) modules/workloads/stage.py
	bash modules/workloads/tokscale/build.sh
machines:
	$(PYTHON) modules/hypervisor/deploy.py
	$(PYTHON) modules/hypervisor/firewall.py
clusters:
	$(PYTHON) modules/workloads/install.py left
	$(PYTHON) modules/workloads/install.py right
workloads:
	$(PYTHON) modules/runner/deploy.py
	$(PYTHON) modules/monitoring/system/deploy.py --claims
	$(PYTHON) modules/workloads/install.py images
	$(PYTHON) modules/workloads/install.py apply
	$(PYTHON) modules/desktop/tools.py
	$(PYTHON) modules/telemetry/install.py
	$(PYTHON) modules/monitoring/system/deploy.py
desktops:
	$(PYTHON) modules/desktop/wire.py
	bash modules/workloads/install-ui.sh
verify:
	$(PYTHON) tests/acceptance.py
deploy: preflight
	$(MAKE) factories stage
	$(MAKE) machines
	$(MAKE) clusters
	$(MAKE) workloads
	$(MAKE) desktops
	$(MAKE) verify
test:
	$(PYTHON) -m unittest discover -s tests -p 'test_*.py'
.PHONY: target
target:
	bash platform/target.sh

.PHONY: launch
launch:
	bash platform/launch.sh

.PHONY: simulate-codex
simulate-codex:
	@bash platform/simulate-codex.sh
