#!/usr/bin/env bash
set -euo pipefail
ACTION="${1:-}"; COMPARTMENT_ID="${OCI_COMPARTMENT_ID:?Set OCI_COMPARTMENT_ID}"; shift || true
case "$ACTION" in
  enable)  for ocid in "$@"; do CUR=$(oci compute instance get --instance-id "$ocid" --query 'data."freeform-tags"' --raw-output); oci compute instance update --instance-id "$ocid" --freeform-tags "$(echo "$CUR" | jq '. + {"chaos-enabled": "true"}')" --force >/dev/null; done ;;
  disable) for ocid in "$@"; do CUR=$(oci compute instance get --instance-id "$ocid" --query 'data."freeform-tags"' --raw-output); oci compute instance update --instance-id "$ocid" --freeform-tags "$(echo "$CUR" | jq 'del(.["chaos-enabled"])')" --force >/dev/null; done ;;
  list)    oci compute instance list --compartment-id "$COMPARTMENT_ID" --lifecycle-state RUNNING --query 'data[?"freeform-tags"."chaos-enabled"==`true`].{Name:"display-name",OCID:id}' --output table ;;
  *)       echo "Usage: $0 {enable|disable|list} [instance-ocid ...]"; exit 1 ;;
esac
