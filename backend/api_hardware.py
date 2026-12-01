"""Register the physical GPIO panel with the shared device application.

The active GPIOPanelController is installed by api_main after this module is
imported. Its worker owns BCM 17/27/22/23 and reads the optocoupler on BCM 24.
The legacy ultrasonic sensor and shutdown-on-contact behavior are not used.
"""

from __future__ import annotations

import os

import api_admin_modes as prior
from gpio_base import PINOUT

app = prior.app
GPIO_ENABLED = os.getenv("AURA_GPIO_ENABLED", "0") == "1"

# Assigned exactly once by the composition root before FastAPI startup.
gpio = None


@app.on_event("startup")
def start_gpio_panel():
    if gpio is not None:
        gpio.start()


@app.on_event("shutdown")
def stop_gpio_panel():
    if gpio is not None:
        gpio.stop()


@app.get("/api/v13/gpio")
def gpio_status():
    return gpio.status() if gpio is not None else {"enabled": False, "available": False}


@app.get("/api/v13/pinout")
def gpio_pinout():
    return {
        "numbering": "BCM",
        "connections": PINOUT,
        "warning": "Use 3.3 V GPIO and current-limited optocoupler inputs.",
    }


@app.get("/api/v13/health")
def gpio_health():
    return {
        "installed": True,
        "gpio": gpio_status(),
        "anc_measured": False,
    }
