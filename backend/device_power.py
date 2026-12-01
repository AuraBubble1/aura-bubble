"""Run only the two explicitly permitted AuraBubble maintenance operations.

Administrator authentication and password confirmation happen in the API
route before this dispatcher is called. The dispatcher itself accepts only a
fixed operation identifier; it never constructs commands from user strings.
"""

from __future__ import annotations

import subprocess
from typing import Callable


class MaintenanceAuthorizationError(ValueError):
    """The requested operation is not among the permitted actions."""


class MaintenanceUnavailableError(RuntimeError):
    """The operating system could not queue the requested operation."""


# Only root-owned, application-specific service units may be started.
OPERATIONS = {
    "shutdown": "aurabubble-maintenance-shutdown.service",
    "restart": "aurabubble-maintenance-restart.service",
}


class DeviceMaintenance:
    """Queue a predefined maintenance action without accepting shell input."""

    def __init__(self, command_runner: Callable = subprocess.run) -> None:
        self.command_runner = command_runner

    def request(self, action: str) -> dict:
        """Queue the action; successful acceptance does not imply completion."""
        unit = OPERATIONS.get(action)
        if unit is None:
            raise MaintenanceAuthorizationError("Unknown maintenance operation.")

        command = [
            "/usr/bin/sudo", "-n", "/usr/bin/systemctl", "start", "--no-block", unit,
        ]
        try:
            result = self.command_runner(
                command, check=False, capture_output=True, text=True, timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise MaintenanceUnavailableError(
                "The maintenance service could not be contacted."
            ) from exc

        if result.returncode != 0:
            # Do not expose system command output through the web API.
            raise MaintenanceUnavailableError(
                "The maintenance operation could not be scheduled."
            )

        return {"accepted": True, "action": action}
