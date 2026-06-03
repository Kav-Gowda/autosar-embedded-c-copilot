"""
AUTOSAR / Embedded-C copilot orchestrator.

Wires the local LLM to the deterministic AUTOSAR + MISRA tools and runs an
interactive REPL. The model authors components, explains and validates ARXML,
generates RTE-style C stubs, and runs real MISRA checks — always grounded in
the tools, never free-handing XML or compliance verdicts.
"""
from __future__ import annotations

import json

from . import config
from .copilot_tools import CopilotTools, TOOL_SCHEMAS, Workspace
from .llm_client import LLMClient, OllamaError

SYSTEM_PROMPT = """\
You are an AUTOSAR Classic Platform and embedded-C engineering copilot. You help
an engineer author and review software component (SWC) configurations and code.

You work ONLY through the provided tools. Rules:
- To create or modify a component, build a spec object and call author_component.
  Infer sensible names, interfaces, ports and runnables from the request.
- After authoring, you may call validate_arxml, explain_arxml, generate_c_stubs
  and check_misra. Do several steps in one turn when the user implies them
  (e.g. "create X and show me the C" -> author_component then generate_c_stubs).
- Never invent ARXML or claim code is MISRA-compliant yourself; rely on the
  tool results. Report validation/MISRA outcomes accurately, including failures.
- Be concise and use correct AUTOSAR terminology (ports, interfaces, runnables,
  RTE events). When showing generated code, keep commentary short.
"""

BANNER = """\
==================================================================
  AUTOSAR / Embedded-C Copilot   (local LLM + deterministic tools)
==================================================================
Model: {model}
Try:
  - Create an application SWC 'WheelSpeed' that reads a raw wheel speed
    (float32) on a required port and provides a filtered speed every 5 ms.
  - Validate it and explain what you built.
  - Generate the C stubs and run a MISRA check on them.
  - Paste your own C and ask: "check this for MISRA violations".
Commands: 'arxml' dumps current ARXML, 'c' dumps current stubs, 'quit' exits.
------------------------------------------------------------------"""


class Copilot:
    def __init__(self, model: str | None = None):
        self.ws = Workspace()
        self.tools = CopilotTools(self.ws)
        self.llm = LLMClient(model=model)
        self.history = [{"role": "system", "content": SYSTEM_PROMPT}]

    def ask(self, text: str):
        self.history.append({"role": "user", "content": text})
        return self.llm.run_turn(self.history, TOOL_SCHEMAS, self.tools.dispatch)


def run_repl(model: str | None = None, show_metrics: bool = True) -> None:
    cop = Copilot(model=model)
    if not cop.llm.is_available():
        print(f"\n[!] Ollama is not reachable at {config.OLLAMA_HOST}.")
        print("    Start it with 'ollama serve' and pull a model, e.g.:")
        print(f"      ollama pull {cop.llm.model}\n")
        return

    print(BANNER.format(model=cop.llm.model))
    try:
        while True:
            try:
                user = input("\nyou > ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not user:
                continue
            if user.lower() in {"quit", "exit", "q"}:
                break
            if user.lower() == "arxml":
                print(cop.ws.arxml or "(no ARXML in workspace yet)")
                continue
            if user.lower() == "c":
                if cop.ws.source:
                    comp = cop.ws.spec.name if cop.ws.spec else "Component"
                    print(f"/* === Rte_{comp}.h === */")
                    print(cop.ws.header)
                    print(f"/* === {comp}.c === */")
                    print(cop.ws.source)
                else:
                    print("(no C generated yet — author a component and generate stubs first)")
                continue
            try:
                answer, m = cop.ask(user)
            except OllamaError as exc:
                print(f"[!] {exc}")
                continue
            print(f"\ncopilot > {answer}")
            if show_metrics:
                tools = ",".join(m.tool_calls) or "none"
                print(f"          [ {m.wall_time_s:.2f}s | tools: {tools} | "
                      f"{m.tokens_per_sec:.1f} tok/s ]")
    finally:
        print("\nGoodbye.")
