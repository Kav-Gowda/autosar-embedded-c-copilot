# Architecture

## Overview

An **on-device copilot for AUTOSAR Classic and embedded C**. A small local LLM
helps an engineer author and review software-component (SWC) configurations and
runnable code. The defining design choice: the model never free-hands ARXML or
declares code MISRA-compliant on its own. Instead it produces a small,
structured *spec* (which language models do well) and **deterministic engines**
turn that into validated ARXML and MISRA-clean C, or run a real static analyzer.
Those same engines double as an objective scoring oracle.

```
 natural-language request
        │
        ▼
 ┌──────────────┐   builds a spec    ┌──────────────────┐
 │  local LLM   │ ─────────────────▶ │  ComponentSpec   │  (intermediate
 │ (via Ollama) │   (tool call)      │  dataclasses     │   representation)
 └──────┬───────┘                    └────────┬─────────┘
        │ chooses analysis tools              │
        │                          ┌──────────┴───────────┐
        │                          ▼                      ▼
        │                 ┌─────────────────┐    ┌──────────────────┐
        │                 │ ArxmlGenerator  │    │  StubGenerator   │
        │                 │  spec → ARXML   │    │  spec → C stubs  │
        │                 └────────┬────────┘    └────────┬─────────┘
        │                          ▼                      ▼
        │                 ┌─────────────────┐    ┌──────────────────┐
        │                 │ ArxmlValidator  │    │  MisraChecker    │
        │                 │ refs/names/XSD  │    │  cppcheck+addon  │
        │                 └────────┬────────┘    └────────┬─────────┘
        │                          │  results (JSON)      │
        └──────────────────────────┴──────────┬───────────┘
                                               ▼
                                     ┌──────────────────┐
                                     │     Copilot      │
                                     │  REPL + workspace│
                                     └──────────────────┘
```

## Components

### `arxml_model.py` — the intermediate representation
`ComponentSpec` and friends (`Interface`, `Port`, `Runnable`, `Operation`) are a
clean, human-friendly model of a SWC. A natural-language request or a YAML file
becomes a `ComponentSpec`; everything downstream consumes it. Keeping this IR in
the middle is what lets the LLM "author" configurations without ever emitting
raw XML by hand.

### `arxml_generator.py` — spec → ARXML
Emits a well-formed, internally-consistent subset of AUTOSAR 4.x: port
interfaces (sender-receiver and client-server), application primitive data
types, an application SW component type with P/R ports, and an internal
behavior with runnables, RTE events (timing / init / data-received /
operation-invoked) and explicit data-access points. References are
fully-qualified AUTOSAR paths with correct `DEST` attributes, so the output
resolves internally and reads like real ARXML.

### `arxml_parser.py` — ARXML → summary
Extracts a structured summary and a plain-language description. This powers
"explain this config" without feeding raw XML to the model (token-heavy and
error-prone); the salient facts are extracted deterministically and the model
narrates them.

### `arxml_validator.py` — the correctness oracle
Two levels: (1) in-code structural/semantic checks — well-formedness, legal
short-names, no duplicate names under a parent, and every `*-REF`/`*-TREF`
resolving to a defined element path (this catches the dangling references and
typo'd paths an LLM most often produces); (2) optional full XSD validation
against the official AUTOSAR schema, which is a free download from autosar.org
and is **not redistributed** here — drop in the `.xsd` and pass its path.

### `stub_generator.py` — spec → MISRA-clean C
Generates the C an implementer would receive: runnable skeletons using the RTE
API (`Rte_Read_`/`Rte_Write_`/server signatures) with explicit AUTOSAR platform
types. It emits a companion `Rte_<Comp>.h` (only the platform typedefs actually
used, plus runnable prototypes) so the unit compiles standalone. The style is
deliberately MISRA-friendly — explicit types, braces, captured return values,
typed literals — so generated code passes the checker with zero findings.

### `misra_checker.py` — the compliance oracle
Wraps cppcheck's free MISRA C:2012 addon. cppcheck reports rule *numbers*; the
official rule *text* is copyrighted and not redistributed, so short, original
paraphrases are attached for the common rules. A built-in heuristic checker
(goto, assignment-in-condition, octal literals, stdio) runs if cppcheck is
absent, so the tool degrades gracefully.

### `copilot_tools.py` / `llm_client.py` / `copilot.py`
A `Workspace` holds the current spec/ARXML/C so multi-step requests work
("author X, now show me the C"). `CopilotTools` exposes five tools
(`author_component`, `validate_arxml`, `explain_arxml`, `generate_c_stubs`,
`check_misra`) with JSON schemas. `LLMClient` is a dependency-free Ollama client
running an agentic tool-calling loop with latency/throughput metrics.
`Copilot` wires it together with a system prompt and an interactive REPL.

## The fine-tuning track

High-quality ARXML is scarce in the open (configs are proprietary), which is the
real obstacle to fine-tuning a model on this domain. `scripts/make_dataset.py`
solves it by **synthesizing** data: it composes random-but-valid specs, renders
a natural-language instruction for each, and emits the matching ARXML (or spec
JSON) as the target — keeping only examples whose ARXML *passes validation*, so
every label is correct by construction. `scripts/finetune_lora.py` then does
LoRA/QLoRA SFT on a small base model (runnable for free on a Colab/Kaggle T4).
Because labels are validator-checked, the validator also serves as an objective
evaluation metric (`scripts/evaluate.py`): the headline number is the percentage
of model-authored components that produce schema-valid ARXML.

## Why this shape matters

The hard, valuable part of an automotive coding assistant is not chat — it is
producing artifacts that are *correct by the toolchain's standards*: ARXML that
resolves and validates, C that a MISRA checker passes. By putting deterministic
engines on both sides of the model and using them as graders, the system stays
grounded, is measurable, and turns "scarce training data" from a blocker into a
generation problem.

## Extending it

- **Full schema validation:** point `AUTOSAR_XSD` at the official schema.
- **More element types:** add mode-switch interfaces, inter-runnable variables,
  or per-instance memory to the generator/parser.
- **Real toolchain round-trip:** import ARXML produced by a commercial tool and
  run it through the parser/validator; export generated ARXML into one.
- **Adaptive AUTOSAR:** add a manifest generator for the service-oriented stack.
