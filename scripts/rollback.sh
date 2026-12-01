#!/usr/bin/env bash
# Restore an existing AuraBubble installation from deploy.sh's manifest.
set -Eeuo pipefail

BASE="${AURABUBBLE_HOME:-$HOME/aurabubble}"
BACKUP="${1:-}"
SERVICE="${AURABUBBLE_API_UNIT:-aurabubble-api}"
OVERRIDE="/etc/systemd/system/${SERVICE}.service.d/override.conf"

if [[ -z "$BACKUP" ]]; then
  [[ -s "$BASE/.source-last-backup" ]] || {
    echo 'No recorded source backup was found.' >&2
    exit 1
  }
  BACKUP="$(cat "$BASE/.source-last-backup")"
fi

[[ -f "$BACKUP/manifest.tsv" && -d "$BACKUP/dist" && -f "$BACKUP/override.conf" ]] || {
  echo 'Backup is incomplete. No files were restored.' >&2
  exit 1
}

sudo systemctl stop "$SERVICE"

while IFS=$'\t' read -r action relative; do
  [[ -n "$relative" && "$relative" != /* && "$relative" != *'..'* ]] || {
    echo 'Unsafe backup manifest entry.' >&2
    exit 1
  }

  target="$BASE/$relative"
  case "$action" in
    existing) cp -a "$BACKUP/files/$relative" "$target" ;;
    new) rm -f -- "$target" ;;
    *) echo "Unknown backup action: $action" >&2; exit 1 ;;
  esac
done < "$BACKUP/manifest.tsv"

rm -rf -- "$BASE/frontend/dist"
cp -a "$BACKUP/dist" "$BASE/frontend/dist"

# Restore only known settings that the first corrected startup may migrate.
# Manual rollback returns these settings to their pre-installation values.
if [[ -f "$BACKUP/runtime-data.tsv" ]]; then
  while IFS=$'\t' read -r action filename; do
    case "$filename" in
      state.json|custom.json|smart.json|runtime.json|device_state.json|soundscapes.json|disturbance.json|leds.json|routing.json|contacts.json) ;;
      *) echo 'Invalid runtime backup filename.' >&2; exit 1 ;;
    esac
    case "$action" in
      existing) cp -a "$BACKUP/runtime-data/$filename" "$BASE/backend/data/$filename" ;;
      new) rm -f -- "$BASE/backend/data/$filename" ;;
      *) echo 'Invalid runtime backup action.' >&2; exit 1 ;;
    esac
  done < "$BACKUP/runtime-data.tsv"
fi

# Remove only the compatibility data path created by the installer. Never
# delete persisted settings or user-imported audio data during rollback.
if [[ -f "$BACKUP/data-layout" ]]; then
  case "$(cat "$BACKUP/data-layout")" in
    data_symlink)
      [[ -L "$BASE/backend/data" ]] && rm -- "$BASE/backend/data"
      ;;
    data_directory)
      # Keep the directory intact if it now contains user configuration.
      rmdir "$BASE/backend/data" 2>/dev/null || true
      ;;
  esac
fi

# Restore or remove only the three root-owned files managed by this update.
# Restore only the root-owned files that the installer explicitly changed.
# User settings and ordinary application data remain unchanged.
if [[ -f "$BACKUP/maintenance-root.tsv" ]]; then
  while IFS=$'\t' read -r kind asset; do
    case "$asset" in
      /etc/systemd/system/aurabubble-maintenance-shutdown.service|\
      /etc/systemd/system/aurabubble-maintenance-restart.service|\
      /etc/sudoers.d/aurabubble-maintenance) ;;
      *) echo "Unexpected root backup path: $asset" >&2; exit 1 ;;
    esac
    if [[ "$kind" == existing ]]; then
      sudo cp -a "$BACKUP/$(basename "$asset")" "$asset"
    elif [[ "$kind" == new ]]; then
      sudo rm -f -- "$asset"
    else
      echo "Invalid maintenance backup action: $kind" >&2
      exit 1
    fi
  done < "$BACKUP/maintenance-root.tsv"
fi

# Restore the retired, single-purpose maintenance code only when rolling
# back to a release that used it. The backup remains private on the Pi.
if [[ -f "$BACKUP/legacy-maintenance-key" ]]; then
  cp -a "$BACKUP/legacy-maintenance-key" "$BASE/backend/data/maintenance_key"
fi

sudo install -o root -g root -m 0644 "$BACKUP/override.conf" "$OVERRIDE"
sudo systemctl daemon-reload
sudo systemctl restart "$SERVICE"
if [[ -f "$BACKUP/restore-admin-gateway" ]]; then
  sudo systemctl start aurabubble-admin-v152.service
fi

echo "Restored the previous AuraBubble installation from $BACKUP"
echo 'Network addresses, Wi-Fi hotspot and TLS settings were not changed.'
