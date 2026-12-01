"""Static checks that obsolete feature modules do not return to the release.

This test intentionally does not import api_main: importing the composition
root can create runtime state files and should not occur during source checks.
"""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"

REMOVED_HARDWARE_MODULES = (
    "camera_probe", "camera_worker", "camera_worker_extended",
    "proximity_worker", "proximity_worker_extended", "hc_sr04_worker",
    "sensing_services", "api_sensing", "api_presence", "api_audio_base",
)
UNSUPPORTED_API_PREFIXES = (
    "/api/camera", "/api/tracking", "/api/sensors",
    "/api/live/", "/api/lab", "/api/music/library",
)


class SourceCleanupTests(unittest.TestCase):
    def test_removed_modules_are_absent(self):
        for module in REMOVED_HARDWARE_MODULES:
            with self.subTest(module=module):
                self.assertFalse((BACKEND / f"{module}.py").exists())

    def test_imports_only_existing_internal_modules(self):
        available = {p.stem for p in BACKEND.glob("*.py")}
        for source in BACKEND.glob("*.py"):
            tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [entry.name.split(".", 1)[0] for entry in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module.split(".", 1)[0]]
                else:
                    continue
                for module in names:
                    if module.startswith(("api_", "dsp_")) or module in REMOVED_HARDWARE_MODULES:
                        with self.subTest(file=source.name, imported=module):
                            self.assertIn(module, available)

    def test_no_obsolete_endpoints_are_declared(self):
        for source in BACKEND.glob("api_*.py"):
            text = source.read_text(encoding="utf-8")
            for prefix in UNSUPPORTED_API_PREFIXES:
                # Only matching route decorators count, not documentation.
                with self.subTest(file=source.name, route=prefix):
                    pattern = r"@app\.(?:get|post|patch|delete|api_route)\(\s*['\"]" + re.escape(prefix)
                    self.assertIsNone(re.search(pattern, text))

    def test_original_complete_wordmark_is_preserved(self):
        for filename in ("aurabubble-wordmark-light.png", "aurabubble-wordmark-dark.png"):
            self.assertTrue((FRONTEND / "public" / filename).is_file())
        self.assertFalse((FRONTEND / "public" / "aurabubble-mark.png").exists())
        self.assertFalse((FRONTEND / "public" / "aurabubble-logo.png").exists())


if __name__ == "__main__":
    unittest.main()
