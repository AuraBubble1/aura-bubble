#!/usr/bin/env bash
# Configure administrator-only maintenance operations for the active API user.
# This script installs two fixed systemd units and a narrowly scoped sudoers
# rule. It never grants shell access or arbitrary command execution to HTTP.
set -Eeuo pipefail

SOURCE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BASE="${AURABUBBLE_HOME:-$HOME/aurabubble}"
SERVICE="${AURABUBBLE_API_UNIT:-aurabubble-api}"
ACTION="${1:---check}"
SUDOERS_FILE=/etc/sudoers.d/aurabubble-maintenance
SHUTDOWN_UNIT=/etc/systemd/system/aurabubble-maintenance-shutdown.service
RESTART_UNIT=/etc/systemd/system/aurabubble-maintenance-restart.service

if [[ "$ACTION" != '--check' && "$ACTION" != '--install' ]]; then
  echo 'Usage: bash scripts/setup_maintenance.sh --check|--install' >&2
  exit 2
fi
if [[ "$EUID" -eq 0 ]]; then
  echo 'Run as the regular AuraBubble user; the installer invokes sudo when needed.' >&2
  exit 1
fi
for command in /usr/bin/sudo /usr/bin/systemctl /usr/sbin/visudo; do
  [[ -x "$command" ]] || { echo "Missing required command: $command" >&2; exit 1; }
done

# An unset systemd User property means the service currently runs as root.
SERVICE_USER="$(systemctl show --property=User --value "${SERVICE}.service")"
SERVICE_USER="${SERVICE_USER:-root}"
[[ "$SERVICE_USER" =~ ^[a-z_][a-z0-9_-]*$ ]] || {
  echo 'Unsupported systemd service account.' >&2
  exit 1
}

[[ -f "$SOURCE/systemd/aurabubble-maintenance-shutdown.service" && \
   -f "$SOURCE/systemd/aurabubble-maintenance-restart.service" ]] || {
  echo 'Missing required maintenance service definitions.' >&2
  exit 1
}

if [[ "$ACTION" == '--check' ]]; then
  echo "Maintenance permissions can be installed for service account: $SERVICE_USER"
  exit 0
fi

# Administrator password verification is handled by the running API.
# Only the two fixed maintenance units need operating-system privileges.

scratch="$(mktemp)"
trap 'rm -f "$scratch"' EXIT
if [[ "$SERVICE_USER" != root ]]; then
  cat > "$scratch" <<RULE
# AuraBubble: only start the two root-owned maintenance units.
$SERVICE_USER ALL=(root) NOPASSWD: /usr/bin/systemctl start --no-block aurabubble-maintenance-shutdown.service, /usr/bin/systemctl start --no-block aurabubble-maintenance-restart.service
RULE
  chmod 0440 "$scratch"
  sudo /usr/sbin/visudo -cf "$scratch" >/dev/null
fi

sudo install -o root -g root -m 0644 \
  "$SOURCE/systemd/aurabubble-maintenance-shutdown.service" "$SHUTDOWN_UNIT"
sudo install -o root -g root -m 0644 \
  "$SOURCE/systemd/aurabubble-maintenance-restart.service" "$RESTART_UNIT"
if [[ "$SERVICE_USER" != root ]]; then
  sudo install -o root -g root -m 0440 "$scratch" "$SUDOERS_FILE"
else
  # Root does not need a sudoers exception.
  sudo rm -f -- "$SUDOERS_FILE"
fi
sudo systemctl daemon-reload

echo 'Maintenance services configured. Admin password confirmation is required.'
