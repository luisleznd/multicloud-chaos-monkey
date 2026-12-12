#!/usr/bin/env bash
set -euo pipefail
ACTION="${1:-}"; RG="${AZURE_RESOURCE_GROUP:?Set AZURE_RESOURCE_GROUP}"; shift || true
case "$ACTION" in
  enable)  for vm in "$@"; do az vm update -g "$RG" -n "$vm" --set tags.chaos-enabled=true; done ;;
  disable) for vm in "$@"; do az vm update -g "$RG" -n "$vm" --remove tags.chaos-enabled; done ;;
  list)    az vm list -g "$RG" --query "[?tags.\"chaos-enabled\"=='true'].{Name:name,State:powerState}" -o table ;;
  *)       echo "Usage: $0 {enable|disable|list} [vm-name ...]"; exit 1 ;;
esac
