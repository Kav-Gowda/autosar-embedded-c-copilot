"""
Copilot tool layer.

These are the functions the LLM may call. The design keeps the model out of
the business of emitting raw ARXML or judging MISRA compliance itself: instead
it constructs a small, structured *spec* (which it is good at) and the
deterministic engines turn that into validated ARXML and clean C, or run a real
static analyzer. A `Workspace` holds the current artifacts so multi-step
requests ("now generate the C for that") work naturally.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from .arxml_generator import generate_arxml
from .arxml_model import ComponentSpec
from .arxml_parser import ArxmlParser
from .arxml_validator import validate_string
from .misra_checker import check_source
from .stub_generator import generate_stubs


@dataclass
class Workspace:
    spec: ComponentSpec | None = None
    arxml: str | None = None
    header: str | None = None
    source: str | None = None


class CopilotTools:
    def __init__(self, workspace: Workspace | None = None):
        self.ws = workspace or Workspace()

    # -- tools ------------------------------------------------------------
    def author_component(self, spec: dict | str) -> dict[str, Any]:
        """Create an AUTOSAR component from a structured spec, generate and
        validate its ARXML, and load it into the workspace."""
        try:
            if isinstance(spec, str):
                spec = json.loads(spec)
            cs = ComponentSpec.from_dict(spec)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"could not build spec: {exc}"}
        arxml = generate_arxml(cs)
        result = validate_string(arxml)
        self.ws.spec = cs
        self.ws.arxml = arxml
        return {
            "ok": result.ok,
            "component": cs.name,
            "interfaces": len(cs.interfaces),
            "ports": len(cs.ports),
            "runnables": [r.name for r in cs.runnables],
            "validation": result.as_dict(),
            "arxml_lines": len(arxml.splitlines()),
        }

    def load_arxml(self, arxml_text: str) -> dict[str, Any]:
        """Load raw ARXML text into the workspace and summarize it."""
        try:
            parser = ArxmlParser.from_string(arxml_text)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"could not parse ARXML: {exc}"}
        self.ws.arxml = arxml_text
        return {"ok": True, "summary": parser.summarize().as_dict()}

    def validate_arxml(self) -> dict[str, Any]:
        """Validate the ARXML currently in the workspace (refs, names, etc.)."""
        if not self.ws.arxml:
            return {"ok": False, "error": "no ARXML loaded; author or load one first"}
        return validate_string(self.ws.arxml).as_dict()

    def explain_arxml(self) -> dict[str, Any]:
        """Return a structured + plain-language description of the workspace ARXML."""
        if not self.ws.arxml:
            return {"ok": False, "error": "no ARXML loaded"}
        parser = ArxmlParser.from_string(self.ws.arxml)
        return {"ok": True, "description": parser.describe(),
                "summary": parser.summarize().as_dict()}

    def generate_c_stubs(self) -> dict[str, Any]:
        """Generate RTE-style C runnable stubs for the workspace component."""
        if not self.ws.spec:
            return {"ok": False,
                    "error": "no component spec in workspace; author_component first"}
        g = generate_stubs(self.ws.spec)
        self.ws.header, self.ws.source = g.header, g.source
        return {"ok": True, "header_name": g.header_name, "source_name": g.source_name,
                "source_preview": g.source, "runnable_count": len(self.ws.spec.runnables)}

    def check_misra(self, code: str | None = None) -> dict[str, Any]:
        """Run a MISRA C:2012 check on the given code, or on the last generated
        stubs if no code is supplied."""
        if not code:
            if not (self.ws.header and self.ws.source):
                return {"ok": False, "error": "no code supplied and no stubs generated"}
            code = self.ws.header + "\n" + _strip_include(self.ws.source)
        rep = check_source(code)
        return {"ok": True, **rep.as_dict()}

    # -- dispatch ---------------------------------------------------------
    def dispatch(self, name: str, arguments: dict | None = None) -> dict[str, Any]:
        arguments = arguments or {}
        if name not in TOOL_NAMES:
            return {"error": f"unknown tool '{name}'"}
        fn = getattr(self, name)
        try:
            return fn(**arguments) if arguments else fn()
        except TypeError as exc:
            return {"error": f"bad arguments for '{name}': {exc}"}
        except Exception as exc:  # noqa: BLE001
            return {"error": f"tool '{name}' failed: {exc}"}


def _strip_include(source: str) -> str:
    return "\n".join(l for l in source.splitlines() if not l.strip().startswith("#include"))


# --- tool schemas for Ollama --------------------------------------------
SPEC_DOC = (
    "A component spec object with keys: package (str), component "
    "{name, type: application|sensor-actuator|service}, interfaces "
    "[{name, kind: sender-receiver|client-server, elements:[{name,type}], "
    "operations:[{name,args:[{name,type,direction:in|out}]}]}], ports "
    "[{name, interface, direction: p|r}], runnables [{name, event: "
    "init|timing|data-received|operation-invoked, period, accesses:[port names], "
    "trigger_port, trigger_target}]. Types: boolean,uint8,uint16,uint32,"
    "sint8,sint16,sint32,float32,float64."
)

TOOL_SCHEMAS = [
    {"type": "function", "function": {
        "name": "author_component",
        "description": "Generate and validate AUTOSAR ARXML from a structured component spec. " + SPEC_DOC,
        "parameters": {"type": "object", "properties": {
            "spec": {"type": "object", "description": "the component spec object"}},
            "required": ["spec"]}}},
    {"type": "function", "function": {
        "name": "validate_arxml",
        "description": "Validate the ARXML currently in the workspace (reference resolution, naming, duplicates).",
        "parameters": {"type": "object", "properties": {}, "required": []}}},
    {"type": "function", "function": {
        "name": "explain_arxml",
        "description": "Summarize and describe the ARXML currently in the workspace in plain language.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},
    {"type": "function", "function": {
        "name": "generate_c_stubs",
        "description": "Generate RTE-style C runnable stubs for the component in the workspace.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},
    {"type": "function", "function": {
        "name": "check_misra",
        "description": "Run a MISRA C:2012 static check. Pass C code in 'code', or omit to check the last generated stubs.",
        "parameters": {"type": "object", "properties": {
            "code": {"type": "string", "description": "C source code to check"}},
            "required": []}}},
]

TOOL_NAMES = {t["function"]["name"] for t in TOOL_SCHEMAS}
