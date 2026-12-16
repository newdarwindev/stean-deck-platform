#!/bin/bash
# Backwards-compatible controller entry point. Deployment and package checks
# are shared with platform/target.sh, including the existing-state guard.
set -euo pipefail
cd "$(dirname "$0")/.."
export TARGET_HOST="${TARGET_HOST:-bazzite}" SDP_PROFILE="${SDP_PROFILE:-profiles/bazzite.json}"
exec python3 platform/controller.py target
