#!/usr/bin/env bash
set -euo pipefail
echo "=== Scenario B: Silent Intruder & Node Loss (SecOps + SRE Joint Drill) ==="
./chaos-cli drill aws --fault security --level 2
sleep 60
./chaos-cli drill aws --fault termination --level 4
