#!/usr/bin/env bash
set -euo pipefail
ACTION="${1:-}"; ZONE="${GCP_ZONE:-us-central1-a}"; shift || true
case "$ACTION" in
  enable)  gcloud compute instances add-labels "$@" --zone="$ZONE" --labels=chaos-enabled=true ;;
  disable) gcloud compute instances remove-labels "$@" --zone="$ZONE" --labels=chaos-enabled ;;
  list)    gcloud compute instances list --filter="labels.chaos-enabled=true AND status=RUNNING" ;;
  *)       echo "Usage: $0 {enable|disable|list} [instance-name ...]"; exit 1 ;;
esac
