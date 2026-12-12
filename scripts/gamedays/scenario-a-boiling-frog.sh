#!/usr/bin/env bash
set -euo pipefail
echo "=== Scenario A: The Boiling Frog (Progressive Latency + Telemetry Blindspot) ==="
./chaos-cli drill aws --fault latency --level 1
sleep 180
./chaos-cli drill aws --fault observability --level 3
./chaos-cli drill aws --fault stress --level 3
