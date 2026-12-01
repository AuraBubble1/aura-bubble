#!/usr/bin/env bash
# Deploy the reviewed AuraBubble source onto an existing Raspberry Pi installation.
# The script does not modify Wi-Fi, USB gadget networking, DHCP, RaspAP, or TLS.
set -Eeuo pipefail

SOURCE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BASE="${AURABUBBLE_HOME:-$HOME/aurabubble}"
BACKEND="$BASE/backend"
FRONTEND="$BASE/frontend"
SERVICE="${AURABUBBLE_API_UNIT:-aurabubble-api}"
OVERRIDE="/etc/systemd/system/${SERVICE}.service.d/override.conf"
ACTION="${1:---check}"

if [[ "$ACTION" != '--check' && "$ACTION" != '--install' ]]; then
  echo 'Usage: bash scripts/deploy.sh --check|--install' >&2
  exit 2
fi

if [[ "$EUID" -eq 0 ]]; then
  echo 'Run as the regular AuraBubble user; sudo is requested only when needed.' >&2
  exit 1
fi

for program in python3 npm curl systemctl sudo; do
  command -v "$program" >/dev/null || {
    echo "Missing required command: $program" >&2
    exit 1
  }
done

[[ -x "$BACKEND/.venv/bin/python" && -d "$FRONTEND/node_modules" ]] || {
  echo 'The existing Python environment or offline Node dependencies are missing.' >&2
  exit 1
}
[[ -f "$FRONTEND/dist/index.html" && -f "$OVERRIDE" ]] || {
  echo 'The running webapp or its systemd override was not found.' >&2
  exit 1
}

CURRENT="$(curl -fsS --max-time 6 http://127.0.0.1:8000/api/v14/health || true)"
if [[ "$CURRENT" != *'"version":"0.15.6"'* &&
      "$CURRENT" != *'"version":"1.0.0"'* ]]; then
  echo "Unsupported installed API state: ${CURRENT:-unavailable}" >&2
  echo 'Review the installed software before proceeding.' >&2
  exit 1
fi

if ! grep -Eq 'aurabubble_v15:app|api_main:app' "$OVERRIDE"; then
  echo "Unknown API entrypoint in $OVERRIDE. No changes were made." >&2
  exit 1
fi

# Confirm the maintenance permission prerequisites before modifying the Pi.
bash "$SOURCE/scripts/setup_maintenance.sh" --check

# These tests cover GPIO semantics, on-disk persistence, and stereo isolation.
(cd "$SOURCE" && "$BACKEND/.venv/bin/python" -m unittest discover -s tests -p 'test_*.py' -q)
python3 -m compileall -q "$SOURCE/backend"

if [[ "$ACTION" == '--check' ]]; then
  echo 'CHECK PASSED: source files, tests, and installed build dependencies found.'
  echo 'The installer will back up the active source, build the UI, and restart the API.'
  exit 0
fi

# Audio must not be playing loudly while the API and PCM stream restart.
sudo -v
BACKUP="$BASE/backups/source-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$BACKUP/files"
: > "$BACKUP/manifest.tsv"
cp -a "$FRONTEND/dist" "$BACKUP/dist"
sudo cp -a "$OVERRIDE" "$BACKUP/override.conf"

# Preserve previous root-owned maintenance configuration for an exact rollback.
# Record each path explicitly: rollback may remove only these known assets.
: > "$BACKUP/maintenance-root.tsv"
for asset in \
  /etc/systemd/system/aurabubble-maintenance-shutdown.service \
  /etc/systemd/system/aurabubble-maintenance-restart.service \
  /etc/sudoers.d/aurabubble-maintenance; do
  filename="$(basename "$asset")"
  if sudo test -f "$asset"; then
    printf 'existing\t%s\n' "$asset" >> "$BACKUP/maintenance-root.tsv"
    sudo cp -a "$asset" "$BACKUP/$filename"
  else
    printf 'new\t%s\n' "$asset" >> "$BACKUP/maintenance-root.tsv"
  fi
done

restore_backup() {
  trap - ERR
  echo 'Deployment failed: restoring the previous source and service.' >&2
  bash "$SOURCE/scripts/rollback.sh" "$BACKUP" || {
    echo "Automatic rollback failed; inspect $BACKUP" >&2
    exit 1
  }
}
trap restore_backup ERR

copy_with_backup() {
  local relative="$1"
  local target="$BASE/$relative"
  local origin="$SOURCE/$relative"

  if [[ -e "$target" ]]; then
    printf 'existing\t%s\n' "$relative" >> "$BACKUP/manifest.tsv"
    mkdir -p "$BACKUP/files/$(dirname "$relative")"
    cp -a "$target" "$BACKUP/files/$relative"
  else
    printf 'new\t%s\n' "$relative" >> "$BACKUP/manifest.tsv"
  fi

  mkdir -p "$(dirname "$target")"
  cp -a "$origin" "$target"
}

# Keep the installed state files in their existing location; code and data are
# independent, and the old data directory is never deleted during the update.
if [[ ! -e "$BACKEND/data" ]]; then
  if [[ -d "$BACKEND/v12_data" ]]; then
    ln -s v12_data "$BACKEND/data"
    echo 'data_symlink' > "$BACKUP/data-layout"
  else
    mkdir -p "$BACKEND/data"
    echo 'data_directory' > "$BACKUP/data-layout"
  fi
