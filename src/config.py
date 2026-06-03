"""Central configuration for the AUTOSAR / Embedded-C copilot."""
from __future__ import annotations

import os

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# --- LLM (Ollama) --------------------------------------------------------
OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
# Small, free, open-weight default with solid tool-calling. For better C
# generation try a coder model, e.g. LLM_MODEL=qwen2.5-coder:7b.
LLM_MODEL = os.environ.get("LLM_MODEL", "qwen2.5:3b")
LLM_TEMPERATURE = float(os.environ.get("LLM_TEMPERATURE", "0.2"))
LLM_TIMEOUT_S = float(os.environ.get("LLM_TIMEOUT_S", "180"))

# Optional: path to the official AUTOSAR XSD for full schema validation.
# Free download from autosar.org; not redistributed here.
AUTOSAR_XSD = os.environ.get("AUTOSAR_XSD", "")
