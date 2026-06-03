#!/usr/bin/env python3
"""Run a MISRA C:2012 check on a C source file.

    python scripts/check_misra.py path/to/file.c

Uses cppcheck's MISRA addon if installed, otherwise a built-in heuristic
subset. Exit code is non-zero if any violations are found (CI-friendly).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.misra_checker import check_file, cppcheck_available  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description="MISRA C:2012 checker")
    p.add_argument("file", help="C source file to check")
    args = p.parse_args()

    if not os.path.exists(args.file):
        print(f"No such file: {args.file}")
        return 2

    rep = check_file(args.file)
    print(f"Engine: {rep.engine}"
          f"{'' if cppcheck_available() else '  (install cppcheck for full coverage)'}")
    if rep.compliant:
        print(f"PASS — no MISRA violations found in {args.file}")
        return 0
    print(f"FAIL — {len(rep.findings)} finding(s) in {args.file}:")
    for f in rep.findings:
        print(f"  line {f.line:4d}  [{f.rule}]  {f.message}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
