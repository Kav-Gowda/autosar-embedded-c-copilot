#!/usr/bin/env python3
"""Generate (and validate) AUTOSAR ARXML from a YAML component spec.

    python scripts/generate_arxml.py examples/battery_monitor.yaml
    python scripts/generate_arxml.py examples/battery_monitor.yaml -o out.arxml
    python scripts/generate_arxml.py spec.yaml --stubs   # also emit C stubs
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src import config  # noqa: E402
from src.arxml_generator import generate_arxml  # noqa: E402
from src.arxml_model import ComponentSpec  # noqa: E402
from src.arxml_validator import validate_string  # noqa: E402
from src.stub_generator import generate_stubs  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser(description="Generate ARXML from a YAML spec")
    p.add_argument("spec", help="path to the YAML component spec")
    p.add_argument("-o", "--out", default=None, help="output .arxml path")
    p.add_argument("--stubs", action="store_true", help="also generate C stubs")
    p.add_argument("--xsd", default=config.AUTOSAR_XSD or None,
                   help="optional AUTOSAR XSD for full schema validation")
    args = p.parse_args()

    spec = ComponentSpec.from_yaml_file(args.spec)
    arxml = generate_arxml(spec)

    res = validate_string(arxml, xsd_path=args.xsd)
    print(f"Component '{spec.name}': {len(spec.interfaces)} interfaces, "
          f"{len(spec.ports)} ports, {len(spec.runnables)} runnables")
    print(f"Validation: {'OK' if res.ok else 'FAILED'} "
          f"({res.checked_refs} references checked, {res.defined_paths} paths)")
    for e in res.errors:
        print(f"  ERROR: {e}")
    for w in res.warnings:
        print(f"  warn:  {w}")

    out = args.out or os.path.join(config.ROOT_DIR, "examples", f"{spec.name}.arxml")
    with open(out, "w") as f:
        f.write(arxml)
    print(f"Wrote {out} ({len(arxml.splitlines())} lines)")

    if args.stubs:
        g = generate_stubs(spec)
        base = os.path.dirname(out)
        for name, content in [(g.header_name, g.header), (g.source_name, g.source)]:
            path = os.path.join(base, name)
            with open(path, "w") as f:
                f.write(content)
            print(f"Wrote {path}")


if __name__ == "__main__":
    main()
