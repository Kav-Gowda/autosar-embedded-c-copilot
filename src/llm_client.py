"""
LLM client for a locally-running Ollama server (standard library only).

Implements the agentic tool-calling loop the copilot relies on: the model
constructs a component spec or chooses an analysis tool, the tool runs against
the deterministic engines, results are fed back, and the model produces the
final answer. Per-turn latency and token metrics are recorded for benchmarking.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from . import config


@dataclass
class TurnMetrics:
    wall_time_s: float = 0.0
    rounds: int = 0
    tool_calls: list[str] = field(default_factory=list)
    prompt_tokens: int = 0
    eval_tokens: int = 0
    eval_duration_s: float = 0.0

    @property
    def tokens_per_sec(self) -> float:
        return self.eval_tokens / self.eval_duration_s if self.eval_duration_s else 0.0


class OllamaError(RuntimeError):
    pass


class LLMClient:
    def __init__(self, model: str | None = None, host: str | None = None,
                 temperature: float | None = None):
        self.model = model or config.LLM_MODEL
        self.host = (host or config.OLLAMA_HOST).rstrip("/")
        self.temperature = config.LLM_TEMPERATURE if temperature is None else temperature

    def _post(self, path: str, payload: dict) -> dict:
        url = f"{self.host}{path}"
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=config.LLM_TIMEOUT_S) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise OllamaError(
                f"Could not reach Ollama at {self.host}. Is it running "
                f"('ollama serve') and is the model pulled? Original error: {exc}"
            ) from exc

    def _chat(self, messages: list[dict], tools: list[dict] | None = None) -> dict:
        payload = {"model": self.model, "messages": messages, "stream": False,
                   "options": {"temperature": self.temperature}}
        if tools:
            payload["tools"] = tools
        return self._post("/api/chat", payload)

    def run_turn(self, messages: list[dict], tools_schema: list[dict],
                 dispatch, max_rounds: int = 5) -> tuple[str, TurnMetrics]:
        metrics = TurnMetrics()
        start = time.monotonic()
        for _ in range(max_rounds):
            resp = self._chat(messages, tools=tools_schema)
            metrics.rounds += 1
            self._accumulate(metrics, resp)
            msg = resp.get("message", {})
            tool_calls = msg.get("tool_calls") or []
            if not tool_calls:
                content = msg.get("content", "").strip()
                messages.append({"role": "assistant", "content": content})
                metrics.wall_time_s = time.monotonic() - start
                return content, metrics
            messages.append(msg)
            for call in tool_calls:
                fn = call.get("function", {})
                name = fn.get("name", "")
                args = fn.get("arguments", {})
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = {}
                metrics.tool_calls.append(name)
                result = dispatch(name, args)
                messages.append({"role": "tool", "content": json.dumps(result)})
        resp = self._chat(messages, tools=None)
        self._accumulate(metrics, resp)
        content = resp.get("message", {}).get("content", "").strip()
        messages.append({"role": "assistant", "content": content})
        metrics.wall_time_s = time.monotonic() - start
        return content, metrics

    @staticmethod
    def _accumulate(m: TurnMetrics, resp: dict) -> None:
        m.prompt_tokens += int(resp.get("prompt_eval_count", 0) or 0)
        m.eval_tokens += int(resp.get("eval_count", 0) or 0)
        m.eval_duration_s += (resp.get("eval_duration", 0) or 0) / 1e9

    def is_available(self) -> bool:
        try:
            urllib.request.urlopen(f"{self.host}/api/tags", timeout=5)
            return True
        except urllib.error.URLError:
            return False
