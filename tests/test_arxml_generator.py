from lxml import etree

from src.arxml_generator import generate_arxml, AUTOSAR_NS
from src.arxml_model import ComponentSpec
from src.arxml_validator import validate_string


def test_generates_wellformed_autosar(battery_spec):
    xml = generate_arxml(battery_spec)
    root = etree.fromstring(xml.encode())
    assert etree.QName(root).localname == "AUTOSAR"
    assert etree.QName(root).namespace == AUTOSAR_NS


def test_generated_arxml_validates(battery_spec):
    res = validate_string(generate_arxml(battery_spec))
    assert res.ok, res.errors
    assert res.checked_refs > 0
    assert res.defined_paths > 0


def test_all_references_resolve(wheel_spec_dict):
    spec = ComponentSpec.from_dict(wheel_spec_dict)
    res = validate_string(generate_arxml(spec))
    assert res.ok
    assert res.errors == []


def test_dangling_reference_detected(battery_spec):
    xml = generate_arxml(battery_spec)
    broken = xml.replace("/Powertrain/PortInterfaces/BatteryVoltage_IF",
                         "/Powertrain/PortInterfaces/MISSING_IF", 1)
    res = validate_string(broken)
    assert not res.ok
    assert any("dangling reference" in e for e in res.errors)


def test_illegal_short_name_detected(battery_spec):
    xml = generate_arxml(battery_spec)
    broken = xml.replace("<SHORT-NAME>BatteryMonitor</SHORT-NAME>",
                         "<SHORT-NAME>1Bad-Name</SHORT-NAME>", 1)
    res = validate_string(broken)
    assert not res.ok
    assert any("illegal SHORT-NAME" in e for e in res.errors)


def test_client_server_operation_present(battery_spec):
    xml = generate_arxml(battery_spec)
    assert "CLIENT-SERVER-INTERFACE" in xml
    assert "CLIENT-SERVER-OPERATION" in xml
    assert "OPERATION-INVOKED-EVENT" in xml


def test_unsupported_type_rejected():
    bad = {"package": "P", "component": {"name": "C"},
           "interfaces": [{"name": "I", "kind": "sender-receiver",
                           "elements": [{"name": "x", "type": "quaternion"}]}],
           "ports": [], "runnables": []}
    try:
        ComponentSpec.from_dict(bad)
        assert False, "expected ValueError"
    except ValueError as exc:
        assert "unsupported data type" in str(exc)
