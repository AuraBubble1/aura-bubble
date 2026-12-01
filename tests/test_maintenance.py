"""Regression tests for fixed maintenance actions and password revalidation."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from device_power import (  # noqa: E402
    DeviceMaintenance, MaintenanceAuthorizationError, MaintenanceUnavailableError,
)
from settings_store import DemoSessions  # noqa: E402


class DeviceMaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.commands = []

        def successful_runner(command, **kwargs):
            self.commands.append(command)
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        self.service = DeviceMaintenance(successful_runner)

    def test_shutdown_uses_a_fixed_unit(self):
        result = self.service.request("shutdown")
        self.assertEqual(result, {"accepted": True, "action": "shutdown"})
        self.assertEqual(self.commands, [[
            "/usr/bin/sudo", "-n", "/usr/bin/systemctl", "start", "--no-block",
            "aurabubble-maintenance-shutdown.service",
        ]])

    def test_restart_uses_the_application_unit(self):
        self.service.request("restart")
        self.assertEqual(self.commands[0][-1], "aurabubble-maintenance-restart.service")

    def test_rejects_unknown_action_without_dispatch(self):
        for invalid in ("reboot", "poweroff", "restart;echo unsafe", ""):
            with self.subTest(action=invalid):
                with self.assertRaises(MaintenanceAuthorizationError):
                    self.service.request(invalid)
        self.assertEqual(self.commands, [])

    def test_failed_sudo_does_not_claim_success(self):
        failure = DeviceMaintenance(
            lambda _command, **_kwargs: SimpleNamespace(returncode=1, stderr="denied"),
        )
        with self.assertRaises(MaintenanceUnavailableError):
            failure.request("restart")

    def test_missing_command_does_not_claim_success(self):
        def missing_command(_command, **_kwargs):
            raise OSError('systemctl unavailable')
        failure = DeviceMaintenance(missing_command)
        with self.assertRaises(MaintenanceUnavailableError):
            failure.request("shutdown")


class AdminReauthenticationTests(unittest.TestCase):
    def setUp(self):
        self.sessions = DemoSessions()

    def test_correct_password_and_session(self):
        self.sessions.verify_password('fish', 'test-client')
        cookie = self.sessions.login('fish', 'test-client')
        self.assertTrue(self.sessions.valid(cookie))

    def test_wrong_password_is_rejected(self):
        with self.assertRaisesRegex(PermissionError, 'Incorrect password'):
            self.sessions.verify_password('not-fish', 'test-client')

    def test_limiter_is_shared_by_login_and_confirmation(self):
        for _ in range(5):
            with self.assertRaises(PermissionError):
                self.sessions.verify_password('wrong', 'test-client')
        with self.assertRaisesRegex(PermissionError, 'Too many attempts'):
            self.sessions.login('fish', 'test-client')
        with self.assertRaisesRegex(PermissionError, 'Too many attempts'):
            self.sessions.verify_password('fish', 'test-client')


if __name__ == "__main__":
    unittest.main()
