PYTHON ?= python3
CONFIG_STATE := $(shell $(PYTHON) modules/hypervisor/installation.py --get SDP_STATE)
STATE ?= $(if $(CONFIG_STATE),$(CONFIG_STATE),$(HOME)/.local/state/stean-deck-platform)
CONFIG_CONTAINERS_STORAGE_CONF := $(shell $(PYTHON) modules/hypervisor/installation.py --get CONTAINERS_STORAGE_CONF)
ifneq ($(CONFIG_CONTAINERS_STORAGE_CONF),)
export CONTAINERS_STORAGE_CONF := $(CONFIG_CONTAINERS_STORAGE_CONF)
endif
CONFIG_XDG_CACHE_HOME := $(shell $(PYTHON) modules/hypervisor/installation.py --get XDG_CACHE_HOME)
ifneq ($(CONFIG_XDG_CACHE_HOME),)
export XDG_CACHE_HOME := $(CONFIG_XDG_CACHE_HOME)
endif
CONFIG_TMPDIR := $(shell $(PYTHON) modules/hypervisor/installation.py --get TMPDIR)
ifneq ($(CONFIG_TMPDIR),)
export TMPDIR := $(CONFIG_TMPDIR)
endif
export SDP_STATE := $(STATE)
.PHONY: preflight media render factories stage machines clusters workloads desktops verify deploy test
.PHONY: qualify verify-target verify-input verify-displays refresh bootstrap-guard
qualify:
	@$(PYTHON) platform/controller.py qualify
.PHONY: images verify-images verify-portable
verify-portable:
	@$(PYTHON) -B tests/portable_images.py
images verify-images:
	@$(PYTHON) platform/controller.py $@
.PHONY: verify-cost verify-recovery
verify-recovery:
	@$(PYTHON) platform/controller.py verify-recovery
verify-cost:
	@$(PYTHON) platform/controller.py verify-cost
verify-input:
	@$(PYTHON) platform/controller.py verify-input
verify-displays:
	@$(PYTHON) platform/controller.py verify-displays
verify-target:
	@$(PYTHON) platform/controller.py verify
refresh:
	$(PYTHON) platform/refresh.py
bootstrap-guard:
	@$(PYTHON) platform/guard.py
preflight: bootstrap-guard
	@for tool in qemu-system-x86_64 qemu-img xorriso ssh-keygen systemctl curl skopeo podman rsync; do command -v $$tool >/dev/null || { echo "Missing $$tool"; exit 1; }; done
	@test -r /dev/kvm && test -w /dev/kvm
	@systemctl --user show-environment >/dev/null
media: bootstrap-guard
	$(PYTHON) modules/hypervisor/fetch.py
render:
	$(PYTHON) modules/workloads/render.py "$(STATE)/inputs" "$(STATE)/manifests"
factories: media
	$(PYTHON) modules/hypervisor/build.py kali
	$(PYTHON) modules/hypervisor/build.py ubuntu
	$(PYTHON) modules/hypervisor/packages.py
stage: bootstrap-guard
	$(PYTHON) modules/workloads/stage.py
	bash modules/workloads/tokscale/build.sh
machines: bootstrap-guard
	$(PYTHON) modules/hypervisor/deploy.py
	$(PYTHON) modules/hypervisor/firewall.py
clusters: bootstrap-guard
	$(PYTHON) modules/workloads/install.py left
	$(PYTHON) modules/workloads/install.py right
workloads: bootstrap-guard
	$(PYTHON) modules/runner/deploy.py
	$(PYTHON) modules/monitoring/system/deploy.py --claims
	$(PYTHON) modules/workloads/install.py images
	$(PYTHON) modules/workloads/install.py apply
	$(PYTHON) modules/desktop/tools.py
	$(PYTHON) modules/telemetry/install.py
	$(PYTHON) modules/monitoring/system/deploy.py
desktops: bootstrap-guard
	$(PYTHON) modules/desktop/wire.py
	bash modules/workloads/install-ui.sh
verify:
	$(PYTHON) tests/acceptance.py
deploy: preflight
	@$(PYTHON) platform/guard.py --empty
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


.PHONY: deploy-local
deploy-local: refresh

.PHONY: launch
launch:
	bash platform/launch.sh

.PHONY: simulate-codex
simulate-codex:
	@bash platform/simulate-codex.sh

.PHONY: guide presentation handbook
GUIDE_TARGET ?= both
presentation handbook:
	@PYTHON="$(PYTHON)" bash modules/guide/build.sh --mode $@ --target "$(GUIDE_TARGET)"
guide:
	@PYTHON="$(PYTHON)" bash modules/guide/build.sh --target "$(GUIDE_TARGET)"
