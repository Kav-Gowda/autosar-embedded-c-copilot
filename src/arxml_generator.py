"""
ARXML generator.

Turns a `ComponentSpec` into AUTOSAR 4.x ARXML: port interfaces, application
primitive data types, an application SW component type with P/R ports, and an
internal behavior holding runnables and their RTE events and data-access
points. References between elements are emitted as fully-qualified AUTOSAR
paths (e.g. /Demo/PortInterfaces/BatteryVoltage_IF) with the correct DEST
attribute, so the output resolves internally and looks like real ARXML.

Schema scope: this emits a well-formed, internally-consistent *subset* of the
AUTOSAR System Template. Full XSD validation requires the official AUTOSAR
schema (free from autosar.org); see arxml_validator.validate_against_xsd.
"""
from __future__ import annotations

from lxml import etree

from .arxml_model import ComponentSpec, Interface, Runnable

AUTOSAR_NS = "http://autosar.org/schema/r4.0"
XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"
SCHEMA = "AUTOSAR_00050.xsd"
NSMAP = {None: AUTOSAR_NS, "xsi": XSI_NS}


def _e(parent, tag, text=None):
    el = etree.SubElement(parent, f"{{{AUTOSAR_NS}}}{tag}")
    if text is not None:
        el.text = str(text)
    return el


def _ref(parent, tag, dest, path):
    el = _e(parent, tag, path)
    el.set("DEST", dest)
    return el


