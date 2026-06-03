#!/usr/bin/env python3
"""
Synthesize a fine-tuning dataset for the copilot.

High-quality ARXML is scarce in the open (companies treat configs as
proprietary), so we *generate* training data: compose random-but-valid
component specs, render a natural-language instruction for each, and produce
the matching validated ARXML (or spec JSON) as the target completion. Only
examples whose ARXML passes validation are kept, so every label is correct by
construction.

    python scripts/make_dataset.py --n 500 --target arxml -o data/train.jsonl
    python scripts/make_dataset.py --n 500 --target spec  -o data/train_spec.jsonl

Output is JSONL with a chat "messages" field, ready for TRL/axolotl SFT.
"""
import argparse
import json
import os
import random
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.arxml_generator import generate_arxml  # noqa: E402
from src.arxml_model import ComponentSpec  # noqa: E402
from src.arxml_validator import validate_string  # noqa: E402

PACKAGES = ["Powertrain", "Chassis", "Body", "Adas", "Infotainment", "Safety"]
DOMAINS = {
    "Powertrain": ["Engine", "Battery", "Fuel", "Torque", "Hybrid"],
    "Chassis": ["WheelSpeed", "Steering", "Brake", "Suspension", "Yaw"],
    "Body": ["Door", "Window", "Light", "Mirror", "Seat", "Climate"],
    "Adas": ["LaneKeep", "Radar", "Camera", "CruiseControl", "Parking"],
    "Infotainment": ["Audio", "Navigation", "Display", "Voice"],
    "Safety": ["Airbag", "Belt", "Crash", "Diagnostic", "Watchdog"],
}
SIGNALS = ["Value", "Status", "Level", "Speed", "Position", "Temperature",
           "Voltage", "Current", "Angle", "Pressure", "State", "Request"]
TYPES = ["boolean", "uint8", "uint16", "uint32", "sint16", "sint32", "float32"]
PERIODS = [0.001, 0.005, 0.01, 0.02, 0.05, 0.1]


def _camel(*parts) -> str:
    return "".join(p[:1].upper() + p[1:] for p in parts)


def random_spec(rng: random.Random) -> ComponentSpec:
    pkg = rng.choice(PACKAGES)
    base = rng.choice(DOMAINS[pkg])
    comp = _camel(base, rng.choice(["Monitor", "Manager", "Controller", "Handler", ""]))
    n_in = rng.randint(1, 2)
    n_out = rng.randint(1, 2)
    interfaces, ports = [], []

    def make_sr(name, n_elems):
        elems = [{"name": _camel(rng.choice(SIGNALS), str(k)) if k else rng.choice(SIGNALS),
                  "type": rng.choice(TYPES)} for k in range(n_elems)]
        # de-dup element names
        seen, uniq = set(), []
        for e in elems:
            nm = e["name"]
            while nm in seen:
                nm += rng.choice("XYZ")
            seen.add(nm); e["name"] = nm; uniq.append(e)
        return {"name": f"{name}_IF", "kind": "sender-receiver", "elements": uniq}

    in_ports = []
    for i in range(n_in):
        itf = make_sr(_camel(base, "In", str(i)), rng.randint(1, 2))
        interfaces.append(itf)
        pname = _camel(base, "In", str(i))
        ports.append({"name": pname, "interface": itf["name"], "direction": "r"})
        in_ports.append(pname)
    out_ports = []
    for i in range(n_out):
        itf = make_sr(_camel(base, "Out", str(i)), rng.randint(1, 2))
        interfaces.append(itf)
        pname = _camel(base, "Out", str(i))
        ports.append({"name": pname, "interface": itf["name"], "direction": "p"})
        out_ports.append(pname)

    runnables = [{"name": f"{comp}_Init", "event": "init"}]
    period = rng.choice(PERIODS)
    runnables.append({"name": f"{comp}_{int(period*1000)}ms", "event": "timing",
                      "period": period, "accesses": in_ports + out_ports})

    has_diag = rng.random() < 0.3
    if has_diag:
        op = {"name": "ReadStatus", "args": [
            {"name": "id", "type": "uint16", "direction": "in"},
            {"name": "result", "type": "uint8", "direction": "out"}]}
        interfaces.append({"name": "Diag_IF", "kind": "client-server", "operations": [op]})
        ports.append({"name": "DiagServer", "interface": "Diag_IF", "direction": "p"})
        runnables.append({"name": f"{comp}_ReadStatus", "event": "operation-invoked",
                          "trigger_port": "DiagServer", "trigger_target": "ReadStatus"})

    return ComponentSpec.from_dict({
        "package": pkg, "component": {"name": comp, "type": "application"},
        "interfaces": interfaces, "ports": ports, "runnables": runnables})


