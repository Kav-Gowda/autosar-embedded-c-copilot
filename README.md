# AUTOSAR / Embedded-C Copilot

A local copilot for **AUTOSAR Classic** software-component configuration and **MISRA-C** embedded code. A small **open-weight LLM running on-device** authors and reviews components, but it never free-hands the XML or judges compliance itself; it builds a structured spec, and **deterministic engines** turn that into validated ARXML and MISRA-clean C, or run a real static analyzer. No cloud, no API keys.

![Copilot authoring a component and generating C](copilot_demo.png)

## What it does

Describe a component in plain language ("an SWC that reads a raw wheel speed and provides a filtered speed every 5 ms") and the copilot generates a valid AUTOSAR ARXML configuration, generates RTE-style C runnable stubs, and checks them against MISRA C:2012, all grounded in real tooling. It also reviews C you paste in, flagging MISRA violations.

## How it works

- The LLM constructs a structured component spec (interfaces, ports, runnables) that part language models do well.
- A generator turns that spec into a well-formed AUTOSAR 4.x ARXML subset with fully-qualified, resolvable references.
- A validator checks the ARXML (reference resolution, naming, duplicates); an optional path supports full XSD validation.
- A stub generator emits RTE-style C in a MISRA-friendly style; a MISRA checker wraps cppcheck's MISRA C:2012 addon.
- The deterministic engines double as a scoring oracle: generated ARXML is "correct" only if it validates, code is "clean" only if MISRA passes.

## Why this design

The hard part of an automotive coding assistant isn't chat; it's producing artifacts that are correct by the toolchain's standards. Keeping the model away from raw XML and compliance verdicts, and putting deterministic engines on both sides, makes the output trustworthy and measurable. The same approach turns the scarcity of open ARXML training data into a generation problem: the project synthesizes its own training set and keeps only validation-passing examples.

## Tech stack

Python · lxml · cppcheck (MISRA C:2012) · gcc · Ollama · PyYAML · pytest

## Results

- Generated ARXML validates (references resolve, names legal); broken references are caught
- Generated C compiles under `-Wall -Wextra -Werror -pedantic` and passes the MISRA checker
- Distinguishes project-level advisory MISRA rules from unit-level ones, with documented deviations
- Covered by an automated test suite (ARXML generate/validate/parse, C compile, MISRA check, dataset synthesis)

## Running it

```bash
pip install -r requirements.txt
sudo apt install cppcheck

# deterministic tools (no LLM needed):
python scripts/generate_arxml.py examples/battery_monitor.yaml --stubs
python scripts/check_misra.py path/to/file.c

# the copilot (needs Ollama):
ollama pull qwen3:8b
python scripts/run_copilot.py

python -m pytest tests/        # run the tests
```

## Project layout

| Path | Purpose |
|------|---------|
| `src/` | ARXML generator, parser, validator, C stub generator, MISRA checker, copilot |
| `scripts/` | run copilot, generate ARXML, check MISRA, synthesize dataset, fine-tune, evaluate |
| `examples/` | example component spec |
| `tests/` | automated test suite |
| `docs/ARCHITECTURE.md` | design and data flow |

## License

MIT for the code. AUTOSAR schema and MISRA rule text are not included and remain under their respective owners' terms.
