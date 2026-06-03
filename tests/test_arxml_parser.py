from src.arxml_generator import generate_arxml
from src.arxml_parser import ArxmlParser


def test_roundtrip_summary(battery_spec):
    xml = generate_arxml(battery_spec)
    summary = ArxmlParser.from_string(xml).summarize()
    assert summary.package == "Powertrain"
    assert len(summary.components) == 1
    comp = summary.components[0]
    assert comp["name"] == "BatteryMonitor"
    # 3 ports defined in the example
    assert len(comp["ports"]) == 3
    assert set(comp["runnables"]) == {
        "BatteryMonitor_Init", "BatteryMonitor_10ms", "BatteryMonitor_ReadDtc"}


def test_interfaces_extracted(battery_spec):
    xml = generate_arxml(battery_spec)
    s = ArxmlParser.from_string(xml).summarize()
    assert len(s.sr_interfaces) == 2
    assert len(s.cs_interfaces) == 1
    assert s.cs_interfaces[0]["operations"][0]["name"] == "ReadDtc"


def test_describe_is_plain_language(battery_spec):
    xml = generate_arxml(battery_spec)
    text = ArxmlParser.from_string(xml).describe()
    assert "BatteryMonitor" in text
    assert "runnable" in text.lower()
    assert "Powertrain" in text


def test_event_kinds_detected(battery_spec):
    xml = generate_arxml(battery_spec)
    comp = ArxmlParser.from_string(xml).summarize().components[0]
    kinds = {e["kind"] for e in comp["events"]}
    assert "timing" in kinds
    assert "init" in kinds
    assert "operation-invoked" in kinds
