#!/usr/bin/env python3
"""Launch the interactive AUTOSAR / Embedded-C copilot.

Examples:
    python scripts/run_copilot.py
    python scripts/run_copilot.py --model qwen2.5-coder:7b --no-metrics
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.copilot import run_repl  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser(description="AUTOSAR / Embedded-C copilot")
    p.add_argument("--model", default=None, help="Ollama model tag")
    p.add_argument("--no-metrics", action="store_true")
    args = p.parse_args()
    run_repl(model=args.model, show_metrics=not args.no_metrics)


if __name__ == "__main__":
    main()
