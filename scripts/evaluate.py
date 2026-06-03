#!/usr/bin/env python3
"""
Evaluate the copilot objectively.

The deterministic engines double as a scoring oracle: a component the model
authors is "correct" iff its generated ARXML passes validation, and its C is
"clean" iff MISRA finds no violations. This script runs a set of natural-
language requests through the copilot and reports:

  - ARXML validity rate (the headline accuracy metric)
  - MISRA-clean rate for generated stubs
  - mean end-to-end latency and tokens/sec

These are the quotable numbers ("N% of authored components produced
schema-valid ARXML at X s/component"). Requires a running Ollama + model.

    python scripts/evaluate.py --runs 1
    python scripts/evaluate.py --model qwen2.5-coder:7b
"""
import argparse
import json
import os
import statistics
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src import config  # noqa: E402
from src.copilot import Copilot  # noqa: E402
from src.llm_client import OllamaError  # noqa: E402

REQUESTS = [
    "Create an application SWC 'WheelSpeed' in package Chassis that reads a raw "
    "wheel speed (float32) on a required port and provides a filtered speed "
    "(float32) every 5 ms. Then generate its C stubs and run a MISRA check.",
    "Author a Body component 'DoorController' that reads a lock request (uint8) "
    "and provides a door state (uint8) on a 10 ms runnable, then validate it.",
    "Make a Powertrain SWC 'BatteryMonitor' reading voltage (float32), providing "
    "state of charge (uint8), with a 20 ms task and a diagnostic ReadDtc "
    "client-server operation. Generate the stubs and check MISRA.",
    "Create an Adas component 'LaneKeep' that consumes a lane offset (sint16) and "
    "outputs a steering correction (sint16) every 10 ms; validate and explain it.",
]


def main() -> None:
    p = argparse.ArgumentParser(description="Evaluate the AUTOSAR copilot")
    p.add_argument("--model", default=None)
    p.add_argument("--runs", type=int, default=1)
    args = p.parse_args()

    probe = Copilot(model=args.model)
    if not probe.llm.is_available():
        print(f"[!] Ollama not reachable at {config.OLLAMA_HOST}. "
              f"Run 'ollama serve' and 'ollama pull {probe.llm.model}'.")
        return

    valid_arxml = misra_clean = misra_checked = authored = 0
    latencies, tps = [], []

    print(f"Model: {probe.llm.model}   Runs: {args.runs}\n")
    print(f"{'request':52s} {'arxml':>6s} {'misra':>6s} {'lat(s)':>7s}")
    print("-" * 74)

    for _ in range(args.runs):
        for req in REQUESTS:
            cop = Copilot(model=args.model)  # fresh workspace each time
            try:
                _, m = cop.ask(req)
            except OllamaError as exc:
                print(f"[!] {exc}")
                return
            latencies.append(m.wall_time_s)
            if m.tokens_per_sec:
                tps.append(m.tokens_per_sec)

            arxml_ok = bool(cop.ws.arxml) and cop.tools.validate_arxml().get("ok", False)
            if cop.ws.arxml:
                authored += 1
            valid_arxml += int(arxml_ok)

            misra_str = "-"
            if cop.ws.source:
                rep = cop.tools.check_misra()
                misra_checked += 1
                clean = rep.get("compliant", False)
                misra_clean += int(clean)
                misra_str = "clean" if clean else f"{rep.get('violation_count','?')}v"

            print(f"{req[:52]:52s} {('ok' if arxml_ok else 'NO'):>6s} "
                  f"{misra_str:>6s} {m.wall_time_s:7.2f}")

    total = len(REQUESTS) * args.runs
    summary = {
        "model": probe.llm.model,
        "requests": total,
        "arxml_validity_rate_pct": round(100 * valid_arxml / total, 1),
        "components_authored": authored,
        "misra_checked": misra_checked,
        "misra_clean_rate_pct": (round(100 * misra_clean / misra_checked, 1)
                                 if misra_checked else None),
        "latency_s_mean": round(statistics.mean(latencies), 2) if latencies else 0,
        "tokens_per_sec_mean": round(statistics.mean(tps), 1) if tps else 0,
    }
    print("\n=== SUMMARY ===")
    print(json.dumps(summary, indent=2))
    out = os.path.join(config.ROOT_DIR, "evaluation_results.json")
    with open(out, "w") as f:
        json.dump(summary, f, indent=2)
    print(f"\nWrote {out}")


if __name__ == "__main__":
    main()
