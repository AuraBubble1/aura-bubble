# Deployment and rollback

## Scope

The source project includes the complete Python/React program used by the
existing Raspberry Pi appliance. The deployment helper is intentionally
conservative. It does not configure or modify the hotspot, USB gadget, DHCP,
RaspAP, firewall, HTTPS certificates or power distribution.

## Safe workflow

1. Unpack the source project onto the Raspberry Pi or a review computer.
2. Review code in VS Code and run `python3 -m unittest discover -s tests`.
3. Keep USB SSH available: `ssh aura@192.168.250.2`.
4. Run `bash scripts/deploy.sh --check` as the normal user `aura`.
5. Switch off or turn down the physical amplifier before installation.
6. Run `bash scripts/deploy.sh --install` only when the check passes.
7. Confirm `/api/v14/health`, amplifier contact state, all four hardware
   buttons and both output channels before restoring normal amplifier volume.

The installer expects the known integrated API already installed on the Pi.
It checks the service entrypoint instead of guessing. The existing service
Python virtual environment and frontend npm modules are reused.

If the installed data directory is still named `backend/v12_data/`, the installer
creates `backend/data -> v12_data` so all original settings remain in place.
Saved configuration files are copied once to their final, version-neutral
names; the original files are left intact for rollback. The current systemd
`aurabubble-api` entrypoint changes to `api_main:app` only after the frontend
build succeeds.

## Rollback

If the installer fails, it runs rollback automatically. To restore the last
successful source backup from the extracted project root:

```bash
bash scripts/rollback.sh
```

The backup contains source files, compiled frontend output and the previous
systemd override. User media and configuration data are intentionally not
deleted during rollback.

## Admin and local HTTPS

The normal webapp is routed through `https://10.3.141.1:8443/app/` and the
administrator frontend through `https://10.3.141.1:8445/` **only when the
respective HTTPS services are installed and running**. Both frontends connect
to the same API instance. Do not start two copies of `api_main.py` for the two
ports: that would cause two processes to compete for ALSA and GPIO.

For new configurations, `backend/admin_gateway.py` provides the proxy for an
administrative HTTPS service. On the existing Pi, the previously installed
port-8445 gateway may already be running; preserve it until a reviewed service
migration is scheduled. Certificate trust must be configured individually
on each phone that needs microphone access.

The local prototype password is `fish`. This does **not** provide adequate
protection for an internet-exposed service.

## Obsolete files on an already installed Raspberry Pi

This source archive contains no camera or ultrasonic-sensor code. The deploy
script intentionally does **not** delete unknown files from the currently
running Raspberry Pi installation, because a failed deployment must be able
to restore its former service entrypoint. Old camera and prototype files may
therefore still be present on the device after the upgrade, although the
new application no longer imports or registers them. Review the backup
and stop the older service before deleting those files manually.

The obsolete routes are removed from the new application rather than
redirected to a placeholder worker.


### Safe maintenance from the admin web app

Open `https://10.3.141.1:8445/`, log in, and expand **Power & Maintenance**.
The normal user app does not display these actions. Select **Restart AuraBubble**
or **Shut down Raspberry Pi**, enter the existing administrator password
(`fish` on the prototype), and click **Confirm action**. No extra maintenance
key or confirmation phrase is required.

The server independently checks the active administrator session and validates
the password again, using the existing rate limiter. Only the two fixed,
root-owned systemd maintenance services can be started. A Linux shutdown
does not necessarily turn off an attached UPS.
