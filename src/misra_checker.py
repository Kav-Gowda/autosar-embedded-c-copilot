"""
MISRA C checker.

Wraps cppcheck's free MISRA C:2012 addon. cppcheck reports rule *numbers*
(e.g. misra-c2012-13.4); the official rule *text* is copyrighted and not
redistributed, so we attach our own short, paraphrased descriptions of the
common rules. If cppcheck is not installed, a small built-in heuristic checker
covers a handful of high-value rules so the tool still produces useful output.

This is the deterministic "is this embedded C compliant?" engine the copilot
calls — the LLM explains and suggests fixes, but the verdict comes from a real
static analyzer, not the model.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field

# Short, original paraphrases of common MISRA C:2012 rules (NOT the official
# text). Enough to make cppcheck's rule numbers actionable.
RULE_HINTS = {
    "2.7": "function has an unused parameter",
    "7.1": "octal constants should not be used",
    "8.4": "a definition should have a visible compatible declaration",
    "8.7": "objects/functions used in one file should have internal linkage",
    "8.9": "an object should be defined at block scope if used in one function",
    "10.1": "operands should not be of an inappropriate essential type",
    "10.3": "value assigned to a narrower or different essential type",
    "10.4": "operands of an operator should have the same essential type",
    "13.4": "the result of an assignment operator should not be used",
    "14.4": "a controlling expression should have an essentially boolean type",
    "15.1": "the goto statement should not be used",
    "15.5": "a function should have a single point of exit at the end",
    "15.6": "the body of an if/loop should be enclosed in braces",
    "16.4": "every switch should have a default clause",
    "17.7": "the return value of a non-void function should be used",
    "21.6": "the standard library I/O functions should not be used",
}

CPPCHECK_LINE = re.compile(r"^(?P<file>[^:]+):(?P<line>\d+): \[(?P<id>[^\]]+)\] (?P<msg>.*)$")


@dataclass
class Finding:
    line: int
    rule: str          # e.g. "13.4" or a cppcheck id
    message: str
    source: str = "cppcheck"

    def as_dict(self) -> dict:
        return {"line": self.line, "rule": self.rule,
                "message": self.message, "source": self.source}


@dataclass
class MisraReport:
    engine: str
    findings: list[Finding] = field(default_factory=list)

    @property
    def compliant(self) -> bool:
        return len(self.findings) == 0

    def as_dict(self) -> dict:
        return {"engine": self.engine, "compliant": self.compliant,
                "violation_count": len(self.findings),
                "findings": [f.as_dict() for f in self.findings]}


def cppcheck_available() -> bool:
    return shutil.which("cppcheck") is not None


def check_file(path: str) -> MisraReport:
    if cppcheck_available():
        return _run_cppcheck(path)
    return _builtin_check(path)


def check_source(code: str) -> MisraReport:
    with tempfile.NamedTemporaryFile("w", suffix=".c", delete=False) as f:
        f.write(code)
        tmp = f.name
    return check_file(tmp)


# -- cppcheck path --------------------------------------------------------
def _run_cppcheck(path: str) -> MisraReport:
    cmd = ["cppcheck", "--addon=misra", "--enable=warning,style",
           "--inline-suppr", "--quiet",
           # 2.3/2.5 are project-level "unused type/macro" advisories that
           # false-positive on a single generated unit (the RTE/other SWCs in
           # a real project use them). Documented deviation for per-file checks.
           "--suppress=misra-c2012-2.3", "--suppress=misra-c2012-2.5",
           "--template={file}:{line}: [{id}] {message}", path]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    findings: list[Finding] = []
    for line in (proc.stdout + "\n" + proc.stderr).splitlines():
        m = CPPCHECK_LINE.match(line.strip())
        if not m:
            continue
        rid = m.group("id")
        if rid in ("missingIncludeSystem", "checkersReport", "unusedFunction"):
            continue  # noise for a standalone unit
        rule_no = rid.replace("misra-c2012-", "") if rid.startswith("misra") else rid
        hint = RULE_HINTS.get(rule_no)
        msg = m.group("msg")
        if hint and "misra violation" in msg:
            msg = f"MISRA C:2012 Rule {rule_no}: {hint}"
        elif rid.startswith("misra"):
            msg = f"MISRA C:2012 Rule {rule_no}" + (f": {hint}" if hint else "")
        findings.append(Finding(int(m.group("line")), rule_no, msg))
    return MisraReport(engine="cppcheck+misra-addon", findings=findings)


# -- built-in fallback ----------------------------------------------------
def _builtin_check(path: str) -> MisraReport:
    """A small, dependency-free subset for when cppcheck is unavailable."""
    findings: list[Finding] = []
    with open(path) as f:
        lines = f.readlines()
    for i, raw in enumerate(lines, start=1):
        line = raw.split("/*")[0]  # crude comment strip
        # Rule 15.1: goto
        if re.search(r"\bgoto\b", line):
            findings.append(Finding(i, "15.1", f"MISRA C:2012 Rule 15.1: {RULE_HINTS['15.1']}", "builtin"))
        # Rule 13.4: assignment in a condition
        if re.search(r"\b(if|while)\s*\([^=!<>]*[^=!<>]=[^=]", line):
            findings.append(Finding(i, "13.4", f"MISRA C:2012 Rule 13.4: {RULE_HINTS['13.4']}", "builtin"))
        # Rule 7.1: octal literal (leading 0 followed by digit)
        if re.search(r"[^\w.]0[0-7]+\b", line):
            findings.append(Finding(i, "7.1", f"MISRA C:2012 Rule 7.1: {RULE_HINTS['7.1']}", "builtin"))
        # Rule 21.6: stdio usage
        if re.search(r"\b(printf|scanf|puts|gets|fopen)\b", line):
            findings.append(Finding(i, "21.6", f"MISRA C:2012 Rule 21.6: {RULE_HINTS['21.6']}", "builtin"))
    return MisraReport(engine="builtin-fallback", findings=findings)
