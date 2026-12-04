"""AIVA Unified Model Provider Architecture.

Provides clean model provider abstraction for Ollama (local) and Gemini (cloud fallback),
supporting structured generation, tool calling, model health checks, timeouts, and multi-node routing.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger("AIVAModelProvider")


def load_env_file(env_path: Optional[str] = None) -> None:
    """Safely loads key-value pairs from .env into os.environ if not already present."""
    paths_to_check = [
        env_path,
        os.path.join(os.getcwd(), ".env"),
        os.path.join(os.getcwd(), "backend", ".env"),
        os.path.join(os.path.dirname(__file__), "..", "..", ".env"),
    ]
    for p in paths_to_check:
        if p and os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8", errors="replace") as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith("#") and "=" in line:
                            k, v = line.split("=", 1)
                            k = k.strip()
                            v = v.strip().strip("'\"")
                            if k not in os.environ:
                                os.environ[k] = v
            except Exception as e:
                logger.debug(f"Notice loading {p}: {e}")
            break


# Ensure environment variables are loaded on module import
load_env_file()


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ModelMessage:
    role: str  # "system", "user", "assistant", "tool"
    content: str
    name: Optional[str] = None
    tool_call_id: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        d = {"role": self.role, "content": self.content}
        if self.name:
            d["name"] = self.name
        if self.tool_call_id:
            d["tool_call_id"] = self.tool_call_id
        return d


@dataclass
class ModelResponse:
    content: str
    tool_calls: List[ToolCall] = field(default_factory=list)
    provider: str = "unknown"
    model: str = "unknown"
    duration_ms: float = 0.0
    tokens_used: int = 0
    raw_response: Optional[str] = None
    success: bool = True
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "content": self.content,
            "tool_calls": [tc.to_dict() for tc in self.tool_calls],
            "provider": self.provider,
            "model": self.model,
            "duration_ms": self.duration_ms,
            "tokens_used": self.tokens_used,
            "success": self.success,
            "error": self.error,
        }


@dataclass
class ProviderHealth:
    name: str
    available: bool
    models: List[str] = field(default_factory=list)
    latency_ms: float = 0.0
    error: Optional[str] = None


class BaseModelProvider(ABC):
    """Abstract base class for inference providers."""

    @abstractmethod
    def chat(
        self,
        messages: List[ModelMessage],
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.2,
        max_tokens: int = 2048,
        timeout_sec: float = 45.0,
    ) -> ModelResponse:
        """Sends chat request and returns structured response."""
        pass

    @abstractmethod
    def check_health(self) -> ProviderHealth:
        """Checks if provider endpoint is reachable and lists models."""
        pass


class OllamaProvider(BaseModelProvider):
    """Native Ollama provider communicating with local Ollama daemon."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        timeout_sec: float = 8.0,
    ):
        self.base_url = (base_url or os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")).rstrip("/")
        # If model is configured as heavy qwen3:8b, fallback to fast llama3:latest or qwen3:4b on CPU
        cfg_model = model or os.getenv("OLLAMA_MODEL", "llama3:latest")
        if cfg_model == "qwen3:8b":
            cfg_model = "llama3:latest"
        self.model = cfg_model
        self.timeout_sec = float(os.getenv("OLLAMA_TIMEOUT_SEC", timeout_sec))

    def check_health(self) -> ProviderHealth:
        start_t = time.time()
        url = f"{self.base_url}/api/tags"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "AIVA-ModelProvider/2.0"})
            with urllib.request.urlopen(req, timeout=3.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                models = [m["name"] for m in data.get("models", [])]
                dur = round((time.time() - start_t) * 1000, 2)
                return ProviderHealth(
                    name="ollama",
                    available=True,
                    models=models,
                    latency_ms=dur,
                )
        except Exception as e:
            dur = round((time.time() - start_t) * 1000, 2)
            return ProviderHealth(
                name="ollama",
                available=False,
                error=str(e),
                latency_ms=dur,
            )

    def chat(
        self,
        messages: List[ModelMessage],
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.2,
        max_tokens: int = 2048,
        timeout_sec: Optional[float] = None,
    ) -> ModelResponse:
        start_t = time.time()
        timeout = timeout_sec or self.timeout_sec

        # Format messages for Ollama
        ollama_msgs = []
        for m in messages:
            ollama_msgs.append({"role": m.role, "content": m.content})

        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": ollama_msgs,
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
                "num_ctx": 4096,
            },
        }

        # Add tools schema if supported
        if tools:
            ollama_tools = []
            for t in tools:
                ollama_tools.append({
                    "type": "function",
                    "function": {
                        "name": t.get("name"),
                        "description": t.get("description", ""),
                        "parameters": t.get("parameters", {}),
                    },
                })
            payload["tools"] = ollama_tools

        url = f"{self.base_url}/api/chat"
        try:
            req_data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(
                url,
                data=req_data,
                headers={"Content-Type": "application/json", "User-Agent": "AIVA-Agent/2.0"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                res = json.loads(resp.read().decode("utf-8"))
                dur = round((time.time() - start_t) * 1000, 2)

                msg = res.get("message", {})
                content = msg.get("content", "").strip()
                # If content is empty but model has thinking field
                if not content and "thinking" in msg:
                    content = msg["thinking"].strip()

                tool_calls: List[ToolCall] = []
                for tc in msg.get("tool_calls", []):
                    fn = tc.get("function", {})
                    fn_name = fn.get("name", "")
                    fn_args = fn.get("arguments", {})
                    if isinstance(fn_args, str):
                        try:
                            fn_args = json.loads(fn_args)
                        except Exception:
                            fn_args = {"raw": fn_args}
                    tool_calls.append(ToolCall(
                        id=tc.get("id", f"call_{len(tool_calls)+1}"),
                        name=fn_name,
                        arguments=fn_args,
                    ))

                return ModelResponse(
                    content=content,
                    tool_calls=tool_calls,
                    provider="ollama",
                    model=self.model,
                    duration_ms=dur,
                    tokens_used=res.get("eval_count", 0),
                    success=True,
                )
        except Exception as e:
            dur = round((time.time() - start_t) * 1000, 2)
            logger.warning(f"Ollama chat error on {self.model}: {e}")
            return ModelResponse(
                content="",
                provider="ollama",
                model=self.model,
                duration_ms=dur,
                success=False,
                error=f"Ollama request error: {e}",
            )


class GeminiProvider(BaseModelProvider):
    """Native Google Gemini provider using official REST v1beta generateContent."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        timeout_sec: float = 30.0,
    ):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY", "")
        self.model = model or os.getenv("GEMINI_MODEL", "gemini-flash-lite-latest")
        if self.model in ("gemini-1.5-flash", "gemini-2.5-flash", "gemini-3.5-flash"):
            self.model = "gemini-flash-lite-latest"
        self.timeout_sec = float(os.getenv("GEMINI_TIMEOUT_SEC", timeout_sec))

    def check_health(self) -> ProviderHealth:
        start_t = time.time()
        if not self.api_key:
            return ProviderHealth(
                name="gemini",
                available=False,
                error="GEMINI_API_KEY is not configured",
            )
        url = f"https://generativelanguage.googleapis.com/v1beta/models?key={self.api_key}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "AIVA-ModelProvider/2.0"})
            with urllib.request.urlopen(req, timeout=5.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                models = [
                    m["name"] for m in data.get("models", [])
                    if "generateContent" in m.get("supportedGenerationMethods", [])
                ]
                dur = round((time.time() - start_t) * 1000, 2)
                return ProviderHealth(
                    name="gemini",
                    available=True,
                    models=models,
                    latency_ms=dur,
                )
        except Exception as e:
            dur = round((time.time() - start_t) * 1000, 2)
            return ProviderHealth(
                name="gemini",
                available=False,
                error=str(e),
                latency_ms=dur,
            )

    def chat(
        self,
        messages: List[ModelMessage],
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.2,
        max_tokens: int = 2048,
        timeout_sec: Optional[float] = None,
    ) -> ModelResponse:
        start_t = time.time()
        timeout = timeout_sec or self.timeout_sec

        if not self.api_key:
            return ModelResponse(
                content="",
                provider="gemini",
                model=self.model,
                success=False,
                error="GEMINI_API_KEY not configured",
            )

        # Convert messages to Gemini contents & system instruction
        system_texts = []
        contents = []

        for m in messages:
            if m.role == "system":
                system_texts.append(m.content)
            elif m.role == "tool":
                # Function response part
                contents.append({
                    "role": "user",
                    "parts": [{
                        "text": f"Tool Execution Result ({m.name or 'tool'}):\n{m.content}"
                    }],
                })
            else:
                role = "model" if m.role == "assistant" else "user"
                contents.append({
                    "role": role,
                    "parts": [{"text": m.content}],
                })

        if not contents:
            contents = [{"role": "user", "parts": [{"text": "Hello"}]}]

        payload: Dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
            },
        }

        if system_texts:
            payload["systemInstruction"] = {
                "parts": [{"text": "\n\n".join(system_texts)}]
            }

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent?key={self.api_key}"
        last_err = None
        for attempt in range(4):
            try:
                req_data = json.dumps(payload).encode("utf-8")
                req = urllib.request.Request(
                    url,
                    data=req_data,
                    headers={"Content-Type": "application/json", "User-Agent": "AIVA-Agent/2.0"},
                )
                with urllib.request.urlopen(req, timeout=max(timeout, 60.0)) as resp:
                    res = json.loads(resp.read().decode("utf-8"))
                    dur = round((time.time() - start_t) * 1000, 2)

                    candidates = res.get("candidates", [])
                    if not candidates:
                        return ModelResponse(
                            content="",
                            provider="gemini",
                            model=self.model,
                            duration_ms=dur,
                            success=False,
                            error="Gemini returned no candidates",
                        )

                    cand = candidates[0]
                    parts = cand.get("content", {}).get("parts", [])
                    text_content = "".join([p.get("text", "") for p in parts]).strip()

                    # Check finishMessage if text is empty (e.g. MALFORMED_FUNCTION_CALL)
                    finish_msg = cand.get("finishMessage", "")
                    if finish_msg and not text_content:
                        text_content = finish_msg

                    tool_calls: List[ToolCall] = []
                    for p in parts:
                        if "functionCall" in p:
                            fc = p["functionCall"]
                            tool_calls.append(ToolCall(
                                id=f"call_{len(tool_calls)+1}",
                                name=fc.get("name", ""),
                                arguments=fc.get("args", {}),
                            ))

                    # Parse tool calls from text or finishMessage
                    tool_calls.extend(self._extract_tool_calls_from_text(text_content))

                    return ModelResponse(
                        content=text_content,
                        tool_calls=tool_calls,
                        provider="gemini",
                        model=self.model,
                        duration_ms=dur,
                        success=True,
                    )
            except urllib.error.HTTPError as he:
                last_err = he
                if he.code in (503, 429, 500) and attempt < 3:
                    time.sleep(2.0 * (attempt + 1))
                    continue
                break
            except Exception as e:
                last_err = e
                if attempt < 3:
                    time.sleep(2.0 * (attempt + 1))
                    continue
                break

        dur = round((time.time() - start_t) * 1000, 2)
        logger.warning(f"Gemini chat error: {last_err}")
        return ModelResponse(
            content="",
            provider="gemini",
            model=self.model,
            duration_ms=dur,
            success=False,
            error=f"Gemini request error: {last_err}",
        )

    def _extract_tool_calls_from_text(self, text: str) -> List[ToolCall]:
        """Extracts tool calls from JSON blocks or structured markdown tags in model output."""
        calls: List[ToolCall] = []
        # Check for ```json tool_call ``` or call: { ... } patterns
        matches = re.findall(r"(?:call:\s*)?(\{.*?\})", text, re.DOTALL)
        for m in matches:
            try:
                data = json.loads(m)
                if "tool" in data and "arguments" in data:
                    calls.append(ToolCall(
                        id=f"call_{len(calls)+1}",
                        name=data["tool"],
                        arguments=data.get("arguments", {}),
                    ))
                elif "action" in data:
                    act = data["action"]
                    if act != "complete":
                        args = data.get("args") or data.get("arguments")
                        if not args:
                            args = {k: v for k, v in data.items() if k not in ("action", "thought", "tool")}
                        calls.append(ToolCall(
                            id=f"call_{len(calls)+1}",
                            name=act,
                            arguments=args or {},
                        ))
            except Exception:
                continue

        return calls


class MultiModelRouter(BaseModelProvider):
    """High-reliability multi-model router implementing local-first with cloud fallback."""

    def __init__(
        self,
        strategy: Optional[str] = None,
        ollama_provider: Optional[OllamaProvider] = None,
        gemini_provider: Optional[GeminiProvider] = None,
    ):
        self.strategy = strategy or os.getenv("AIVA_ROUTING_STRATEGY", "local-first")
        self.ollama = ollama_provider or OllamaProvider()
        self.gemini = gemini_provider or GeminiProvider()
        self._disabled = False
        self._ollama_circuit_open_until = 0.0

    def disable_reasoning_engine(self) -> None:
        """Adversarial testing hook: forces all providers to report unavailable."""
        self._disabled = True

    def enable_reasoning_engine(self) -> None:
        self._disabled = False

    def check_health(self) -> ProviderHealth:
        if self._disabled:
            return ProviderHealth(name="router", available=False, error="Reasoning engine disabled")
        now = time.time()
        if now > self._ollama_circuit_open_until:
            ollama_h = self.ollama.check_health()
            if ollama_h.available:
                return ollama_h
        return self.gemini.check_health()

    def chat(
        self,
        messages: List[ModelMessage],
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.2,
        max_tokens: int = 2048,
        timeout_sec: float = 45.0,
    ) -> ModelResponse:
        """Executes chat query adhering to local-first strategy with transparent fallback."""
        if self._disabled:
            return ModelResponse(
                content="",
                success=False,
                error="Reasoning provider is unavailable. All models disabled.",
            )

        start_t = time.time()
        now = time.time()

        # Strategy 1: Local-first (Ollama -> Gemini fallback with circuit breaker)
        if self.strategy == "local-first":
            # If tool-calling is requested and Ollama model does not support native tools, route to Gemini directly
            if tools and "llama3" in self.ollama.model:
                gemini_health = self.gemini.check_health()
                if gemini_health.available:
                    resp = self.gemini.chat(
                        messages=messages,
                        tools=tools,
                        temperature=temperature,
                        max_tokens=max_tokens,
                        timeout_sec=timeout_sec,
                    )
                    if resp.success:
                        return resp

            # Attempt Ollama only if circuit breaker is not currently active
            if now > self._ollama_circuit_open_until:
                ollama_health = self.ollama.check_health()
                if ollama_health.available:
                    resp = self.ollama.chat(
                        messages=messages,
                        tools=tools,
                        temperature=temperature,
                        max_tokens=max_tokens,
                        timeout_sec=min(timeout_sec, 8.0),
                    )
                    if resp.success and (resp.content or resp.tool_calls):
                        return resp
                    # Open circuit breaker for 180s so subsequent loop iterations are fast
                    logger.info(f"Ollama execution timed out or failed ({resp.error}); opening circuit breaker for 180s...")
                    self._ollama_circuit_open_until = now + 180.0

            # Fallback to Gemini
            gemini_health = self.gemini.check_health()
            if gemini_health.available:
                resp = self.gemini.chat(
                    messages=messages,
                    tools=tools,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    timeout_sec=timeout_sec,
                )
                if resp.success:
                    return resp
                logger.warning(f"Gemini fallback failed: {resp.error}")

            # Both failed
            return ModelResponse(
                content="",
                success=False,
                duration_ms=round((time.time() - start_t) * 1000, 2),
                error="Reasoning provider is unavailable: Both local Ollama and cloud Gemini failed to respond.",
            )

        # Strategy 2: Cloud-first (Gemini -> Ollama fallback)
        else:
            gemini_health = self.gemini.check_health()
            if gemini_health.available:
                resp = self.gemini.chat(
                    messages=messages,
                    tools=tools,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    timeout_sec=timeout_sec,
                )
                if resp.success:
                    return resp

            ollama_health = self.ollama.check_health()
            if ollama_health.available:
                return self.ollama.chat(
                    messages=messages,
                    tools=tools,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    timeout_sec=timeout_sec,
                )

            return ModelResponse(
                content="",
                success=False,
                error="Reasoning provider is unavailable: No providers responded successfully.",
            )
