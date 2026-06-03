import os
import shutil
import subprocess
import tempfile

import pytest

from src.arxml_model import ComponentSpec
from src.misra_checker import check_source, cppcheck_available
from src.stub_generator import generate_stubs


def _strip_include(source: str) -> str:
    return "\n".join(l for l in source.splitlines()
                     if not l.strip().startswith("#include"))


def test_stub_structure(battery_spec):
    g = generate_stubs(battery_spec)
    assert g.header_name == "Rte_BatteryMonitor.h"
    assert g.source_name == "BatteryMonitor.c"
    # server runnable should have the operation signature
    assert "Std_ReturnType BatteryMonitor_ReadDtc(" in g.source
    # timing runnable uses Rte_Read / Rte_Write
    assert "Rte_Read_VoltageIn_Voltage" in g.source
    assert "Rte_Write_StatusOut_StateOfCharge" in g.source


@pytest.mark.skipif(not shutil.which("gcc"), reason="gcc not installed")
def test_stubs_compile_strict(battery_spec):
    g = generate_stubs(battery_spec)
    d = tempfile.mkdtemp()
    with open(os.path.join(d, g.header_name), "w") as f:
        f.write(g.header)
    src = os.path.join(d, g.source_name)
    with open(src, "w") as f:
        f.write(g.source)
    r = subprocess.run(
        ["gcc", "-std=c99", "-Wall", "-Wextra", "-Werror", "-pedantic",
         "-c", src, "-o", os.path.join(d, "out.o")],
        capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_generated_stubs_are_misra_clean(battery_spec):
    g = generate_stubs(battery_spec)
    combined = g.header + "\n" + _strip_include(g.source)
    rep = check_source(combined)
    assert rep.compliant, [f.as_dict() for f in rep.findings]


def test_only_used_types_emitted():
    # a component that uses only float32 should not typedef sint8 etc.
    spec = ComponentSpec.from_dict({
        "package": "P", "component": {"name": "C"},
        "interfaces": [{"name": "I", "kind": "sender-receiver",
                        "elements": [{"name": "v", "type": "float32"}]}],
        "ports": [{"name": "Out", "interface": "I", "direction": "p"}],
        "runnables": [{"name": "C_10ms", "event": "timing", "period": 0.01,
                       "accesses": ["Out"]}]})
    g = generate_stubs(spec)
    assert "float32" in g.header
    assert "sint8" not in g.header
    assert "sint16" not in g.header