class ArxmlGenerator:
    def __init__(self, spec: ComponentSpec):
        self.spec = spec
        self.pkg = spec.package

    # -- path helpers -----------------------------------------------------
    def _itf_path(self, name: str) -> str:
        return f"/{self.pkg}/PortInterfaces/{name}"

    def _type_path(self, name: str) -> str:
        return f"/{self.pkg}/DataTypes/{name}"

    def _comp_path(self) -> str:
        return f"/{self.pkg}/ComponentTypes/{self.spec.name}"

    def _ib_path(self) -> str:
        return f"{self._comp_path()}/{self.spec.name}_IB"

    # -- top-level build --------------------------------------------------
    def build_tree(self) -> etree._Element:
        root = etree.Element(f"{{{AUTOSAR_NS}}}AUTOSAR", nsmap=NSMAP)
        root.set(f"{{{XSI_NS}}}schemaLocation", f"{AUTOSAR_NS} {SCHEMA}")
        pkgs = _e(root, "AR-PACKAGES")
        top = _e(pkgs, "AR-PACKAGE")
        _e(top, "SHORT-NAME", self.pkg)
        sub = _e(top, "AR-PACKAGES")

        self._build_interfaces(sub)
        self._build_datatypes(sub)
        self._build_component(sub)
        return root

    def to_string(self) -> str:
        tree = self.build_tree()
        return etree.tostring(tree, pretty_print=True,
                              xml_declaration=True, encoding="UTF-8").decode("utf-8")

    # -- interfaces -------------------------------------------------------
    def _build_interfaces(self, parent) -> None:
        pkg = _e(parent, "AR-PACKAGE")
        _e(pkg, "SHORT-NAME", "PortInterfaces")
        elements = _e(pkg, "ELEMENTS")
        for itf in self.spec.interfaces:
            if itf.kind == "sender-receiver":
                self._sr_interface(elements, itf)
            else:
                self._cs_interface(elements, itf)

    def _sr_interface(self, parent, itf: Interface) -> None:
        node = _e(parent, "SENDER-RECEIVER-INTERFACE")
        _e(node, "SHORT-NAME", itf.name)
        _e(node, "IS-SERVICE", "false")
        de = _e(node, "DATA-ELEMENTS")
        for elem in itf.elements:
            vdp = _e(de, "VARIABLE-DATA-PROTOTYPE")
            _e(vdp, "SHORT-NAME", elem.name)
            _ref(vdp, "TYPE-TREF", "APPLICATION-PRIMITIVE-DATA-TYPE",
                 self._type_path(elem.type))

    def _cs_interface(self, parent, itf: Interface) -> None:
        node = _e(parent, "CLIENT-SERVER-INTERFACE")
        _e(node, "SHORT-NAME", itf.name)
        _e(node, "IS-SERVICE", "false")
        ops = _e(node, "OPERATIONS")
        for op in itf.operations:
            cso = _e(ops, "CLIENT-SERVER-OPERATION")
            _e(cso, "SHORT-NAME", op.name)
            args = _e(cso, "ARGUMENTS")
            for a in op.arguments:
                adp = _e(args, "ARGUMENT-DATA-PROTOTYPE")
                _e(adp, "SHORT-NAME", a.name)
                _ref(adp, "TYPE-TREF", "APPLICATION-PRIMITIVE-DATA-TYPE",
                     self._type_path(a.type))
                _e(adp, "DIRECTION", a.direction.upper())

    # -- data types -------------------------------------------------------
    def _build_datatypes(self, parent) -> None:
        pkg = _e(parent, "AR-PACKAGE")
        _e(pkg, "SHORT-NAME", "DataTypes")
        elements = _e(pkg, "ELEMENTS")
        for t in self.spec.data_types():
            dt = _e(elements, "APPLICATION-PRIMITIVE-DATA-TYPE")
            _e(dt, "SHORT-NAME", t)
            _e(dt, "CATEGORY", "VALUE")

    # -- component + behavior --------------------------------------------
    def _build_component(self, parent) -> None:
        pkg = _e(parent, "AR-PACKAGE")
        _e(pkg, "SHORT-NAME", "ComponentTypes")
        elements = _e(pkg, "ELEMENTS")

        tag = {
            "application": "APPLICATION-SW-COMPONENT-TYPE",
            "sensor-actuator": "SENSOR-ACTUATOR-SW-COMPONENT-TYPE",
            "service": "SERVICE-SW-COMPONENT-TYPE",
        }.get(self.spec.component_kind, "APPLICATION-SW-COMPONENT-TYPE")

        comp = _e(elements, tag)
        _e(comp, "SHORT-NAME", self.spec.name)
        ports = _e(comp, "PORTS")
        for p in self.spec.ports:
            itf = self.spec.interface(p.interface)
            dest = ("SENDER-RECEIVER-INTERFACE"
                    if itf.kind == "sender-receiver" else "CLIENT-SERVER-INTERFACE")
            if p.direction == "p":
                pp = _e(ports, "P-PORT-PROTOTYPE")
                _e(pp, "SHORT-NAME", p.name)
                _ref(pp, "PROVIDED-INTERFACE-TREF", dest, self._itf_path(p.interface))
            else:
                rp = _e(ports, "R-PORT-PROTOTYPE")
                _e(rp, "SHORT-NAME", p.name)
                _ref(rp, "REQUIRED-INTERFACE-TREF", dest, self._itf_path(p.interface))

        self._build_internal_behavior(comp)

    def _build_internal_behavior(self, comp) -> None:
        ibs = _e(comp, "INTERNAL-BEHAVIORS")
        ib = _e(ibs, "SWC-INTERNAL-BEHAVIOR")
        _e(ib, "SHORT-NAME", f"{self.spec.name}_IB")

        events = _e(ib, "EVENTS")
        runnables_el = _e(ib, "RUNNABLES")
        for r in self.spec.runnables:
            self._build_event(events, r)
            self._build_runnable(runnables_el, r)

    def _build_event(self, parent, r: Runnable) -> None:
        start_ref = f"{self._ib_path()}/{r.name}"
        if r.event == "timing":
            ev = _e(parent, "TIMING-EVENT")
            _e(ev, "SHORT-NAME", f"{r.name}_Ev")
            _ref(ev, "START-ON-EVENT-REF", "RUNNABLE-ENTITY", start_ref)
            _e(ev, "PERIOD", r.period if r.period is not None else 0.01)
        elif r.event == "init":
            ev = _e(parent, "INIT-EVENT")
            _e(ev, "SHORT-NAME", f"{r.name}_Ev")
            _ref(ev, "START-ON-EVENT-REF", "RUNNABLE-ENTITY", start_ref)
        elif r.event == "data-received":
            ev = _e(parent, "DATA-RECEIVED-EVENT")
            _e(ev, "SHORT-NAME", f"{r.name}_Ev")
            _ref(ev, "START-ON-EVENT-REF", "RUNNABLE-ENTITY", start_ref)
            if r.trigger_port and r.trigger_target:
                iref = _e(ev, "DATA-IREF")
                _ref(iref, "CONTEXT-R-PORT-REF", "R-PORT-PROTOTYPE",
                     f"{self._comp_path()}/{r.trigger_port}")
                _ref(iref, "TARGET-DATA-ELEMENT-REF", "VARIABLE-DATA-PROTOTYPE",
                     f"{self._itf_path(self.spec.port(r.trigger_port).interface)}/{r.trigger_target}")
        elif r.event == "operation-invoked":
            ev = _e(parent, "OPERATION-INVOKED-EVENT")
            _e(ev, "SHORT-NAME", f"{r.name}_Ev")
            _ref(ev, "START-ON-EVENT-REF", "RUNNABLE-ENTITY", start_ref)
            if r.trigger_port and r.trigger_target:
                iref = _e(ev, "OPERATION-IREF")
                _ref(iref, "CONTEXT-P-PORT-REF", "P-PORT-PROTOTYPE",
                     f"{self._comp_path()}/{r.trigger_port}")
                _ref(iref, "TARGET-PROVIDED-OPERATION-REF", "CLIENT-SERVER-OPERATION",
                     f"{self._itf_path(self.spec.port(r.trigger_port).interface)}/{r.trigger_target}")

    def _build_runnable(self, parent, r: Runnable) -> None:
        re = _e(parent, "RUNNABLE-ENTITY")
        _e(re, "SHORT-NAME", r.name)
        _e(re, "CAN-BE-INVOKED-CONCURRENTLY", "false")
        _e(re, "SYMBOL", r.name)

        reads, writes = [], []
        for port_name in r.accesses:
            port = self.spec.port(port_name)
            itf = self.spec.interface(port.interface)
            for elem in itf.elements:
                (reads if port.direction == "r" else writes).append((port, elem))

        if reads:
            dra = _e(re, "DATA-RECEIVE-POINT-BY-ARGUMENTS")
            for port, elem in reads:
                self._variable_access(dra, port, elem, "REQUIRED")
        if writes:
            dsp = _e(re, "DATA-SEND-POINTS")
            for port, elem in writes:
                self._variable_access(dsp, port, elem, "PROVIDED")

    def _variable_access(self, parent, port, elem, port_kind: str) -> None:
        va = _e(parent, "VARIABLE-ACCESS")
        _e(va, "SHORT-NAME", f"{port.name}_{elem.name}")
        acc = _e(va, "ACCESSED-VARIABLE")
        iref = _e(acc, "AUTOSAR-VARIABLE-IREF")
        port_dest = "R-PORT-PROTOTYPE" if port_kind == "REQUIRED" else "P-PORT-PROTOTYPE"
        _ref(iref, "PORT-PROTOTYPE-REF", port_dest,
             f"{self._comp_path()}/{port.name}")
        _ref(iref, "TARGET-DATA-PROTOTYPE-REF", "VARIABLE-DATA-PROTOTYPE",
             f"{self._itf_path(port.interface)}/{elem.name}")


def generate_arxml(spec: ComponentSpec) -> str:
    return ArxmlGenerator(spec).to_string()
