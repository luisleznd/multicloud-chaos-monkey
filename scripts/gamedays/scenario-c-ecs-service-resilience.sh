#!/usr/bin/env bash
set -euo pipefail
CLUSTER="${ECS_CLUSTER:-prod-microservices}"
echo "=== Scenario C: ECS Service Task Loss & Self-Healing (Fargate / EC2) ==="
./chaos-cli drill aws --fault ecs_kill --level 2 --cluster "$CLUSTER"
sleep 90
./chaos-cli drill aws --fault latency --level 2
./chaos-cli drill aws --fault ecs_kill --level 3 --cluster "$CLUSTER"
