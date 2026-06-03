"""
ARXML validator.

Two levels of checking:

1. Structural / semantic checks done in-code with no external schema:
   - well-formed XML
   - every SHORT-NAME is a valid AUTOSAR identifier
   - every reference (*-TREF / *-REF) resolves to a defined element path
   - no duplicate SHORT-NAMEs within the same parent
   These catch the mistakes an LLM most often makes when "authoring" ARXML
   (dangling references, typo'd paths, illegal names).

2. Optional full XSD validation against the official AUTOSAR schema. The
   schema is a free download from autosar.org but is not redistributed here;
   drop the .xsd in and pass its path to validate_against_xsd().
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from lxml import etree

AUTOSAR_NS = "http://autosar.org/schema/r4.0"
# AUTOSAR short-names: C-identifier-like, must start with a letter.
SHORT_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,127}$")
REF_TAG_RE = re.compile(r"-T?REF$")


def _ns(tag: str) -> str:
    return f"{{{AUTOSAR_NS}}}{tag}"


@dataclass
class ValidationResult:
    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    defined_paths: int = 0
    checked_refs: int = 0

    def as_dict(self) -> dict:
        return {"ok": self.ok, "errors": self.errors, "warnings": self.warnings,
                "defined_paths": self.defined_paths, "checked_refs": self.checked_refs}


def _collect_paths(root) -> set[str]:
    """Build the set of fully-qualified paths of every named element."""
    paths: set[str] = set()

    def walk(el, prefix):
        sn = el.find(_ns("SHORT-NAME"))
        if sn is not None and sn.text:
            here = f"{prefix}/{sn.text}"
            paths.add(here)
            for child in el:
                walk(child, here)
        else:
            for child in el:
                walk(child, prefix)

    for child in root:
        walk(child, "")
    return paths


def validate_string(text: str, xsd_path: str | None = None) -> ValidationResult:
    try:
        root = etree.fromstring(text.encode("utf-8"))
    except etree.XMLSyntaxError as exc:
        return ValidationResult(ok=False, errors=[f"not well-formed XML: {exc}"])
    return validate_root(root, xsd_path=xsd_path)


def validate_root(root, xsd_path: str | None = None) -> ValidationResult:
    errors: list[str] = []
    warnings: list[str] = []

    # 1. short-name legality + duplicates within a parent
    for el in root.iter():
        sn = el.find(_ns("SHORT-NAME"))
        if sn is not None and sn.text and not SHORT_NAME_RE.match(sn.text):
            errors.append(f"illegal SHORT-NAME '{sn.text}' "
                          f"(must be a letter followed by letters/digits/underscore)")
    for el in root.iter():
        names = [c.find(_ns("SHORT-NAME")).text
                 for c in el
                 if c.find(_ns("SHORT-NAME")) is not None
                 and c.find(_ns("SHORT-NAME")).text]
        dupes = {n for n in names if names.count(n) > 1}
        for d in dupes:
            errors.append(f"duplicate SHORT-NAME '{d}' under <{etree.QName(el).localname}>")

    # 2. reference resolution
    paths = _collect_paths(root)
    checked = 0
    for el in root.iter():
        local = etree.QName(el).localname
        if REF_TAG_RE.search(local) and el.text:
            checked += 1
            target = el.text.strip()
            if target.startswith("/") and target not in paths:
                errors.append(
                    f"dangling reference <{local}> -> '{target}' "
                    f"(no element with that path is defined)")

    result = ValidationResult(
        ok=not errors, errors=errors, warnings=warnings,
        defined_paths=len(paths), checked_refs=checked)

    # 3. optional XSD
    if xsd_path:
        try:
            schema = etree.XMLSchema(etree.parse(xsd_path))
            if not schema.validate(root.getroottree()):
                result.ok = False
                for e in schema.error_log:
                    result.errors.append(f"XSD: line {e.line}: {e.message}")
        except Exception as exc:  # noqa: BLE001
            result.warnings.append(f"XSD validation skipped: {exc}")

    return result


def validate_against_xsd(text: str, xsd_path: str) -> ValidationResult:
    return validate_string(text, xsd_path=xsd_path)
