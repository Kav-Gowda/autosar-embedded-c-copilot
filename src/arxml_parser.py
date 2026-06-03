"""
ARXML parser.

Reads an ARXML file/string and extracts a structured summary plus a plain-
language description. This is what powers the copilot's "explain this config"
capability: rather than letting the LLM read raw XML (token-heavy and error-
prone), we extract the salient facts deterministically and let the model
narrate them.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from lxml import etree

AUTOSAR_NS = "http://autosar.org/schema/r4.0"


def _ns(tag: str) -> str:
    return f"{{{AUTOSAR_NS}}}{tag}"


def _short_name(el) -> str:
    sn = el.find(_ns("SHORT-NAME"))
    return sn.text if sn is not None else "<unnamed>"


@dataclass
class ArxmlSummary:
    package: str = ""
    sr_interfaces: list[dict] = field(default_factory=list)
    cs_interfaces: list[dict] = field(default_factory=list)
    data_types: list[str] = field(default_factory=list)
    components: list[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "package": self.package,
            "sender_receiver_interfaces": self.sr_interfaces,
            "client_server_interfaces": self.cs_interfaces,
            "data_types": self.data_types,
            "components": self.components,
        }


class ArxmlParser:
    def __init__(self, root: etree._Element):
        self.root = root

    @classmethod
    def from_string(cls, text: str) -> "ArxmlParser":
        return cls(etree.fromstring(text.encode("utf-8")))

    @classmethod
    def from_file(cls, path: str) -> "ArxmlParser":
        return cls(etree.parse(path).getroot())

    def summarize(self) -> ArxmlSummary:
        s = ArxmlSummary()
        top = self.root.find(f"{_ns('AR-PACKAGES')}/{_ns('AR-PACKAGE')}")
        if top is not None:
            s.package = _short_name(top)

        for sr in self.root.iter(_ns("SENDER-RECEIVER-INTERFACE")):
            elems = [{"name": _short_name(v),
                      "type": _tref_leaf(v.find(_ns("TYPE-TREF")))}
                     for v in sr.iter(_ns("VARIABLE-DATA-PROTOTYPE"))]
            s.sr_interfaces.append({"name": _short_name(sr), "elements": elems})

        for cs in self.root.iter(_ns("CLIENT-SERVER-INTERFACE")):
            ops = []
            for op in cs.iter(_ns("CLIENT-SERVER-OPERATION")):
                args = [{"name": _short_name(a),
                         "type": _tref_leaf(a.find(_ns("TYPE-TREF"))),
                         "direction": (a.find(_ns("DIRECTION")).text
                                       if a.find(_ns("DIRECTION")) is not None else "")}
                        for a in op.iter(_ns("ARGUMENT-DATA-PROTOTYPE"))]
                ops.append({"name": _short_name(op), "arguments": args})
            s.cs_interfaces.append({"name": _short_name(cs), "operations": ops})

        s.data_types = [_short_name(t)
                        for t in self.root.iter(_ns("APPLICATION-PRIMITIVE-DATA-TYPE"))]

        for tag in ("APPLICATION-SW-COMPONENT-TYPE",
                    "SENSOR-ACTUATOR-SW-COMPONENT-TYPE",
                    "SERVICE-SW-COMPONENT-TYPE"):
            for comp in self.root.iter(_ns(tag)):
                ports = []
                for pp in comp.iter(_ns("P-PORT-PROTOTYPE")):
                    ports.append({"name": _short_name(pp), "direction": "provided",
                                  "interface": _tref_leaf(pp.find(_ns("PROVIDED-INTERFACE-TREF")))})
                for rp in comp.iter(_ns("R-PORT-PROTOTYPE")):
                    ports.append({"name": _short_name(rp), "direction": "required",
                                  "interface": _tref_leaf(rp.find(_ns("REQUIRED-INTERFACE-TREF")))})
                runnables = [_short_name(r) for r in comp.iter(_ns("RUNNABLE-ENTITY"))]
                events = []
                for ev_tag in ("TIMING-EVENT", "INIT-EVENT",
                               "DATA-RECEIVED-EVENT", "OPERATION-INVOKED-EVENT"):
                    for ev in comp.iter(_ns(ev_tag)):
                        events.append({"name": _short_name(ev),
                                       "kind": ev_tag.replace("-EVENT", "").lower()})
                s.components.append({
                    "name": _short_name(comp), "kind": tag.replace("-SW-COMPONENT-TYPE", "").lower(),
                    "ports": ports, "runnables": runnables, "events": events})
        return s

    def describe(self) -> str:
        """A human-readable narration of the config (no LLM needed)."""
        s = self.summarize()
        lines = [f"AUTOSAR package '{s.package}':"]
        for comp in s.components:
            prov = [p["name"] for p in comp["ports"] if p["direction"] == "provided"]
            req = [p["name"] for p in comp["ports"] if p["direction"] == "required"]
            lines.append(
                f"- Component '{comp['name']}' ({comp['kind']}) with "
                f"{len(comp['ports'])} ports "
                f"(provides: {', '.join(prov) or 'none'}; "
                f"requires: {', '.join(req) or 'none'}) and "
                f"{len(comp['runnables'])} runnable(s): "
                f"{', '.join(comp['runnables']) or 'none'}.")
        lines.append(
            f"- {len(s.sr_interfaces)} sender-receiver and "
            f"{len(s.cs_interfaces)} client-server interface(s); "
            f"data types: {', '.join(s.data_types) or 'none'}.")
        return "\n".join(lines)


def _tref_leaf(ref_el) -> str:
    if ref_el is None or not ref_el.text:
        return ""
    return ref_el.text.rstrip("/").split("/")[-1]
