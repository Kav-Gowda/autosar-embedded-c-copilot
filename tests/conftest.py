import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.arxml_model import ComponentSpec  # noqa: E402

EXAMPLE = os.path.join(os.path.dirname(__file__), "..", "examples", "battery_monitor.yaml")


@pytest.fixture
def battery_spec() -> ComponentSpec:
    return ComponentSpec.from_yaml_file(EXAMPLE)


@pytest.fixture
def wheel_spec_dict() -> dict:
    return {
        "package": "Chassis",
        "component": {"name": "WheelSpeed", "type": "application"},
        "interfaces": [
            {"name": "RawSpeed_IF", "kind": "sender-receiver",
             "elements": [{"name": "RawSpeed", "type": "float32"}]},
            {"name": "FiltSpeed_IF", "kind": "sender-receiver",
             "elements": [{"name": "FilteredSpeed", "type": "float32"}]},
        ],
        "ports": [
            {"name": "RawIn", "interface": "RawSpeed_IF", "direction": "r"},
            {"name": "FiltOut", "interface": "FiltSpeed_IF", "direction": "p"},
        ],
        "runnables": [
            {"name": "WheelSpeed_5ms", "event": "timing", "period": 0.005,
             "accesses": ["RawIn", "FiltOut"]},
        ],
    }