fi

# Copy the existing configuration to the final, stable file names once.
# The previous files are retained so that rolling back remains possible.
while read -r former current; do
  [[ -n "$former" ]] || continue
  if [[ -f "$BACKEND/data/$former" && ! -e "$BACKEND/data/$current" ]]; then
    cp -a "$BACKEND/data/$former" "$BACKEND/data/$current"
  fi
done <<'CONFIG_FILES'
custom_v152.json custom.json
smart_v153.json smart.json
routing_v155.json routing.json
runtime_v156.json runtime.json
contacts_v156.json contacts.json
v14_state.json device_state.json
CONFIG_FILES

for source_file in "$SOURCE"/backend/*.py "$SOURCE"/frontend/src/*.css \
                   "$SOURCE"/frontend/src/*.jsx "$SOURCE"/frontend/src/*.js \
                   "$SOURCE"/frontend/public/*; do
  [[ -f "$source_file" ]] || continue
  copy_with_backup "${source_file#"$SOURCE"/}"
done

# Copy the nested React components and hooks, preserving their subdirectories.
while IFS= read -r -d '' source_file; do
  copy_with_backup "${source_file#"$SOURCE"/}"
done < <(find "$SOURCE/frontend/src" -mindepth 2 -type f -print0)

copy_with_backup 'frontend/package.json'
copy_with_backup 'frontend/vite.config.js'
copy_with_backup 'frontend/index.html'

# Fail before changing systemd if the new UI does not compile on the Pi.
(cd "$FRONTEND" && npm run build)
[[ -f "$FRONTEND/dist/index.html" ]]
"$BACKEND/.venv/bin/python" -m compileall -q "$BACKEND"

# Grant only the two fixed administrator maintenance operations.
bash "$SOURCE/scripts/setup_maintenance.sh" --install

# The service already runs as its original user; only the module name changes.
sed 's/aurabubble_v15:app/api_main:app/g' "$BACKUP/override.conf" > "$BACKUP/override.new"
sudo install -o root -g root -m 0644 "$BACKUP/override.new" "$OVERRIDE"
sudo systemctl daemon-reload
# The first corrected boot migrates ambiguous legacy sound settings. Snapshot
# the relevant JSON files while the old application is stopped so rollback
# can restore the exact previous configuration, not only the program files.
# A dependent HTTPS gateway is stopped with the API; restore it after startup.
ADMIN_SERVICE=aurabubble-admin-v152.service
if systemctl is-active --quiet "$ADMIN_SERVICE" || systemctl is-enabled --quiet "$ADMIN_SERVICE"; then
  touch "$BACKUP/restore-admin-gateway"
fi
sudo systemctl stop "$SERVICE"
mkdir -p "$BACKUP/runtime-data"
: > "$BACKUP/runtime-data.tsv"
for filename in state.json custom.json smart.json runtime.json device_state.json \
                soundscapes.json disturbance.json leds.json routing.json contacts.json; do
  if [[ -f "$BACKEND/data/$filename" ]]; then
    cp -a "$BACKEND/data/$filename" "$BACKUP/runtime-data/$filename"
    printf 'existing\t%s\n' "$filename" >> "$BACKUP/runtime-data.tsv"
  else
    printf 'new\t%s\n' "$filename" >> "$BACKUP/runtime-data.tsv"
  fi
done
sudo systemctl start "$SERVICE"

healthy=0
for _ in {1..20}; do
  if curl -fsS --max-time 3 http://127.0.0.1:8000/api/v14/health \
    | grep -q '"integration":"direct-anc-calibration-release"'; then
    healthy=1
    break
  fi
  sleep 1
done
[[ "$healthy" -eq 1 ]] || {
  echo 'The updated API failed its health check.' >&2
  false
}

if [[ -f "$BACKUP/restore-admin-gateway" ]]; then
  sudo systemctl start "$ADMIN_SERVICE"
  admin_healthy=0
  for _ in {1..15}; do
    if curl -kfSs --max-time 3 https://127.0.0.1:8445/app/ >/dev/null; then
      admin_healthy=1
      break
    fi
    sleep 1
  done
  [[ "$admin_healthy" -eq 1 ]] || {
    echo 'The administrator HTTPS gateway did not recover.' >&2
    false
  }
fi

# Retire the previous release's one-off maintenance code after the new
# API has passed its health check. Back it up for a potential rollback.
LEGACY_MAINTENANCE_KEY="$BACKEND/data/maintenance_key"
if [[ -f "$LEGACY_MAINTENANCE_KEY" && ! -L "$LEGACY_MAINTENANCE_KEY" ]]; then
  cp -a "$LEGACY_MAINTENANCE_KEY" "$BACKUP/legacy-maintenance-key"
  rm -f -- "$LEGACY_MAINTENANCE_KEY"
fi

trap - ERR
printf '%s\n' "$BACKUP" > "$BASE/.source-last-backup"
echo "SUCCESS: consolidated AuraBubble source installed. Backup: $BACKUP"
echo 'User app: https://10.3.141.1:8443/app/ (when HTTPS is configured)'
echo 'Administrator: https://10.3.141.1:8445/ (when the gateway is enabled)'
