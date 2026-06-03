"""
A small, human-friendly model of an AUTOSAR software component.

This is the intermediate representation the copilot works with. A natural-
language request (or a YAML file) is turned into a `ComponentSpec`; the
generator turns that into ARXML; the parser turns ARXML back into one. Keeping
a clean IR in the middle is what lets the LLM stay out of the business of
emitting raw XML by hand (which it does badly) while still "authoring" configs.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

import yaml

# AUTOSAR platform base types we support, mapped to C types for stub generation.
TYPE_MAP = {
    "boolean": "boolean",
    "uint8": "uint8", "uint16": "uint16", "uint32": "uint32",
    "sint8": "sint8", "sint16": "sint16", "sint32": "sint32",
    "float32": "float32", "float64": "float64",
    # convenience aliases
    "float": "float32", "double": "float64", "int": "sint32", "bool": "boolean",
}

C_TYPE_MAP = {
    "boolean": "boolean", "uint8": "uint8", "uint16": "uint16",
    "uint32": "uint32", "sint8": "sint8", "sint16": "sint16",
    "sint32": "sint32", "float32": "float32", "float64": "float64",
}


def norm_type(t: str) -> str:
    key = t.strip()
    if key not in TYPE_MAP:
        raise ValueError(f"unsupported data type '{t}'. "
                         f"Supported: {sorted(set(TYPE_MAP))}")
    return TYPE_MAP[key]


@dataclass
class DataElement:
    name: str
    type: str  # normalized AUTOSAR base type


@dataclass
class Argument:
    name: str
    type: str
    direction: Literal["in", "out", "inout"] = "in"


@dataclass
class Operation:
    name: str
    arguments: list[Argument] = field(default_factory=list)


@dataclass
class Interface:
    name: str
    kind: Literal["sender-receiver", "client-server"]
    elements: list[DataElement] = field(default_factory=list)   # SR
    operations: list[Operation] = field(default_factory=list)   # CS


@dataclass
class Port:
    name: str
    interface: str                     # interface short-name
    direction: Literal["p", "r"]       # provided / required


@dataclass
class Runnable:
    name: str
    event: Literal["init", "timing", "data-received", "operation-invoked"] = "timing"
    period: float | None = None        # for timing events, seconds
    accesses: list[str] = field(default_factory=list)  # port names read/written
    trigger_port: str | None = None    # for data-received / operation-invoked
    trigger_target: str | None = None  # element or operation name


@dataclass
class ComponentSpec:
    package: str
    name: str
    component_kind: Literal["application", "sensor-actuator", "service"] = "application"
    interfaces: list[Interface] = field(default_factory=list)
    ports: list[Port] = field(default_factory=list)
    runnables: list[Runnable] = field(default_factory=list)

    # -- lookups ----------------------------------------------------------
    def interface(self, name: str) -> Interface:
        for i in self.interfaces:
            if i.name == name:
                return i
        raise KeyError(f"interface '{name}' not defined")

    def port(self, name: str) -> Port:
        for p in self.ports:
            if p.name == name:
                return p
        raise KeyError(f"port '{name}' not defined")

    def data_types(self) -> list[str]:
        """All distinct base types used anywhere in the spec."""
        seen: set[str] = set()
        for itf in self.interfaces:
            for e in itf.elements:
                seen.add(e.type)
            for op in itf.operations:
                for a in op.arguments:
                    seen.add(a.type)
        return sorted(seen)

    # -- loaders ----------------------------------------------------------
    @classmethod
    def from_dict(cls, d: dict) -> "ComponentSpec":
        comp = d.get("component", {})
        interfaces = []
        for itf in d.get("interfaces", []):
            elements = [DataElement(e["name"], norm_type(e["type"]))
                        for e in itf.get("elements", [])]
            operations = []
            for op in itf.get("operations", []):
                args = [Argument(a["name"], norm_type(a["type"]),
                                 a.get("direction", "in"))
                        for a in op.get("args", op.get("arguments", []))]
                operations.append(Operation(op["name"], args))
            interfaces.append(Interface(
                name=itf["name"], kind=itf["kind"],
                elements=elements, operations=operations))
        ports = [Port(p["name"], p["interface"], p["direction"])
                 for p in d.get("ports", [])]
        runnables = []
        for r in d.get("runnables", []):
            ev = r.get("event")
            if ev is None:
                evs = r.get("events", ["timing"])
                ev = evs[0] if evs else "timing"
            runnables.append(Runnable(
                name=r["name"], event=ev, period=r.get("period"),
                accesses=r.get("accesses", []),
                trigger_port=r.get("trigger_port"),
                trigger_target=r.get("trigger_target")))
        return cls(
            package=d.get("package", "Demo"),
            name=comp.get("name", d.get("name", "MyComponent")),
            component_kind=comp.get("type", comp.get("kind", "application")),
            interfaces=interfaces, ports=ports, runnables=runnables)

    @classmethod
    def from_yaml(cls, text: str) -> "ComponentSpec":
        return cls.from_dict(yaml.safe_load(text))

    @classmethod
    def from_yaml_file(cls, path: str) -> "ComponentSpec":
        with open(path) as f:
            return cls.from_yaml(f.read())