def instruction_for(spec: ComponentSpec, rng: random.Random) -> str:
    reqs = [p.name for p in spec.ports if p.direction == "r"]
    provs = [p.name for p in spec.ports if p.direction == "p"]
    period_r = next((r for r in spec.runnables if r.event == "timing"), None)
    period_ms = int(period_r.period * 1000) if period_r and period_r.period else 10
    diag = any(p.interface == "Diag_IF" for p in spec.ports)
    templates = [
        (f"Create an AUTOSAR application software component '{spec.name}' in package "
         f"'{spec.package}'. It requires ports {reqs} and provides ports {provs}, "
         f"with a periodic runnable every {period_ms} ms"
         f"{' and a diagnostic ReadStatus server operation' if diag else ''}."),
        (f"Author a SWC named {spec.name} (package {spec.package}) with "
         f"{len(spec.interfaces)} sender-receiver/client-server interfaces, "
         f"reading on {reqs} and writing on {provs}, scheduled at {period_ms} ms."),
        (f"I need an AUTOSAR component {spec.name} under {spec.package} that processes "
         f"inputs {reqs} and outputs {provs} on a {period_ms} ms task"
         f"{', exposing a client-server diagnostic operation' if diag else ''}."),
    ]
    return rng.choice(templates)


def main() -> None:
    p = argparse.ArgumentParser(description="Synthesize copilot fine-tuning data")
    p.add_argument("--n", type=int, default=500)
    p.add_argument("--target", choices=["arxml", "spec"], default="arxml")
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("-o", "--out", default=os.path.join("data", "train.jsonl"))
    args = p.parse_args()

    rng = random.Random(args.seed)
    out_path = args.out if os.path.isabs(args.out) else os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), args.out)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)

    kept, attempts = 0, 0
    with open(out_path, "w") as f:
        while kept < args.n and attempts < args.n * 4:
            attempts += 1
            spec = random_spec(rng)
            arxml = generate_arxml(spec)
            if not validate_string(arxml).ok:
                continue  # never emit an invalid label
            instruction = instruction_for(spec, rng)
            if args.target == "arxml":
                completion = arxml
            else:
                completion = json.dumps(_spec_to_dict(spec), indent=2)
            rec = {"messages": [
                {"role": "system",
                 "content": "You are an AUTOSAR configuration generator."},
                {"role": "user", "content": instruction},
                {"role": "assistant", "content": completion}]}
            f.write(json.dumps(rec) + "\n")
            kept += 1

    print(f"Wrote {kept} validated examples to {out_path} "
          f"(target={args.target}, {attempts} attempts).")


def _spec_to_dict(spec: ComponentSpec) -> dict:
    return {
        "package": spec.package,
        "component": {"name": spec.name, "type": spec.component_kind},
        "interfaces": [
            {"name": i.name, "kind": i.kind,
             "elements": [{"name": e.name, "type": e.type} for e in i.elements],
             "operations": [{"name": o.name, "args": [
                 {"name": a.name, "type": a.type, "direction": a.direction}
                 for a in o.arguments]} for o in i.operations]}
            for i in spec.interfaces],
        "ports": [{"name": p.name, "interface": p.interface, "direction": p.direction}
                  for p in spec.ports],
        "runnables": [{"name": r.name, "event": r.event, "period": r.period,
                       "accesses": r.accesses, "trigger_port": r.trigger_port,
                       "trigger_target": r.trigger_target} for r in spec.runnables],
    }


if __name__ == "__main__":
    main()
